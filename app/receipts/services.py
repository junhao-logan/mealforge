# app/receipts/services.py
"""小票导入(I25): 识别 → 草稿(匹配食材 / 单位 / 过期日)→ 确认后存小票 + 批量入库。

匹配顺序(冷启动, 见 DECISIONS I25):
  1. 模型看小票时手里有【可用食材】清单(最近用过的排前, 上限 80), 同一种食物直接给 id;
     prompt 里附美国超市常见缩写, 帮它读懂「KS ORG EGG 24CT」。
  2. 模型给的通用名(en / zh)再到食材库里搜: 名字完全相同 > 包含 > 拼写相近(pg_trgm)。
  3. 都没有 → 草稿带上「建成新食物」需要的名字和 AI 估的营养, 确认时走 AI 新食材那条路
     (查重 → USDA → AI 估算, D-AI6 / D-AI11 / E6)。
以后的个人别名记忆、向量匹配、共享记忆都插在第 1 步之前, 草稿格式不变。

模型的输出一律当建议: 清单外的 id 丢掉改用搜索, 食材不支持的单位清空让用户填,
日期 / 金额 / 位置不合法的置空。一张小票里个别行读坏了不影响其他行。
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import client as ai_client
from app.ai import usda
from app.ai.models import AiGenerationLog
from app.ai.prompts import build_ingredient_palette
from app.ai.receipt_tool import STORE_BRANDS, build_receipt_message
from app.ai.services import (
    _dedupe_or_create_ingredient,
    _import_usda_portions,
    _ingredient_palette,
    _prefetch_usda,
    new_ingredient_names,
    usda_query,
)
from app.core.cache import cache_get, cache_set
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.redis import redis_client
from app.ingredients.access import (
    name_contains,
    name_match_rank,
    normalize_name,
    translated_name_equals,
    visible_to,
)
from app.ingredients.models import Ingredient
from app.ingredients.units import FIXED_CONVERSIONS, attach_custom_units
from app.inventory.schemas import InventoryItemCreate
from app.inventory.services import create_inventory_item
from app.receipts.models import LINE_KINDS, Receipt, ReceiptLine
from app.receipts.schemas import (
    MAX_LINES,
    DraftLine,
    LinePrediction,
    NewIngredientDraft,
    Per100g,
    ReceiptCreate,
    ReceiptDraft,
)

AI_LOG_KIND = "receipt"
FALLBACK_LOG_KIND = "receipt_fallback"     # 系统自己决定的重读, 不算用户的次数
SIZES_LOG_KIND = "receipt_sizes"           # 按价格反推规格的那次调用, 也不算
TRANSLATE_LOG_KIND = "product_search"      # 中文搜商品时翻成英文
TRANSLATE_DAILY_LIMIT = 100                # 每人 24 小时; 超了就只搜英文
TRANSLATE_TIMEOUT_SECONDS = 6
ENGLISH_CACHE_PREFIX = "food:english:v1:"
SIZES_TIMEOUT_SECONDS = 6                  # 平时约 2 秒; 偶尔一次卡很久, 换一次请求通常就好
SIZES_ATTEMPTS = 2
PRICE_KEEP = Decimal("0.25")               # 原来估的规格, 常识价格差这么多以内就不换
PRICE_MAX_GAP = Decimal("0.5")             # 最接近的也差一半以上: 价格不可信, 不换
RETRY_DELAY_SECONDS = 1.0
MAX_CANDIDATES = 3
MAX_DERIVED_COUNT = 24      # 从单价反推件数的上限(I35), 再大多半是读错了
MAX_SHELF_LIFE_DAYS = 3650
MAX_RECEIPT_AGE_DAYS = 366
RECONCILE_TOLERANCE = Decimal("0.05")     # 各行加税与合计差几分钱(四舍五入)不算对不上
# 新食物都是克本位(AI 新食材那条路), 只能预填按重量的单位
GRAM_UNITS = {"g", *FIXED_CONVERSIONS["g"]}
LOCATIONS = {"fridge", "freezer", "pantry"}


class ReceiptAiError(Exception):
    """识别失败(模型调用失败 / 没按工具返回)。router 映射成 502 ai.unavailable。"""


# ── 小工具: 把模型给的值清洗成合法值, 不合法就 None ──

def _dec(v, *, lo: Decimal | None = None, hi: Decimal = Decimal("99999999")) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite() or abs(d) > hi or (lo is not None and d < lo):
        return None
    return d


def _money(v) -> Decimal | None:
    d = _dec(v)
    return None if d is None else d.quantize(Decimal("0.01"))


def _date(v, today: date) -> date | None:
    """小票日期: 合法、不晚于明天(时区差)、不早于一年前才用。
    未来日期多半是读错了; 两位数年份「12/24/26」实测被读成过 2024 / 2020(I26),
    一年多以前的小票几乎不会有人拿来扫, 当作读错留空让用户填。"""
    if not isinstance(v, str):
        return None
    try:
        d = date.fromisoformat(v.strip()[:10])
    except ValueError:
        return None
    earliest = today - timedelta(days=MAX_RECEIPT_AGE_DAYS)
    return d if earliest <= d <= today + timedelta(days=1) else None


def _text(v, max_len: int) -> str | None:
    if not isinstance(v, str):
        return None
    v = " ".join(v.split())
    return v[:max_len] or None


def _names(v) -> dict[str, str]:
    if not isinstance(v, dict):
        return {}
    out = {}
    for lang in ("en", "zh"):
        name = _text(v.get(lang), 200)
        if name:
            out[lang] = name
    en = out.get("en")
    if en and "罐头" in out.get("zh", "") and not re.search(r"\bcan(?:ned|s)?\b", en, re.I):
        out["en"] = f"canned {en}"          # 实测: 西红柿罐头的英文只写了 tomatoes, 配成鲜番茄
    return out


# Target 小票的商品行以 9 位编号开头(「261021286 GG SPICE」): 店名没读出来时靠它认店
_TARGET_LINE_RE = re.compile(r"^\d{9}\s")


def _store_brand(store: str | None, raw_text: str | None) -> str | None:
    """店牌缩写 → 牌子: Target 的 GG = Good & Gather(I32)。别的店里的 GG 不认。"""
    text = raw_text or ""
    name = re.sub(r"[^0-9a-z]", "", (store or "").lower())
    if not name and _TARGET_LINE_RE.match(text):
        name = "target"
    brands = next((b for key, b in STORE_BRANDS.items() if key in name), {}) if name else {}
    word = re.sub(r"^\d{5,}\s+", "", text).split(" ", 1)[0].upper()
    return brands.get(word)


def _per100g(v) -> Per100g | None:
    if not isinstance(v, dict):
        return None
    vals = {
        "calories": _dec(v.get("calories"), lo=Decimal(0), hi=Decimal(900)),
        **{k: _dec(v.get(k), lo=Decimal(0), hi=Decimal(100)) for k in ("protein", "carbs", "fat")},
    }
    return Per100g(**vals) if any(vals.values()) else None      # 全 0 = 模型没估(必填时填的)


# ── 限流 ──

async def _check_daily_limit(db: AsyncSession, user) -> None:
    """24 小时内识别次数(成功失败都算: 失败也花了一次调用)。"""
    limit = get_settings().receipt_daily_limit
    used = (await db.execute(
        select(func.count()).select_from(AiGenerationLog).where(
            AiGenerationLog.user_id == user.id,
            AiGenerationLog.kind == AI_LOG_KIND,
            AiGenerationLog.created_at > func.now() - timedelta(hours=24),
        )
    )).scalar_one()
    if used >= limit:
        raise AppError(
            429, "receipt.daily_limit",
            f"At most {limit} receipt scans per 24 hours", max=limit,
        )


# ── 匹配 ──

def _search_terms(names: dict[str, str]) -> list[str]:
    """搜索用的词: 各语言名 + 英文复数去尾(eggs → egg, tomatoes → tomato)。"""
    terms: list[str] = []
    for name in names.values():
        n = normalize_name(name)
        variants = [n]
        if n.isascii() and len(n) > 3:
            if n.endswith("es"):
                variants.append(n[:-2])
            if n.endswith("s"):
                variants.append(n[:-1])
        for t in variants:
            if t and t not in terms:
                terms.append(t)
    return terms


async def _search_candidates(
    db: AsyncSession, user, names: dict[str, str]
) -> tuple[list[Ingredient], str]:
    """按通用名到食材库里找 → (最多 3 个候选, 把握)。完全相同 high > 包含 medium。

    不用拼写容错(I26): 搜索框的容错是给用户打错字用的; 这里的名字是模型给的, 本来就拼对了,
    容错只会制造误判 —— 实测 beer 被配成 beef(牛肉末)。「low」档留给以后的向量匹配。"""
    terms = _search_terms(names)
    if not terms:
        return [], "none"
    base = select(Ingredient).where(visible_to(user.id))

    exact = list((await db.execute(
        base.where(or_(
            Ingredient.name_normalized.in_(terms),
            *(translated_name_equals(t) for t in terms),
        )).order_by(Ingredient.id).limit(MAX_CANDIDATES)
    )).scalars().all())
    if exact:
        return exact, "high"

    contains = list((await db.execute(
        base.where(or_(*(name_contains(t) for t in terms)))
        .order_by(name_match_rank(terms[0]), func.length(Ingredient.name), Ingredient.id)
        .limit(MAX_CANDIDATES)
    )).scalars().all())
    if contains:
        return contains, "medium"

    return [], "none"


def _names_equal(ing: Ingredient, names: dict[str, str]) -> bool:
    mine = {normalize_name(ing.name), *(normalize_name(v) for v in (ing.name_i18n or {}).values())}
    return any(normalize_name(n) in mine for n in names.values())


# 知道整包净重的品牌商品, 以「盒」为单位入库(1 盒 = 整包净重): 用户想的是「买了 1 盒」,
# 不是「623 克」(Logan 2026-12-28); 液体(牛奶、奶油)叫「瓶」。
# 前端 lib/units.js 里英文 box / bottle。
PACKAGE_UNIT = "盒"
LIQUID_PACKAGE_UNIT = "瓶"
INNER_PACK_UNIT = "包"                      # 连包里的一小包(泡面 4 连包 → 4 包)
PACKAGE_UNITS = (PACKAGE_UNIT, LIQUID_PACKAGE_UNIT, INNER_PACK_UNIT)


_PACKAGE_SIZE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*((?:fl\.?\s*oz|g|kg|oz|lbs?|ml|l|pt|qt|gal)\b"
    r"|液[盎盘]司|[盎盘]司|磅|公斤|千克|克|毫升|升)", re.IGNORECASE)
# 中文订单(Weee 等)上印的单位(I35)。「盎司」常被模型读成「盘司」(实测)
_ZH_UNITS = {"液盎司": "fl oz", "液盘司": "fl oz", "盎司": "oz", "盘司": "oz",
             "磅": "lb", "公斤": "kg", "千克": "kg",
             "克": "g", "毫升": "ml", "升": "l"}
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
_PINT_ML = Decimal("473.176")
_PACKAGED_RE = re.compile(r"\b(?:package|pkg)\b", re.IGNORECASE)
# 连包 / 多瓶装:「4 x 4.83 oz」= 4 小包, 每包 4.83 oz
_MULTI_RE = re.compile(r"\b(\d{1,2})\s*[x×*]\s*(?=\d)", re.IGNORECASE)
# 称重商品小票上写着「0.66 lb @ 1.29 USD/lb」: 量直接从原文读, 不靠模型
_WEIGHED_RE = re.compile(r"(\d*\.?\d+)\s*(lbs?|kg|oz|g)\s*@", re.IGNORECASE)


def _package_size(text: str | None) -> tuple[Decimal, str] | None:
    """模型给的 package_size(「52 fl oz」「14 oz」)→ (数, 单位); 认不出 → None。
    连包(「4 x 4.83 oz」)给总量。pt 不在固定换算里, 这里折成 ml。"""
    m = _PACKAGE_SIZE_RE.search(text or "")
    if not m:
        return None
    multi = _MULTI_RE.match((text or "")[:m.start()] + "0")
    n = Decimal(m.group(1)) * (int(multi.group(1)) if multi else 1)
    unit = re.sub(r"[.\s]+", " ", m.group(2).lower()).strip()
    unit = {"lbs": "lb", **_ZH_UNITS}.get(unit, unit)
    if unit == "pt":
        return n * _PINT_ML, "ml"
    return (n, unit) if n > 0 else None


def _ai_package(amount: Decimal | None, unit: str | None, count: Decimal):
    """品牌库没写整包净重时, 用模型估的量(规则 4: 这一行的总量)折成一包多少克 + 单位词。
    液体按 1 ml ≈ 1 g(牛奶 1.03、奶油 0.99, 够用)。估不出 → None。"""
    if not amount or not unit:
        return None
    if unit == "g" or unit in FIXED_CONVERSIONS["g"]:
        grams, word = amount * FIXED_CONVERSIONS["g"].get(unit, Decimal(1)), PACKAGE_UNIT
    elif unit == "ml" or unit in FIXED_CONVERSIONS["ml"]:
        grams, word = amount * FIXED_CONVERSIONS["ml"].get(unit, Decimal(1)), LIQUID_PACKAGE_UNIT
    else:
        return None
    each = (grams / count).quantize(Decimal("0.1"))
    return (each, word) if Decimal(10) <= each < Decimal(100_000) else None


def _multi_pack(text: str | None) -> tuple[int, Decimal, str] | None:
    """连包「4 x 4.83 oz」→ (4, 一小包 136.9 克, 包); 饮料叫瓶。不是连包 → None。"""
    m = _MULTI_RE.search(text or "")
    n = int(m.group(1)) if m else 0
    each = _package_size((text or "")[m.end():]) if n > 1 else None
    grams = _ai_package(*each, Decimal(1)) if each else None
    if grams is None:
        return None
    return n, grams[0], INNER_PACK_UNIT if grams[1] == PACKAGE_UNIT else grams[1]


def _packs_of(
    ing: Ingredient, multi: tuple[int, Decimal, str] | None, count: Decimal,
) -> Decimal | None:
    """连包的总量折成已有食材的包装单位数: 存的是「1 瓶 = 739 克」, 这次估成 6 x 12 fl oz
    也还是 3 瓶 —— 用户改过的规格比模型估的可靠。没有包装单位 / 折不成整数 → None。"""
    if multi is None or ing.default_unit not in PACKAGE_UNITS:
        return None
    exact = multi[0] * multi[1] * count / ing.grams_per_unit
    packs = exact.quantize(Decimal(1), ROUND_HALF_UP)
    return packs if packs >= 1 and abs(exact - packs) <= Decimal("0.25") else None


def _package_count(quantity: Decimal | None) -> Decimal:
    """买了几盒 = 小票件数; 称重的 / 没写件数的按 1 盒。"""
    whole = quantity is not None and quantity >= 1 and quantity == quantity.to_integral_value()
    return quantity if whole else Decimal(1)


async def _apply_branded(
    db: AsyncSession, user, out: dict, branded: usda.BrandedMatch, quantity: Decimal | None,
    ai_amount: Decimal | None = None, ai_unit: str | None = None,
    ai_package: tuple[Decimal, str] | None = None,
    multi: tuple[int, Decimal, str] | None = None,
) -> bool:
    """品牌库对上了(I28): 之前建过同一商品 → 它排第一、high; 否则给「品牌商品」新食物草稿,
    没有库里完全对上的食材(high)时预选它(ingredient_id 置空, 前端就预选新食物)、算 medium。
    库里完全对上的(用户常用的通用食材)保留, 品牌商品作为备选。量按整包净重(克)预填。
    返回: 预选的是不是品牌商品(记进 prediction.source)。"""
    names = out.get("names") or {}
    same = (await db.execute(
        select(Ingredient).where(
            Ingredient.nutrition_ref_fdc_id == branded.fdc_id, visible_to(user.id),
        ).order_by(Ingredient.id).limit(1)
    )).scalar_one_or_none()
    if same is not None:
        await attach_custom_units(db, user.id, [same])
        others = [c for c in out["candidates"] if c.id != same.id]
        out["candidates"] = [same, *others][:MAX_CANDIDATES]
        out["ingredient_id"], out["confidence"] = same.id, "high"
        out["new_ingredient"] = None
        if same.default_unit in PACKAGE_UNITS and same.default_unit in same.allowed_units:
            count = _package_count(quantity)
            packs = _packs_of(same, multi, count) or count
            out["amount"], out["unit"] = packs, same.default_unit
            out["amount_estimated"] = packs != count
            return True
        # 之前建的没有盒 / 瓶单位(I28 修订 3 之前建的): 照旧按整包克数
        if branded.package_grams:
            grams = Decimal(str(branded.package_grams)) * _package_count(quantity)
            out["amount"], out["unit"] = grams.quantize(Decimal("0.1")), "g"
            out["amount_estimated"] = False
        elif out.get("unit") not in GRAM_UNITS:
            out["amount"], out["unit"] = None, "g"
        return True
    else:
        zh, en = names.get("zh"), branded.display_name()[:200]
        count = _package_count(quantity)
        usda_grams = Decimal(str(branded.package_grams)) if branded.package_grams else None
        guess = _ai_package(*ai_package, Decimal(1)) if ai_package else None
        if usda_grams and guess and not guess[0] / 2 <= usda_grams <= guess[0] * 2:
            # 品牌库那条是别的规格(实测: House Foods 豆腐配到 1190 g 的多盒装, 小票买的是单盒)
            usda_grams = None
        if multi:                           # 连包: 按小包算, 1 包 = 一小包
            package, estimated = multi[1:], True
            count *= multi[0]
        elif usda_grams:
            package, estimated = (usda_grams, PACKAGE_UNIT), False
        else:
            # 品牌库没写整包净重(Doritos、Fairlife 牛奶等常见): 用模型给的一包规格
            # (package_size, 已是一包); 没给再用这一行总量 ÷ 件数
            package = guess if ai_package else _ai_package(ai_amount, ai_unit, count)
            estimated = True
        out["new_ingredient"] = NewIngredientDraft(
            name=en,
            names={"en": en, **({"zh": f"{branded.brand} {zh}"[:200]} if zh else {})},
            per100g=_per100g(branded.per100g()),
            fdc_id=branded.fdc_id, brand=branded.brand[:100],
            package_grams=package[0] if package else None,
            package_unit=package[1] if package else None,
            package_estimated=estimated and package is not None,
        )
        if out["confidence"] == "high":
            return False                    # 库里完全对上的照旧预选; 品牌商品只是备选, 量不动
        out["ingredient_id"], out["confidence"] = None, "medium"
    ni = out["new_ingredient"]
    if ni.package_unit:
        out["amount"], out["unit"] = count, ni.package_unit
        out["amount_estimated"] = ni.package_estimated
    elif out.get("unit") not in GRAM_UNITS:
        out["amount"], out["unit"] = None, "g"
    return True


async def _match_food_line(
    db: AsyncSession, user, raw: dict, palette_ids: set[int], language: str | None,
    branded: usda.BrandedMatch | None = None,
) -> dict:
    """一条食物行 → 候选 / 把握 / 预选的量和单位 / 新食物草稿。
    branded = 这一行在 USDA 品牌库对上的商品(I28, 事先并行查好)。"""
    names = _names(raw.get("names"))
    if names.get("zh"):
        names["zh"] = re.sub(r"[（(]包装[）)]$", "", names["zh"]).strip() or names["zh"]
    candidates: list[Ingredient] = []
    confidence = "none"

    ai_id = raw.get("ingredient_id")
    if isinstance(ai_id, int) and ai_id in palette_ids:
        ai_pick = (await db.execute(
            select(Ingredient).where(Ingredient.id == ai_id, visible_to(user.id))
        )).scalar_one_or_none()
        if ai_pick is not None:
            candidates.append(ai_pick)
            confidence = "high" if _names_equal(ai_pick, names) else "medium"

    found, found_conf = await _search_candidates(db, user, names)
    for ing in found:
        if len(candidates) >= MAX_CANDIDATES:
            break
        if all(c.id != ing.id for c in candidates):
            candidates.append(ing)
    if confidence == "none":
        confidence = found_conf
    vague = usda.is_vague(names.get("en"))
    if vague:
        confidence = "low"                  # 库里同名的「调味料」也可能是另一瓶, 让用户选
    if names.get("zh") and _PACKAGED_RE.search(_text(raw.get("raw_text"), 200) or ""):
        # 原文写了 Package: 中文名标出来(「豆芽（包装）」, Logan)。搜完再加, 不影响匹配
        names["zh"] = f"{names['zh']}（包装）"

    await attach_custom_units(db, user.id, candidates)
    amount = _dec(raw.get("amount"), lo=Decimal(0), hi=Decimal(100_000))
    amount = amount if amount else None
    unit = _text(raw.get("unit"), 20)
    if unit and unit.lower() in GRAM_UNITS | {"ml", *FIXED_CONVERSIONS["ml"]}:
        unit = unit.lower()                   # LB → lb
    if raw.get("amount_is_estimate") is True and unit in ("g", "ml") and amount and amount < 10:
        # 实测(I26): 小模型猜不出规格时会填「1 g」凑数; 不到 10 克 / 毫升的包装估算不可信
        amount = None
    # 量没给全时用一包规格 × 件数(I28 修订 7): 没对上品牌库的包装商品(鲜蘑菇 8 oz)也不留空
    quantity = _dec(raw.get("quantity"), lo=Decimal(0), hi=Decimal(99999))
    package_size = _package_size(_text(raw.get("package_size"), 40))
    multi = _multi_pack(_text(raw.get("package_size"), 40))
    weighed = _WEIGHED_RE.search(_text(raw.get("raw_text"), 200) or "")
    if weighed and Decimal(weighed.group(1)) > 0:
        weight_unit = weighed.group(2).lower().replace("lbs", "lb")
        amount, unit, package_size = Decimal(weighed.group(1)), weight_unit, None
        multi = None
    if multi and quantity == multi[0]:
        # 模型有时把「4 连包」写成件数 4: 单价 × 件数对不上金额就当买了 1 件
        price, total = _dec(raw.get("unit_price")), _dec(raw.get("total_price"))
        if price is None or total is None or abs(price * quantity - total) > Decimal("0.05"):
            quantity = Decimal(1)
    # package_size 比 amount 可靠(实测 amount 常被填成「1 oz」「1 package」), 有就用它;
    # 只有按个 / 块数的量, 且食材支持这个单位(鸡蛋 36 个)才留着 amount
    measured = GRAM_UNITS | {"ml", *FIXED_CONVERSIONS["ml"]}
    counted = bool(
        amount and unit and unit not in measured
        and candidates and unit in candidates[0].allowed_units
        # 实测: 「14 oz」的豆腐被写成 14 块 —— 数字照抄了规格, 不是个数
        and not (package_size and amount == package_size[0])
    )
    from_package = package_size is not None and not counted
    printed = _package_size(_text(raw.get("raw_text"), 200)) == package_size
    if from_package:
        amount, unit = package_size[0] * _package_count(quantity), package_size[1]
        fits = candidates[0].allowed_units if candidates else GRAM_UNITS
        if unit not in fits and "g" in fits and (unit == "ml" or unit in FIXED_CONVERSIONS["ml"]):
            # 按克记的液体(牛奶): 1 ml ≈ 1 g
            factor = FIXED_CONVERSIONS["ml"].get(unit, Decimal(1))
            amount, unit = (amount * factor).quantize(Decimal("0.1")), "g"

    source = None
    if candidates:
        source = "ai" if candidates[0].id == ai_id else "search"
    out: dict = {
        "names": names, "confidence": confidence, "candidates": candidates, "vague": vague,
    }
    amount_estimated = bool(amount) and not weighed and (
        not printed if from_package else raw.get("amount_is_estimate") is True)
    if candidates:
        chosen = candidates[0]
        out["ingredient_id"] = chosen.id
        if from_package and (
            packs := _packs_of(chosen, multi, _package_count(quantity))
        ):
            out["amount"], out["unit"] = packs, chosen.default_unit
        elif unit in chosen.allowed_units:
            out["amount"], out["unit"] = amount, unit
        else:
            # 单位对不上(模型写了 个 但食材按克记)→ 量没法换, 让用户填; 单位默认第一项
            out["amount"], out["unit"] = None, chosen.unit_options[0]["unit"]
    if confidence in ("low", "none"):
        display = names.get(language or "") or names.get("en") or names.get("zh")
        display = display or _text(raw.get("raw_text"), 200)
        if display:
            out["new_ingredient"] = NewIngredientDraft(
                name=display, names=names,
                per100g=None if vague else _per100g(raw.get("per100g")),
            )
        if not candidates:
            gram_ok = unit in GRAM_UNITS
            out["amount"], out["unit"] = (amount, unit) if gram_ok else (None, "g")
            if multi and out.get("new_ingredient") is not None:
                ni = out["new_ingredient"]
                _, ni.package_grams, ni.package_unit = multi
                ni.package_estimated = not printed
                out["amount"], out["unit"] = _package_count(quantity) * multi[0], multi[2]
    out["amount_estimated"] = amount_estimated and out.get("amount") is not None
    if branded is not None:
        if await _apply_branded(
            db, user, out, branded, quantity, amount, unit, package_size, multi,
        ):
            source = "branded"
    out["prediction"] = LinePrediction(
        ingredient_id=out.get("ingredient_id"),
        candidate_ids=[c.id for c in out["candidates"]][:MAX_CANDIDATES],
        confidence=out["confidence"], source=source, amount=out.get("amount"), unit=out.get("unit"),
        fdc_id=branded.fdc_id if branded is not None else None,
    )
    return out


def _items_match(lines: list[DraftLine], items_sold) -> bool | None:
    """件数核对(I26): 小票印了「Items Sold N」时, 商品行(食物 + 非食物)要对得上。
    补对账的漏洞: 价格整体错位一行时各行加起来仍等于合计(实测 Target 小票), 但行数会多一行。
    各店算法不一: 有的按行数, 有的按件数(2 @ 4.99 算 2), 两种口径任一对上就算对上。
    件数只认整数且 ≥ 1 的(称重商品算 1); 模型有时把「6 罐一箱」写成件数 6, 所以行数口径不能少。
    没印件数 → None(没法核对)。"""
    if not isinstance(items_sold, int) or isinstance(items_sold, bool) or items_sold <= 0:
        return None
    goods = [ln for ln in lines if ln.kind in ("food", "non_food")]
    by_quantity = sum(
        int(q) if (q := ln.quantity) is not None and q >= 1 and q == q.to_integral_value() else 1
        for ln in goods
    )
    return items_sold in (len(goods), by_quantity)


def _reconcile(lines: list[DraftLine], tax, total) -> tuple[Decimal | None, bool | None]:
    prices = [ln.total_price for ln in lines if ln.total_price is not None]
    if not prices:
        return None, None
    lines_total = sum(prices, Decimal("0"))
    if total is None:
        return lines_total, None
    gap = abs(lines_total + (tax or Decimal("0")) - total)
    return lines_total, gap <= RECONCILE_TOLERANCE


# ── 1. 识别 ──

async def _read(
    db: AsyncSession, user, prompt: str, files: list[tuple[bytes, str]],
    *, model: str, kind: str,
) -> tuple[dict, AiGenerationLog]:
    """调一次模型读小票 + 记一条日志(成功失败都记)。供应商临时出错(503 等)稍等重试一次。"""
    attached = "; ".join(f"{mime}, {len(data)} bytes" for data, mime in files)
    logged_prompt = f"{prompt}\n\n[attachment: {attached}, not stored]"
    for attempt in range(2):
        try:
            result = await ai_client.generate_receipt_raw(prompt, files, model=model)
            break
        except ai_client.AiError as e:
            if e.retryable and attempt == 0:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
                continue
            db.add(AiGenerationLog(
                user_id=user.id, kind=kind, status="failed", model=model,
                prompt=logged_prompt, error_message=str(e),
            ))
            await db.commit()
            raise ReceiptAiError(str(e)) from e
    ti = result.tool_input
    readable = ti.get("is_receipt") is not False and bool(_raw_lines(ti))
    log = AiGenerationLog(
        user_id=user.id, kind=kind, status="success" if readable else "failed",
        model=model, prompt=logged_prompt,
        raw_response=json.dumps(ti, ensure_ascii=False, default=str),
        input_tokens=result.input_tokens, output_tokens=result.output_tokens,
        error_message=None if readable else "not a readable receipt",
    )
    db.add(log)
    await db.commit()
    return ti, log


def _raw_lines(ti: dict) -> list[dict]:
    return [ln for ln in (ti.get("lines") or []) if isinstance(ln, dict)][:MAX_LINES]


def _suspicious(draft: ReceiptDraft | None) -> bool:
    """读出来的东西对不上: 没读出行、对账不平, 或件数不符 → 值得换更强的模型再读一次。"""
    return draft is None or draft.reconciled is False or draft.items_match is False


async def parse_receipt(
    db: AsyncSession, user, files: list[tuple[bytes, str]],
    *, language: str | None, today: date,
) -> ReceiptDraft:
    """读小票 → 草稿。files = 同一张小票的一张或几张图(I35), 放在一次调用里读。
    先用主模型(便宜、2-3 秒); 读出来对不上账或件数时,
    用 RECEIPT_FALLBACK_MODEL 再读一次(I26), 取更可信的那份。兜底调用记成
    kind=receipt_fallback, 不占用户每天的次数(是系统自己决定重读的)。"""
    await _check_daily_limit(db, user)
    palette = await _ingredient_palette(db, user.id, language=language, recent_first=True)
    palette_ids = {p["id"] for p in palette}
    prompt = build_receipt_message(
        build_ingredient_palette(palette), language, today=today, images=len(files),
    )
    settings = get_settings()

    ti, log = await _read(
        db, user, prompt, files, model=settings.gemini_model, kind=AI_LOG_KIND,
    )
    draft = await _build_draft(db, user, ti, log, palette_ids, language, today)

    fallback = settings.receipt_fallback_model
    if fallback and fallback != settings.gemini_model and _suspicious(draft):
        try:
            ti2, log2 = await _read(
                db, user, prompt, files, model=fallback, kind=FALLBACK_LOG_KIND,
            )
            draft2 = await _build_draft(db, user, ti2, log2, palette_ids, language, today)
        except ReceiptAiError:
            draft2 = None           # 兜底失败就用主模型的结果, 不让用户白等
        if draft2 is not None and (draft is None or not _suspicious(draft2)):
            draft = draft2
    if draft is None:
        raise AppError(422, "receipt.unreadable", "No receipt lines could be read from the file")
    return draft


def _fix_printed(raw: dict) -> None:
    """模型写的和原文对不上时, 以小票原文为准(I35, 实测):
      · 买 2 包 16 盎司, 规格写成「2 x 16 oz」、件数也是 2(重复算)→ 规格用原文印的一包
      · 中文商品名换成了别的中文牌子(思念 → 湾仔码头)→ 不要这个牌子"""
    text = _text(raw.get("raw_text"), 200) or ""
    multi = _MULTI_RE.match(size := _text(raw.get("package_size"), 40) or "")
    if (multi and _dec(raw.get("quantity")) == int(multi.group(1))
            and not _MULTI_RE.search(text)
            and (each := _package_size(size[multi.end():])) and each == _package_size(text)):
        raw["package_size"] = size[multi.end():]
    brand_zh = _CJK_RE.findall(_text(raw.get("brand"), 100) or "")
    if brand_zh and _CJK_RE.search(text) and not any(b in text for b in brand_zh):
        raw["brand"] = ""


def _fix_quantity(raw: dict) -> None:
    """件数读成 1, 但「单价 × n = 这一行的金额」→ 买了 n 件(I35, 实测订单截图常漏读「数量: 2」)。
    只看包装商品: 散装的单价是每磅的; 连包的单价可能是每小瓶的, 除出来是包里的个数。"""
    size = _text(raw.get("package_size"), 40)
    if raw.get("kind") != "food" or not _package_size(size):
        return
    if _WEIGHED_RE.search(_text(raw.get("raw_text"), 200) or ""):
        return
    unit, total = _dec(raw.get("unit_price")), _dec(raw.get("total_price"))
    if _dec(raw.get("quantity")) not in (None, 0, 1) or not unit or not total or unit <= 0:
        return
    n = (total / unit).quantize(Decimal(1), ROUND_HALF_UP)
    if not 2 <= n <= MAX_DERIVED_COUNT or abs(unit * n - total) > Decimal("0.01"):
        return
    if (multi := _multi_pack(size)) and n == multi[0]:
        return
    raw["quantity"] = int(n)


def _line_price(raw: dict) -> tuple[Decimal | None, bool]:
    """一件多少钱, 件数可不可信。件数 > 1 但单价 × 件数对不上金额(或没印单价)→ 不可信:
    模型会把「12 罐装」写成件数 12。"""
    total = _dec(raw.get("total_price"))
    count = _package_count(_dec(raw.get("quantity"), lo=Decimal(0), hi=Decimal(99999)))
    if total is None or total <= 0:
        return None, True
    if count == 1:
        return total, True
    unit = _dec(raw.get("unit_price"))
    return total / count, unit is not None and abs(unit * count - total) <= Decimal("0.05")


def _pick_package(guess: str, options: list, price: Decimal) -> str:
    """按价格挑包装。原来估的那种就在选项里、价格也说得过去 → 不动
    (常识价格有误差, 14 oz $2.29 和 16 oz $2.69 分不清, 别来回跳); 否则取价格最接近的。
    选项都离得太远 → 说明价格不可信, 保留原来估的。"""
    sized = []
    for o in options if isinstance(options, list) else []:
        if isinstance(o, dict):
            size, cost = _text(o.get("size"), 40), _dec(o.get("price"))
            grams = _ai_package(*parsed, Decimal(1)) if (parsed := _package_size(size)) else None
            if grams and cost and cost > 0:
                sized.append((abs(cost - price) / price, size, grams[0]))
    parsed = _package_size(guess)
    mine = _ai_package(*parsed, Decimal(1)) if parsed else None
    for gap, size, grams in sized:
        same_count = (_multi_pack(size) or (1,))[0] == (_multi_pack(guess) or (1,))[0]
        if mine and same_count and abs(grams - mine[0]) <= mine[0] / 10 and gap <= PRICE_KEEP:
            return guess
    best = min(sized, default=None)
    return best[1] if best and best[0] <= PRICE_MAX_GAP else guess


async def _price_packages(db: AsyncSession, user, raw_lines: list[dict]) -> None:
    """小票没印规格的包装商品, 按价格反推规格(I29 修订 2, Logan:「不确定的都这样」)。
    直接改 raw["package_size"]。问不到 / 超时 → 保留识别时估的, 不影响扫小票。"""
    todo: list[tuple[dict, Decimal]] = []
    for raw in raw_lines:
        guess, text = _text(raw.get("package_size"), 40), _text(raw.get("raw_text"), 200) or ""
        if raw.get("kind") != "food" or not _package_size(guess) or _package_size(text):
            continue                        # 散装 / 称重 / 原文印了规格的不用猜
        multi = _multi_pack(guess)
        price, reliable = _line_price(raw)
        if not reliable and multi and _dec(raw.get("quantity")) == multi[0]:
            raw["quantity"] = 1             # 件数其实是包装里的个数
            price, reliable = _line_price(raw)
        if price is not None and reliable:
            todo.append((raw, price))
    if not todo:
        return
    message = "\n".join(
        f"{i}. {raw.get('brand') or ''} {_names(raw.get('names')).get('en') or ''} "
        f"(receipt text: {_text(raw.get('raw_text'), 200)}; paid ${price:.2f})"
        for i, (raw, price) in enumerate(todo)
    )
    entry = {"user_id": user.id, "kind": SIZES_LOG_KIND, "model": get_settings().gemini_model,
             "prompt": message}
    result, error = None, ""
    for _ in range(SIZES_ATTEMPTS):
        try:
            result = await asyncio.wait_for(
                ai_client.generate_package_options_raw(message), SIZES_TIMEOUT_SECONDS)
            break
        except TimeoutError:
            error = "timeout"
        except ai_client.AiError as e:
            error = str(e)
            if not e.retryable:
                break
    if result is None:
        db.add(AiGenerationLog(**entry, status="failed", error_message=error))
        await db.commit()
        return
    db.add(AiGenerationLog(
        **entry, status="success",
        raw_response=json.dumps(result.tool_input, ensure_ascii=False, default=str),
        input_tokens=result.input_tokens, output_tokens=result.output_tokens,
    ))
    await db.commit()
    items = result.tool_input.get("items")
    for item in items if isinstance(items, list) else []:
        index = item.get("index") if isinstance(item, dict) else None
        if isinstance(index, int) and 0 <= index < len(todo):
            raw, price = todo[index]
            raw["package_size"] = _pick_package(raw["package_size"], item.get("options"), price)


async def _prefetch_branded(raw_lines: list[dict]) -> dict[int, usda.BrandedMatch]:
    """有牌子的食物行并行查 USDA 品牌库(I28)→ {行下标: 商品}。没对上 / 出错的不在里面。
    每个查询 3 秒超时 + Redis 缓存 30 天; 兜底模型重读时同样的查询直接命中缓存。"""
    todo: dict[int, tuple[str, str | None]] = {}
    for i, raw in enumerate(raw_lines):
        if raw.get("kind") != "food":
            continue
        brand = _text(raw.get("brand"), 100)
        if brand:
            todo[i] = (brand, _names(raw.get("names")).get("en"))
    if not todo:
        return {}
    found = await asyncio.gather(*(usda.branded_lookup(b, p) for b, p in todo.values()))
    # 包装上四舍五入成 0 的调料不用, 改查通用库
    return {i: m for i, m in zip(todo, found, strict=True)
            if m is not None and not m.label_rounded}


async def _english(db: AsyncSession, user, q: str) -> str | None:
    """搜索词翻成英文(USDA 只有英文), 结果缓存 30 天。翻不了 → None。"""
    q = " ".join(q.split())
    if q.isascii():
        return q
    key = ENGLISH_CACHE_PREFIX + q.lower()
    if cached := await cache_get(redis_client, key):
        return cached
    used = (await db.execute(
        select(func.count()).select_from(AiGenerationLog).where(
            AiGenerationLog.user_id == user.id,
            AiGenerationLog.kind == TRANSLATE_LOG_KIND,
            AiGenerationLog.created_at > func.now() - timedelta(hours=24),
        )
    )).scalar_one()
    if used >= TRANSLATE_DAILY_LIMIT:
        return None
    log = AiGenerationLog(
        user_id=user.id, kind=TRANSLATE_LOG_KIND, model=get_settings().gemini_model,
        prompt=q, status="failed",
    )
    english = None
    try:
        result = await asyncio.wait_for(
            ai_client.generate_food_english_raw(q), TRANSLATE_TIMEOUT_SECONDS)
        english = _text(result.tool_input.get("english"), 100)
        log.input_tokens, log.output_tokens = result.input_tokens, result.output_tokens
        log.raw_response = english
        log.status = "success" if english else "failed"
    except TimeoutError:
        log.error_message = "timeout"
    except ai_client.AiError as e:
        log.error_message = str(e)
    db.add(log)
    await db.commit()
    if english:
        await cache_set(redis_client, key, english, ttl=usda.CACHE_TTL)
    return english


# 查通用库时可以省的修饰词: 「Organic Ground Cumin」→ cumin
_LOOSE_WORDS = re.compile(r"\b(?:organic|gourmet|ground|pure|natural|classic)\b", re.IGNORECASE)


async def _generic_nutrition(*names: str) -> tuple[str, usda.UsdaMatch] | None:
    """依次按这些名字查通用库, 返回 (查到的那个名字, 记录)。"""
    for name in names:
        for query in dict.fromkeys((name, " ".join(_LOOSE_WORDS.sub(" ", name).split()))):
            match = await usda.lookup_strict(query) if query else None
            # 「ground」只对香料可省: 牛肉末 ≠ 牛肉
            loosened = query != name and re.search(r"\bground\b", name, re.IGNORECASE)
            if match and (not loosened or match.description.startswith("Spices")):
                return query, match
    return None


async def _product_draft(m: usda.BrandedMatch, zh: str | None) -> NewIngredientDraft:
    """一条商品 → 新食物草稿。包装上四舍五入成 0 千卡的调料改用通用库的营养(按商品自己的
    名字查, 查不到就留空), 这时不带 fdc_id, 来源是通用库那条。"""
    name = m.display_name()[:200]
    draft = NewIngredientDraft(
        name=name, names={"en": name, **({"zh": f"{m.brand} {zh}"[:200]} if zh else {})},
        per100g=_per100g(m.per100g()), fdc_id=m.fdc_id, brand=m.brand[:100] or None,
        package_grams=Decimal(str(m.package_grams)) if m.package_grams else None,
        package_unit=PACKAGE_UNIT if m.package_grams else None,
    )
    if m.label_rounded:
        plain = name[len(m.brand):].strip() if name.lower().startswith(m.brand.lower()) else name
        found = await _generic_nutrition(plain.replace(",", " "))
        draft.fdc_id = None
        draft.per100g = _per100g(found[1].per100g()) if found else None
        draft.usda_name = found[0][:200] if found else None
        draft.usda_description = found[1].description[:300] if found else None
    return draft


async def search_products(
    db: AsyncSession, user, q: str, brand: str,
) -> list[NewIngredientDraft]:
    """核对页搜商品(I32): 小票上的牌子优先; 那个牌子没有, 而用户自己写了别的牌子, 就搜那个。
    店牌调料 USDA 大多没收录(线上实测 Good & Gather 只有辣椒粉等几种), 所以再给一条
    「小票的牌子 + 输入的名字」, 营养用通用库里的同名食材; 没有同名商品时它排第一。"""
    brand = " ".join(brand.split())
    if brand:                               # 用户把牌子也写进搜索词: 别重复
        q = re.sub(re.escape(brand), " ", q, flags=re.IGNORECASE)
    q = " ".join(q.split())
    if not q:
        return []
    english = await _english(db, user, q)
    if not english:
        return []
    products = await usda.search_products(brand, english) if brand else []
    if not products:
        products = await usda.search_products("", english)
    zh = None if q.isascii() else q
    wanted = usda.name_words(english)
    items = list(await asyncio.gather(*(
        # 中文名只给和搜索词说的是同一种东西的(「大蒜粉」不能标到「garlic salt」上)
        _product_draft(m, zh if usda.name_words(m.display_name()) == wanted
                       | usda.name_words(m.brand) else None)
        for m in products
    )))
    found = await _generic_nutrition(english)
    if found:
        exact = [m for m in products if usda.name_words(m.display_name())
                 <= wanted | usda.name_words(m.brand)]
        en = f"{brand} {english}".strip()[:200]
        items.insert(len(exact), NewIngredientDraft(
            name=en,
            names={"en": en, **({"zh": f"{brand} {zh}".strip()[:200]} if zh else {})},
            brand=brand[:100] or None, per100g=_per100g(found[1].per100g()),
            usda_name=found[0][:200],
            usda_description=found[1].description[:300],
        ))
    return items


async def _attach_usda(lines: list[DraftLine]) -> None:
    """没对上食材库和品牌库的新食物, 扫描时就查 USDA 通用库(I28 修订 9): 核对页能看到营养
    来自哪条记录。查询名与确认时一致, 确认时命中同一份缓存。"""
    todo: list[tuple[NewIngredientDraft, str]] = []
    for ln in lines:
        ni = ln.new_ingredient
        if ni is None or ni.fdc_id is not None or ln.vague:
            continue
        query = usda_query(ni.name, new_ingredient_names(ni.name, ni.names, None))
        if query:
            todo.append((ni, query))
    found = await asyncio.gather(*(usda.lookup_strict(q) for _, q in todo))
    for (ni, _), match in zip(todo, found, strict=True):
        if match is not None:
            ni.usda_description = match.description[:300]
            ni.per100g = _per100g(match.per100g())


async def _build_draft(
    db: AsyncSession, user, ti: dict, log: AiGenerationLog, palette_ids: set[int],
    language: str | None, today: date,
) -> ReceiptDraft | None:
    """模型输出 → 草稿(清洗 + 匹配 + 对账 + 件数核对)。一行都没读出来 → None。"""
    raw_lines = _raw_lines(ti)
    if ti.get("is_receipt") is False or not raw_lines:
        return None
    for raw in raw_lines:
        store, text = _text(ti.get("store_name"), 120), _text(raw.get("raw_text"), 200)
        store_brand = _store_brand(store, text)
        if raw.get("kind") == "food" and store_brand:
            raw["brand"] = store_brand
        _fix_printed(raw)
        _fix_quantity(raw)
    purchased_at = _date(ti.get("purchased_at"), today)
    expiry_base = purchased_at or today
    branded, _ = await asyncio.gather(
        _prefetch_branded(raw_lines), _price_packages(db, user, raw_lines),
    )
    lines: list[DraftLine] = []
    for i, raw in enumerate(raw_lines):
        raw_text = _text(raw.get("raw_text"), 200)
        if not raw_text:
            continue
        kind = raw.get("kind")
        if kind not in LINE_KINDS:
            kind = "food" if raw.get("names") else "non_food"
        line = {
            "raw_text": raw_text, "kind": kind,
            "quantity": _dec(raw.get("quantity"), lo=Decimal(0), hi=Decimal(99999)),
            "unit_price": _money(raw.get("unit_price")) or None,     # 0 = 没印单价
            "total_price": _money(raw.get("total_price")),
        }
        if kind == "food":
            line.update(await _match_food_line(
                db, user, raw, palette_ids, language, branded.get(i),
            ))
            line["brand"] = _text(raw.get("brand"), 100)
            location = raw.get("location")
            line["location"] = location if location in LOCATIONS else None
            days = raw.get("shelf_life_days")
            valid_days = isinstance(days, int) and not isinstance(days, bool)
            if valid_days and 0 < days <= MAX_SHELF_LIFE_DAYS:
                line["expires_at"] = expiry_base + timedelta(days=days)
                line["expires_estimated"] = True
        lines.append(DraftLine.model_validate(line))
    if not lines:
        return None
    await _attach_usda(lines)

    tax, total = _money(ti.get("tax")), _money(ti.get("total"))
    lines_total, reconciled = _reconcile(lines, tax, total)
    items_sold = ti.get("items_sold")
    if not isinstance(items_sold, int) or isinstance(items_sold, bool):
        items_sold = None
    currency = _text(ti.get("currency"), 3)
    if not (currency and currency.isalpha() and len(currency) == 3):
        currency = None
    return ReceiptDraft(
        store_name=_text(ti.get("store_name"), 120),
        purchased_at=purchased_at,
        currency=currency.upper() if currency else None,
        subtotal=_money(ti.get("subtotal")), tax=tax, total=total,
        lines=lines, lines_total=lines_total, reconciled=reconciled,
        items_sold=items_sold if items_sold and items_sold > 0 else None,
        items_match=_items_match(lines, items_sold),
        model=log.model, ai_log_id=log.id,
    )


# ── 2. 确认 ──

def _set_package_unit(ing: Ingredient, ni: NewIngredientDraft, user) -> None:
    """1 盒 = 整包净重, 作为这个食物的展示单位(D4 default_unit, 单位下拉框第一项)。
    只改自己的、还是克的: 不动内置食材, 也不盖掉用户改过的。"""
    if (ni.package_grams and ni.package_grams < 100_000
            and ing.created_by_user_id == user.id and ing.default_unit == "g"):
        ing.default_unit = ni.package_unit or PACKAGE_UNIT
        ing.grams_per_unit = ni.package_grams.quantize(Decimal("0.01"))


async def _manual_ingredient(db: AsyncSession, user, ni: NewIngredientDraft) -> Ingredient:
    """用户照包装填了营养(I29): 以填的为准。自己已有同名、营养也一样的就复用
    (一张小票两行同一商品); 营养不一样就新建, 不改旧食物(会影响已有菜谱)。
    nutrition_source 留空 = 用户手填。"""
    p = ni.per100g
    values = {
        "per_100g_calories": p.calories.quantize(Decimal("0.1")),
        **{f"per_100g_{k}": None if v is None else v.quantize(Decimal("0.01"))
           for k, v in (("protein", p.protein), ("carbs", p.carbs), ("fat", p.fat))},
    }
    norm = normalize_name(ni.name)
    ing = (await db.execute(
        select(Ingredient).where(
            Ingredient.name_normalized == norm,
            Ingredient.created_by_user_id == user.id,
            Ingredient.nutrition_basis_unit == "g",
            Ingredient.nutrition_basis_amount == 100,
            *(getattr(Ingredient, k).is_not_distinct_from(v) for k, v in values.items()),
        ).order_by(Ingredient.id).limit(1)
    )).scalar_one_or_none()
    if ing is None:
        ing = Ingredient(
            name=ni.name.strip(), name_normalized=norm,
            name_i18n=new_ingredient_names(ni.name, ni.names, None),
            source="user", visibility="private", created_by_user_id=user.id,
            default_unit="g", grams_per_unit=Decimal("1"),
            nutrition_basis_unit="g", nutrition_basis_amount=Decimal("100"), **values,
        )
        db.add(ing)
        await db.flush()
    return ing


async def create_receipt(db: AsyncSession, user, data: ReceiptCreate) -> Receipt:
    """存小票 + 每一行; 带 stock_in 的食物行同时入库(批次 purchased_at = 小票日期)。
    新食物先全部建好(查重 → USDA → AI 估算), 再导 USDA 份量, 最后入库 ——
    这样「1 large 鸡蛋」这种 USDA 单位在入库换算时已经可用。不 commit。"""
    ai_log_id = data.ai_log_id
    if ai_log_id is not None:
        owned = (await db.execute(
            select(AiGenerationLog.id).where(
                AiGenerationLog.id == ai_log_id, AiGenerationLog.user_id == user.id,
                AiGenerationLog.kind == AI_LOG_KIND,
            )
        )).scalar_one_or_none()
        ai_log_id = owned           # 别人的 / 不存在的日志: 不关联, 小票照存

    receipt = Receipt(
        user_id=user.id, store_name=data.store_name, purchased_at=data.purchased_at,
        currency=data.currency.upper() if data.currency else None,
        subtotal=data.subtotal, tax=data.tax, total=data.total,
        source=data.source, ai_log_id=ai_log_id,
    )
    db.add(receipt)
    await db.flush()

    # 新食物: 先并行查 USDA(只查查重没命中的), 再逐个查重 / 新建
    new_lines = {
        i: ln.stock_in.new_ingredient for i, ln in enumerate(data.lines)
        if ln.stock_in is not None and ln.stock_in.new_ingredient is not None
    }
    # 品牌商品(I28)不查通用库: 营养来自包装营养表(草稿里给的), 按 fdc_id 查重
    # 手填营养的(I29)两个库都不查
    order = [i for i, ni in new_lines.items() if ni.fdc_id is None and not ni.manual_nutrition]
    matches = await _prefetch_usda(db, user, [
        {"ingredient_id": None, "new_name": new_lines[i].name, "names": new_lines[i].names,
         "usda_name": new_lines[i].usda_name}
        for i in order
    ], None, lookup=usda.lookup_strict)
    created: list[Ingredient] = []
    new_ids: dict[int, int] = {}
    for k, i in enumerate(order):
        ni = new_lines[i]
        ing = await _dedupe_or_create_ingredient(
            db, user, ni.name, ni.per100g.model_dump() if ni.per100g else None,
            names=ni.names, usda_match=matches.get(k), created=created,
        )
        _set_package_unit(ing, ni, user)
        new_ids[i] = ing.id
    for i, ni in new_lines.items():
        if ni.manual_nutrition:
            ing = await _manual_ingredient(db, user, ni)
            _set_package_unit(ing, ni, user)
            new_ids[i] = ing.id
            continue
        if ni.fdc_id is None:
            continue
        p100 = ni.per100g.model_dump() if ni.per100g else {}
        match = usda.UsdaMatch(
            fdc_id=ni.fdc_id, description=ni.name,
            **{k: (float(v) if v is not None else None) for k, v in p100.items()},
        )
        ing = await _dedupe_or_create_ingredient(
            db, user, ni.name, p100, names=ni.names, usda_match=match, created=created,
            branded=True,
        )
        _set_package_unit(ing, ni, user)
        new_ids[i] = ing.id
    await _import_usda_portions(db, created)

    for i, ln in enumerate(data.lines):
        row = ReceiptLine(
            receipt_id=receipt.id, position=i, raw_text=ln.raw_text, kind=ln.kind,
            quantity=ln.quantity, unit_price=ln.unit_price, total_price=ln.total_price,
            prediction=(
                ln.prediction.model_dump(mode="json")
                if ln.prediction is not None and ln.kind == "food" else None
            ),
        )
        s = ln.stock_in
        if s is not None:
            ingredient_id = s.ingredient_id if s.ingredient_id is not None else new_ids[i]
            amount, unit = s.input_amount, s.input_unit
            ni = s.new_ingredient
            if ni is not None and ni.package_grams and unit == (ni.package_unit or PACKAGE_UNIT):
                # 查重后可能复用了没有「盒 / 包」单位的食材: 按整包克数入库
                ing = await db.get(Ingredient, ingredient_id)
                await attach_custom_units(db, user.id, [ing])
                if unit not in ing.allowed_units:
                    amount, unit = (amount * ni.package_grams).quantize(Decimal("0.1")), "g"
            item = await create_inventory_item(db, user.id, InventoryItemCreate(
                ingredient_id=ingredient_id, input_amount=amount,
                input_unit=unit, purchased_at=data.purchased_at,
                expires_at=s.expires_at, location=s.location,
            ))
            row.ingredient_id = ingredient_id
            row.inventory_item_id = item.id
        db.add(row)
    await db.flush()
    return receipt
