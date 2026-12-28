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

import json
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import client as ai_client
from app.ai.models import AiGenerationLog
from app.ai.prompts import build_ingredient_palette
from app.ai.receipt_tool import build_receipt_message
from app.ai.services import (
    _dedupe_or_create_ingredient,
    _import_usda_portions,
    _ingredient_palette,
    _prefetch_usda,
)
from app.core.config import get_settings
from app.core.errors import AppError
from app.ingredients.access import (
    FUZZY_THRESHOLD,
    fuzzy_eligible,
    name_contains,
    name_match_rank,
    name_similar,
    normalize_name,
    similarity_distance,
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
MAX_CANDIDATES = 3
MAX_SHELF_LIFE_DAYS = 3650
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
    """小票日期: 合法且不晚于明天(时区差)才用; 读成未来日期多半是读错了。"""
    if not isinstance(v, str):
        return None
    try:
        d = date.fromisoformat(v.strip()[:10])
    except ValueError:
        return None
    return d if d <= today + timedelta(days=1) else None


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
    return out


def _per100g(v) -> Per100g | None:
    if not isinstance(v, dict):
        return None
    vals = {
        "calories": _dec(v.get("calories"), lo=Decimal(0), hi=Decimal(900)),
        **{k: _dec(v.get(k), lo=Decimal(0), hi=Decimal(100)) for k in ("protein", "carbs", "fat")},
    }
    return Per100g(**vals) if any(x is not None for x in vals.values()) else None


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
    """按通用名到食材库里找 → (最多 3 个候选, 把握)。完全相同 high > 包含 medium > 相近 low。"""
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

    fuzzy_terms = [t for t in terms if fuzzy_eligible(t)]
    if fuzzy_terms:
        await db.execute(select(func.set_config(
            "pg_trgm.word_similarity_threshold", str(FUZZY_THRESHOLD), True   # 仅本事务
        )))
        fuzzy = list((await db.execute(
            base.where(or_(*(name_similar(t) for t in fuzzy_terms)))
            .order_by(similarity_distance(fuzzy_terms[0]), Ingredient.id)
            .limit(MAX_CANDIDATES)
        )).scalars().all())
        if fuzzy:
            return fuzzy, "low"
    return [], "none"


def _names_equal(ing: Ingredient, names: dict[str, str]) -> bool:
    mine = {normalize_name(ing.name), *(normalize_name(v) for v in (ing.name_i18n or {}).values())}
    return any(normalize_name(n) in mine for n in names.values())


async def _match_food_line(
    db: AsyncSession, user, raw: dict, palette_ids: set[int], language: str | None,
) -> dict:
    """一条食物行 → 候选 / 把握 / 预选的量和单位 / 新食物草稿。"""
    names = _names(raw.get("names"))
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

    await attach_custom_units(db, user.id, candidates)
    amount = _dec(raw.get("amount"), lo=Decimal(0), hi=Decimal(100_000))
    amount = amount if amount else None
    unit = _text(raw.get("unit"), 20)
    if unit and unit.lower() in GRAM_UNITS | {"ml", *FIXED_CONVERSIONS["ml"]}:
        unit = unit.lower()                   # LB → lb

    source = None
    if candidates:
        source = "ai" if candidates[0].id == ai_id else "search"
    out: dict = {"names": names, "confidence": confidence, "candidates": candidates}
    if candidates:
        chosen = candidates[0]
        out["ingredient_id"] = chosen.id
        if unit in chosen.allowed_units:
            out["amount"], out["unit"] = amount, unit
        else:
            # 单位对不上(模型写了 个 但食材按克记)→ 量没法换, 让用户填; 单位默认第一项
            out["amount"], out["unit"] = None, chosen.unit_options[0]["unit"]
    if confidence in ("low", "none"):
        display = names.get(language or "") or names.get("en") or names.get("zh")
        display = display or _text(raw.get("raw_text"), 200)
        if display:
            out["new_ingredient"] = NewIngredientDraft(
                name=display, names=names, per100g=_per100g(raw.get("per100g")),
            )
        if not candidates:
            gram_ok = unit in GRAM_UNITS
            out["amount"], out["unit"] = (amount, unit) if gram_ok else (None, "g")
    out["prediction"] = LinePrediction(
        ingredient_id=out.get("ingredient_id"), candidate_ids=[c.id for c in candidates],
        confidence=confidence, source=source, amount=out.get("amount"), unit=out.get("unit"),
    )
    return out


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

async def parse_receipt(
    db: AsyncSession, user, data: bytes, mime_type: str,
    *, language: str | None, today: date,
) -> ReceiptDraft:
    await _check_daily_limit(db, user)
    palette = await _ingredient_palette(db, user.id, language=language, recent_first=True)
    palette_ids = {p["id"] for p in palette}
    prompt = build_receipt_message(build_ingredient_palette(palette), language)
    logged_prompt = f"{prompt}\n\n[attachment: {mime_type}, {len(data)} bytes, not stored]"
    model = get_settings().gemini_model

    try:
        result = await ai_client.generate_receipt_raw(prompt, data, mime_type)
    except ai_client.AiError as e:
        db.add(AiGenerationLog(
            user_id=user.id, kind=AI_LOG_KIND, status="failed", model=model,
            prompt=logged_prompt, error_message=str(e),
        ))
        await db.commit()
        raise ReceiptAiError(str(e)) from e

    ti = result.tool_input
    raw_lines = [ln for ln in (ti.get("lines") or []) if isinstance(ln, dict)][:MAX_LINES]
    readable = ti.get("is_receipt") is not False and bool(raw_lines)
    log = AiGenerationLog(
        user_id=user.id, kind=AI_LOG_KIND, status="success" if readable else "failed",
        model=model, prompt=logged_prompt,
        raw_response=json.dumps(ti, ensure_ascii=False, default=str),
        input_tokens=result.input_tokens, output_tokens=result.output_tokens,
        error_message=None if readable else "not a readable receipt",
    )
    db.add(log)
    await db.commit()
    if not readable:
        raise AppError(422, "receipt.unreadable", "No receipt lines could be read from the file")

    purchased_at = _date(ti.get("purchased_at"), today)
    expiry_base = purchased_at or today
    lines: list[DraftLine] = []
    for raw in raw_lines:
        raw_text = _text(raw.get("raw_text"), 200)
        if not raw_text:
            continue
        kind = raw.get("kind")
        if kind not in LINE_KINDS:
            kind = "food" if raw.get("names") else "non_food"
        line = {
            "raw_text": raw_text, "kind": kind,
            "quantity": _dec(raw.get("quantity"), lo=Decimal(0), hi=Decimal(99999)),
            "unit_price": _money(raw.get("unit_price")),
            "total_price": _money(raw.get("total_price")),
        }
        if kind == "food":
            line.update(await _match_food_line(db, user, raw, palette_ids, language))
            location = raw.get("location")
            line["location"] = location if location in LOCATIONS else None
            days = raw.get("shelf_life_days")
            valid_days = isinstance(days, int) and not isinstance(days, bool)
            if valid_days and 0 < days <= MAX_SHELF_LIFE_DAYS:
                line["expires_at"] = expiry_base + timedelta(days=days)
                line["expires_estimated"] = True
        lines.append(DraftLine.model_validate(line))
    if not lines:
        raise AppError(422, "receipt.unreadable", "No receipt lines could be read from the file")

    tax, total = _money(ti.get("tax")), _money(ti.get("total"))
    lines_total, reconciled = _reconcile(lines, tax, total)
    currency = _text(ti.get("currency"), 3)
    if not (currency and currency.isalpha() and len(currency) == 3):
        currency = None
    return ReceiptDraft(
        store_name=_text(ti.get("store_name"), 120),
        purchased_at=purchased_at,
        currency=currency.upper() if currency else None,
        subtotal=_money(ti.get("subtotal")), tax=tax, total=total,
        lines=lines, lines_total=lines_total, reconciled=reconciled,
        ai_log_id=log.id,
    )


# ── 2. 确认 ──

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
    order = list(new_lines)
    matches = await _prefetch_usda(db, user, [
        {"ingredient_id": None, "new_name": new_lines[i].name, "names": new_lines[i].names}
        for i in order
    ], None)
    created: list[Ingredient] = []
    new_ids: dict[int, int] = {}
    for k, i in enumerate(order):
        ni = new_lines[i]
        ing = await _dedupe_or_create_ingredient(
            db, user, ni.name, ni.per100g.model_dump() if ni.per100g else None,
            names=ni.names, usda_match=matches.get(k), created=created,
        )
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
            item = await create_inventory_item(db, user.id, InventoryItemCreate(
                ingredient_id=ingredient_id, input_amount=s.input_amount,
                input_unit=s.input_unit, purchased_at=data.purchased_at,
                expires_at=s.expires_at, location=s.location,
            ))
            row.ingredient_id = ingredient_id
            row.inventory_item_id = item.id
        db.add(row)
    await db.flush()
    return receipt
