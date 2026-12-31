# app/ai/usda.py
"""USDA FoodData Central 按名查营养(BACKLOG E2 / D-AI11)。

AI 新建食材时, 用它的英文名搜 FoodData Central(只搜 Foundation + SR Legacy, 与内置种子同源),
取第一条结果的每 100 g 营养。任何失败(没配 key / 超时 / 网络 / 格式不对 / 搜不到)都返回 None,
调用方退回 AI 估算 —— 外部 API 只是「更准」的增强, 绝不让生成失败。

缓存: 同一个查询词的结果(包括「搜不到」)在 Redis 存 30 天, 避开每小时 1000 次的限额;
出错不缓存(下次再试)。Redis 不可用时 cache.py 静默降级。
"""
from __future__ import annotations

import html
import logging
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from decimal import Decimal

import httpx

from app.core.cache import cache_get, cache_set
from app.core.config import get_settings
from app.core.redis import redis_client
from app.ingredients.access import normalize_name
from app.ingredients.seed_ingredients import (
    ENERGY_PRIORITY,
    NUTRIENT_CARB,
    NUTRIENT_FAT,
    NUTRIENT_PROTEIN,
)
from app.ingredients.usda_portions import parse_portions

logger = logging.getLogger(__name__)

SEARCH_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
FOODS_URL = "https://api.nal.usda.gov/fdc/v1/foods"
FOODS_BATCH = 20        # /v1/foods 一次最多 20 个 fdcIds
DATA_TYPES = ["Foundation", "SR Legacy"]
CACHE_TTL = 30 * 24 * 3600
CACHE_PREFIX = "usda:search:v1:"
STRICT_CACHE_PREFIX = "usda:strict:v7:"
PORTIONS_CACHE_PREFIX = "usda:portions:v1:"
PRODUCTS_CACHE_PREFIX = "usda:products:v2:"
BRANDED_CACHE_PREFIX = "usda:branded:v7:"   # 挑选规则一改就换版本(旧结果作废)
BRANDED_PAGE_SIZE = 50    # 「+牌子」把结果限定在这个牌子(实测 Alexia 共 70 条), 再按商品名挑


def _auth(settings) -> dict:
    """key 放请求头(api.data.gov 支持 X-Api-Key), 不放 URL: httpx 报错信息里带完整 URL,
    放 URL 会把 key 打进日志(2026-12-28 诊断时就这样露过一次)。"""
    return {"X-Api-Key": settings.usda_api_key}


@dataclass(frozen=True)
class UsdaMatch:
    """一条 USDA 记录: FDC 编号 + 描述 + 每 100 g 四宏量(没有的项为 None, D2: 0 ≠ unknown)。"""
    fdc_id: str
    description: str
    calories: float | None
    protein: float | None
    carbs: float | None
    fat: float | None

    def per100g(self) -> dict:
        return {"calories": self.calories, "protein": self.protein,
                "carbs": self.carbs, "fat": self.fat}


def parse_first_food(payload: dict) -> UsdaMatch | None:
    """从 /foods/search 的响应里取第一条; 没有结果或没有热量 → None。
    热量按种子脚本同一优先级取(1008 → 2048 → 2047, 都是 kcal)。"""
    foods = payload.get("foods") or []
    if not foods:
        return None
    food = foods[0]
    values: dict[int, float] = {}
    for n in food.get("foodNutrients") or []:
        nid, val = n.get("nutrientId"), n.get("value")
        if isinstance(nid, int) and isinstance(val, (int, float)):
            values.setdefault(nid, float(val))
    calories = next((values[i] for i in ENERGY_PRIORITY if i in values), None)
    if calories is None or food.get("fdcId") is None:
        return None
    return UsdaMatch(
        fdc_id=str(food["fdcId"]),
        description=str(food.get("description") or ""),
        calories=calories,
        protein=values.get(NUTRIENT_PROTEIN),
        carbs=values.get(NUTRIENT_CARB),
        fat=values.get(NUTRIENT_FAT),
    )


async def _search(query: str) -> dict:
    """真调 API(测试里 monkeypatch 掉)。POST 才能稳定传 dataType 数组。"""
    settings = get_settings()
    async with httpx.AsyncClient(timeout=settings.usda_timeout_seconds) as client:
        resp = await client.post(
            SEARCH_URL,
            headers=_auth(settings),
            json={"query": query, "dataType": DATA_TYPES, "pageSize": 1},
        )
        resp.raise_for_status()
        return resp.json()


async def lookup(name: str | None) -> UsdaMatch | None:
    """按英文名查 USDA。没配 key / 没名字 → None; 出任何错 → None(记 warning, 不缓存)。"""
    if not name or not get_settings().usda_api_key:
        return None
    query = normalize_name(name)
    key = CACHE_PREFIX + query
    cached = await cache_get(redis_client, key)
    if cached is not None:
        return UsdaMatch(**cached) if cached else None     # {} = 缓存的「搜不到」

    try:
        match = parse_first_food(await _search(query))
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as e:
        logger.warning("USDA lookup failed for %r: %s", query, e)
        return None
    await cache_set(redis_client, key, asdict(match) if match else {}, ttl=CACHE_TTL)
    return match


# ── 品牌商品(I28)──

@dataclass(frozen=True)
class BrandedMatch:
    """USDA 品牌库(Branded Foods)的一条商品: 营养是包装营养表换算的每 100 g;
    package_grams = 整包净重(记录里有 packageWeight 才有)。"""
    fdc_id: str
    description: str
    brand: str
    calories: float | None
    protein: float | None
    carbs: float | None
    fat: float | None
    package_grams: float | None = None
    # 调料的包装按半克一份标营养, 四舍五入成 0 千卡 —— 不能当成每 100 g 是 0(I32)
    label_rounded: bool = False

    def per100g(self) -> dict:
        return {"calories": self.calories, "protein": self.protein,
                "carbs": self.carbs, "fat": self.fat}

    def display_name(self) -> str:
        """「Doritos Tortilla chips, nacho cheese」: 牌子 + 描述。
        USDA 描述常是全大写、开头重复牌子、末尾带规格(「, 24 OZ」)、
        同一段写两遍(「NACHO CHEESE, NACHO CHEESE」): 都清掉,
        全大写的改成句首大写。"""
        parts: list[str] = []
        # 新记录写成「Salted Butter - 1lb - Good &#38; Gather &#8482;」
        for part in re.split(r",| - ", _clean(self.description)):
            part = _strip_brand(part.strip(), _squash(self.brand))
            if not part or _SIZE_RE.fullmatch(part) or part.lower() in (p.lower() for p in parts):
                continue
            parts.append(part)
        desc = ", ".join(parts)
        if desc.isupper():
            desc = desc.capitalize()
        return f"{self.brand} {desc}".strip()


def _clean(text: str | None) -> str:
    """USDA 描述里的 HTML 实体(&#38; = &)还原, 去掉 ™ ®。"""
    return " ".join(re.sub(r"[™®]", " ", html.unescape(text or "")).split())


def _strip_brand(part: str, brand_key: str) -> str:
    """去掉开头的牌子(「TASTEE CHOICE SHRIMP FRIED RICE」→「SHRIMP FRIED RICE」);
    不是牌子开头的原样返回。"""
    words, acc = part.split(), ""
    for i, w in enumerate(words):
        acc += _squash(w)
        if brand_key and acc == brand_key:
            return " ".join(words[i + 1:])
        if not brand_key.startswith(acc):
            break
    return part


_SIZE_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:fl\s*oz|oz|onz|ounces?|lbs?|g|kg|gal|ct|count)\.?",
    re.IGNORECASE)
_WEIGHT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g|lbs?|onz|oz)\b", re.IGNORECASE)
_TO_GRAMS = {"kg": 1000.0, "g": 1.0, "lb": 453.592, "lbs": 453.592, "oz": 28.3495, "onz": 28.3495}


def _squash(s: str) -> str:
    """只留字母数字的小写: 「Trader Joe's」→ traderjoes, 比牌子时不管空格和标点。"""
    return re.sub(r"[^0-9a-z]", "", (s or "").lower())


# 同一个词的不同拼法: 辛拉面模型有时写 ramyun、有时写 ramen, 包装上常写 noodle soup
_RAMEN_WORDS = frozenset({"ramen", "ramyun", "ramyeon", "ramyum", "noodle"})


def _singular(w: str) -> str:
    """粗略去复数, 两边一致就行: potatoes → potato, berries → berry, peaches → peach。"""
    if len(w) <= 3 or not w.endswith("s") or w.endswith("ss"):
        return w
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    return w[:-2] if w.endswith(("oes", "ches", "shes")) else w[:-1]


# 只说包装 / 大小的词, 对不上不影响是不是同一种食物(「Doritos party size」)
FORMAT_WORDS = frozenset({
    "party", "size", "family", "value", "pack", "package", "packaged", "can", "box", "bag",
    "bottle", "carton", "jumbo", "large", "big", "fresh", "frozen",
})


def _tokens(s: str) -> set[str]:
    """名字里的词(小写, 去掉复数 s), 比商品名用。「2%」整个算一个词: 牛奶靠它区分脂肪含量。"""
    words = re.findall(r"\d+(?:\.\d+)?%|[a-z0-9]+", (s or "").lower())
    singular = (_singular(w) for w in words if len(w) > 1)
    # 豆芽: 小票 sprouts, USDA「Mung beans, …, sprouted, raw」
    same = {"sprouted": "sprout", "leave": "leaf"}
    return {"ramen" if w in _RAMEN_WORDS else same.get(w, w) for w in singular}


# 只说大类、说不清是哪一种的词: 「GG SPICE」查通用库会随便配到一条(实测配成白胡椒)。
# 名字全由这些词组成 → 不查, 让用户自己选(I32, Logan「要准确」)。_tokens 之后的单数形式
VAGUE_WORDS = frozenset({
    "spice", "seasoning", "herb", "sauce", "snack", "soup", "candy", "cereal", "beverage",
    "drink", "vegetable", "fruit", "meat", "fish", "seafood", "dressing", "condiment", "grocery",
    "food", "item", "mix", "blend", "product", "produce", "assorted",
})


def name_words(name: str) -> set[str]:
    """名字里说明是什么食物的词(去掉包装 / 大小)。"""
    return _tokens(name) - FORMAT_WORDS


def is_vague(name: str | None) -> bool:
    words = name_words(name or "")
    return bool(words) and words <= VAGUE_WORDS


def package_grams(text: str | None) -> float | None:
    """packageWeight(「20 oz/567 g」「1.5 lbs」)→ 克。优先用写明的克数; 液量盎司(fl oz)不算重量。"""
    if not text:
        return None
    found: dict[str, float] = {}
    for m in _WEIGHT_RE.finditer(text):
        if re.search(r"fl\.?\s*$", text[:m.start()].lower()):
            continue
        unit = m.group(2).lower()
        kind = "g" if unit in ("g", "kg") else "other"
        found.setdefault(kind, float(m.group(1)) * _TO_GRAMS[unit])
    grams = found.get("g") or found.get("other")
    return round(grams, 1) if grams else None


def _nutrients(food: dict) -> dict[int, float]:
    values: dict[int, float] = {}
    for n in food.get("foodNutrients") or []:
        nid, val = n.get("nutrientId"), n.get("value")
        if isinstance(nid, int) and isinstance(val, (int, float)):
            values.setdefault(nid, float(val))
    return values


# 「做成了别的东西」的词: 描述里有、商品名里没有 → 不是同一种食物。
# 实测(2026-12-28): First Street「mushrooms」(鲜蘑菇)配成了「HEARTY MUSHROOM PASTA SAUCE」——
# 商品名只有一个词时, 覆盖率规则拦不住。只收成品类的词; chips / pasta / mix 这类
# 小票名常省略的不收(「nacho cheese」→ Doritos Tortilla Chips 是对的)。写 _tokens 之后的单数形式。
OTHER_FOOD_WORDS = frozenset({
    "sauce", "soup", "bisque", "chowder", "stew", "gravy", "broth", "dip", "pizza", "ravioli",
    "tortellini", "lasagna", "risotto", "casserole", "salad", "sandwich", "burrito", "burger",
    "seasoning", "candy", "cookie", "cooky", "cake", "jam", "jelly",
    "chocolate", "strawberry", "vanilla",
    # 加工过的同一种东西: 罐头蘑菇叫「MUSHROOMS PIECES & STEMS」
    "stem", "canned", "pickled", "marinated", "stuffed", "dried", "dehydrated",
})


def parse_branded(payload: dict, brand: str, product: str | None) -> BrandedMatch | None:
    """在品牌库搜索结果里挑一条: 牌子必须对上(brandName / brandOwner / 描述里有这个牌子),
    商品名的每个词(FORMAT_WORDS 除外)都要出现在描述里 —— 口味、品种对不上就不要(Logan
    2026-12-28「要准确」: 辛拉面 Toomba 不能配成原味辛拉面, 裹粉大虾不能配成椰子虾);
    描述里不能多出 OTHER_FOOD_WORDS(鲜蘑菇 ≠ 蘑菇意面酱);
    剩下的取多余的词最少的(「2% milk」优先普通款而不是 DHA 款), 并列取 USDA 排序靠前的。
    没有热量的记录跳过。"""
    want = _squash(brand)
    if not want:
        return None
    product_words = _tokens(product or "") - FORMAT_WORDS
    canned = "canned" in product_words      # 罐头番茄的包装上常只写「DICED TOMATOES」
    product_words -= {"canned"}
    if not product_words or is_vague(product):
        return None                         # 只知道牌子(或大类), 挑哪条都是猜
    ignore = _tokens(brand)
    best, best_score = None, None
    for food in payload.get("foods") or []:
        if food.get("fdcId") is None:
            continue
        owner = " ".join(str(food.get(k) or "") for k in ("brandName", "brandOwner"))
        description = str(food.get("description") or "")
        if want not in _squash(owner) and want not in _squash(description):
            continue
        values = _nutrients(food)
        calories = next((values[i] for i in ENERGY_PRIORITY if i in values), None)
        if calories is None:
            continue
        words = _tokens(_SIZE_RE.sub(" ", description))
        if not product_words <= words:
            continue
        extra = words - product_words - ignore
        other = extra & OTHER_FOOD_WORDS
        if canned:
            other -= {"canned"}
        if "ramen" in product_words:
            other -= {"soup"}               # 方便面包装上就叫「NOODLE SOUP」
        if other:
            continue
        score = -len(extra)
        if best_score is None or score > best_score:
            best_score = score
            best = _branded_match(food, calories, brand)
    return best


def _branded_match(food: dict, calories: float, brand: str = "") -> BrandedMatch:
    values = _nutrients(food)
    description = str(food.get("description") or "")
    serving = food.get("servingSize")
    tiny = isinstance(serving, (int, float)) and serving <= 5
    spice = "spice" in _tokens(str(food.get("foodCategory") or ""))
    # 没有 packageWeight 的新记录把净重写在描述里(「Mozzarella Cheese - 16oz - Good & Gather」)
    sizes = [p.strip() for p in _clean(description).split(" - ")[1:]]
    in_name = next((g for p in sizes if (g := package_grams(p))), None)
    return BrandedMatch(
        fdc_id=str(food["fdcId"]),
        description=description,
        brand=_clean(food.get("brandName") or brand or food.get("brandOwner")).title(),
        calories=calories,
        protein=values.get(NUTRIENT_PROTEIN),
        carbs=values.get(NUTRIENT_CARB),
        fat=values.get(NUTRIENT_FAT),
        package_grams=package_grams(food.get("packageWeight")) or in_name,
        label_rounded=calories == 0 and tiny and spice,
    )


def branded_query(brand: str, product: str | None) -> str:
    """「+alexia sweet potato waffle fries」: 牌子的每个词前加 + = 必须包含。
    实测(2026-12-28)不加 + 时 USDA 按商品名排序, Alexia 的商品排不进前 50(满屏 Kroger 薯条);
    加了以后结果只剩这个牌子(Alexia 共 70 条)。"""
    words = [re.sub(r"[^0-9a-z]", "", w) for w in normalize_name(brand).split()]
    plus = " ".join(f"+{w}" for w in words if w)
    return f"{plus} {normalize_name(product or '')}".strip()


async def _search_branded(query: str) -> dict:
    """真调 API 搜品牌库(测试里 monkeypatch 掉)。"""
    settings = get_settings()
    async with httpx.AsyncClient(timeout=settings.usda_timeout_seconds) as client:
        resp = await client.post(
            SEARCH_URL,
            headers=_auth(settings),
            json={"query": query, "dataType": ["Branded"], "pageSize": BRANDED_PAGE_SIZE},
        )
        resp.raise_for_status()
        return resp.json()


async def branded_lookup(brand: str | None, product: str | None) -> BrandedMatch | None:
    """按「牌子 + 英文商品名」查 USDA 品牌库。和 lookup 一样只是增强: 没配 key / 没牌子 /
    出错 → None(出错不缓存); 结果(包括「没对上」)在 Redis 存 30 天。"""
    if not brand or not brand.strip() or not get_settings().usda_api_key:
        return None
    query = branded_query(brand, product)
    key = BRANDED_CACHE_PREFIX + query
    cached = await cache_get(redis_client, key)
    if cached is not None:
        return BrandedMatch(**cached) if cached else None

    try:
        match = parse_branded(await _search_branded(query), brand, product)
        if match is None and not is_vague(product):
            # 牌子的词太常见时(Good & Gather 有 2600 多条, 实测)商品名排不上来: 要求每个词都有
            strict = strict_query(brand, product or "")
            if strict != query:
                match = parse_branded(await _search_branded(strict), brand, product)
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as e:
        logger.warning("USDA branded lookup failed for %r: %s", query, e)
        return None
    await cache_set(redis_client, key, asdict(match) if match else {}, ttl=CACHE_TTL)
    return match


# ── 用户自己搜商品(I32)──

MAX_PRODUCTS = 12
MAX_EXTRA_WORDS = 6       # 描述里多出太多词的是别的菜(「Smoked paprika seasoned chickpeas with …」)
_SPICE_WORDS = frozenset({"spice", "seasoning", "herb"})


def strict_query(brand: str, product: str) -> str:
    """每个词都必须有(+), 只说包装 / 大小的词不要求。"""
    words = re.findall(r"\d+(?:\.\d+)?%|[a-z0-9]+", normalize_name(product))
    need = [w for w in words if w not in FORMAT_WORDS and len(w) > 1]
    return " ".join([branded_query(brand, "").strip(), *(f"+{w}" for w in need)]).strip()


def parse_products(payload: dict, brand: str, product: str) -> list[BrandedMatch]:
    """搜索结果 → 给用户挑的列表: 牌子要对上(给了的话), 输入的每个词都要在描述 / 牌子里;
    多余词少的在前。同名同牌子的只留最新的一条。没给牌子时, 输入里得有一个词是牌子
    (「mccormick paprika」): 只写「garlic powder」会列出一堆不相干的牌子(线上实测)。
    只搜「spice」这类大类时按分类算, 不要南瓜香料味的燕麦。"""
    want_brand, words = _squash(brand), _tokens(product) - FORMAT_WORDS
    if not words:
        return []
    found: dict[tuple, tuple[tuple, BrandedMatch]] = {}
    for food in payload.get("foods") or []:
        if food.get("fdcId") is None:
            continue
        owner = _clean(" ".join(str(food.get(k) or "") for k in ("brandName", "brandOwner")))
        description = _clean(food.get("description"))
        if want_brand and want_brand not in _squash(owner) + " " + _squash(description):
            continue
        name_words = _tokens(_SIZE_RE.sub(" ", description))
        owner_words = _tokens(owner)
        if words <= _SPICE_WORDS:
            if not _SPICE_WORDS & _tokens(str(food.get("foodCategory") or "")):
                continue
        elif not words <= name_words | owner_words:
            continue
        if not want_brand and not words & owner_words:
            continue
        extra = len(name_words - words - owner_words)
        if extra > MAX_EXTRA_WORDS:
            continue
        values = _nutrients(food)
        calories = next((values[i] for i in ENERGY_PRIORITY if i in values), None)
        if calories is None:
            continue
        m = _branded_match(food, calories, brand)
        rank = (extra, -int(food["fdcId"]))
        key = (m.display_name().lower(), m.package_grams and round(m.package_grams))
        if key not in found or rank < found[key][0]:
            found[key] = (rank, m)
    return [m for _, m in sorted(found.values(), key=lambda x: x[0])][:MAX_PRODUCTS]


async def search_products(brand: str, product: str) -> list[BrandedMatch]:
    """在 USDA 品牌库搜商品给用户挑。没配 key / 出错 → [](出错不缓存)。"""
    if not get_settings().usda_api_key or not _tokens(product) - FORMAT_WORDS:
        return []
    query = strict_query(brand, product)
    key = PRODUCTS_CACHE_PREFIX + query
    cached = await cache_get(redis_client, key)
    if cached is not None:
        return [BrandedMatch(**m) for m in cached]
    try:
        found = parse_products(await _search_branded(query), brand, product)
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as e:
        logger.warning("USDA product search failed for %r: %s", query, e)
        return []
    await cache_set(redis_client, key, [asdict(m) for m in found], ttl=CACHE_TTL)
    return found


# ── 通用食材, 要准确(小票, I28 修订 9)──
#
# lookup 直接拿搜索第一条, 搜「shin ramyun toomba」也会返回点什么。小票上的名字五花八门,
# 核对页又要把配到的记录给用户看, 所以这里多取几条、按词挑, 对不上就 None(退回 AI 估算)。

# USDA 描述先写大类再写食物(「Nuts, almonds」「Crustaceans, shrimp」), 这些开头不算别的食物
_CATEGORY_WORDS = frozenset({
    "nut", "seed", "spice", "fish", "crustacean", "mollusk", "beverage", "alcoholic", "cereal",
    "snack",
})
# 食材做成的另一种东西(「Spices, onion powder」「Potato flour」)
_DERIVED_WORDS = OTHER_FOOD_WORDS | {
    "powder", "juice", "flour", "oil", "ring", "bread", "puree", "paste",
    # 线上实测: 「2% milk」配成淡炼乳(107 千卡), 「beer」配成低度啤酒
    "evaporated", "condensed", "light", "lite", "imitation", "substitute",
}
# 做熟的 / 发芽的: 有生的就不选
_PREPARED_WORDS = frozenset({
    "cooked", "boiled", "fried", "roasted", "baked", "steamed", "grilled", "microwaved",
    "sprout", "frozen", "heated", "prepared", "drained",
})


# 小番茄、青番茄这类特殊品种: 名字没说就不优先(实测「tomatoes」配成 Tomatoes, grape / green, raw)
_VARIETY_WORDS = frozenset({"grape", "cherry", "green", "orange", "yellow"})


# 香料本来就是干的、磨碎的、种子或叶子(「Spices, cumin seed」「Spices, oregano, dried」),
# 不算别的东西
_SPICE_FORMS = frozenset({"dried", "ground", "seed", "leaf", "whole"})


def parse_strict(payload: dict, name: str) -> UsdaMatch | None:
    """在通用库(Foundation + SR Legacy)结果里挑一条: 名字的每个词都要在描述里, 描述开头得是
    这种食物, 不能是加工品; 然后优先没做熟的、写明 raw 的、最常见的白色款(「mushrooms」→
    「Mushrooms, white, raw」)、多余词最少的。都不合适 → None。"""
    want = _tokens(name) - FORMAT_WORDS
    if not want or is_vague(name):
        return None
    best, best_score = None, None
    for food in payload.get("foods") or []:
        description = str(food.get("description") or "")
        words = _tokens(description)
        head, *rest = (_tokens(part) for part in description.split(","))
        extra = words - want
        forms = _SPICE_FORMS if head == {"spice"} else frozenset()
        if not want <= words or (extra - forms) & _DERIVED_WORDS:
            continue
        if not head & want:
            # 开头是大类: 后面得有一段就是这种食物(「…, beer, …」可以, 「…, root beer」不行)
            if not head & _CATEGORY_WORDS or not any(
                part & want and part <= want | forms for part in rest
            ):
                continue
        match = parse_first_food({"foods": [food]})
        if match is None:
            continue
        score = (not extra & _PREPARED_WORDS, "raw" in words, not extra & _VARIETY_WORDS,
                 "white" in words, -len(extra))
        if best_score is None or score > best_score:
            best, best_score = match, score
    return best


async def _search_strict(query: str) -> dict:
    """真调 API 搜通用库, 取 50 条来挑(测试里 monkeypatch 掉)。"""
    settings = get_settings()
    async with httpx.AsyncClient(timeout=settings.usda_timeout_seconds) as client:
        resp = await client.post(
            SEARCH_URL,
            headers=_auth(settings),
            json={"query": query, "dataType": DATA_TYPES, "pageSize": 50},
        )
        resp.raise_for_status()
        return resp.json()


async def lookup_strict(name: str | None) -> UsdaMatch | None:
    """同 lookup, 但对不上就 None, 不拿搜索第一条凑数。"""
    if not name or not get_settings().usda_api_key:
        return None
    query = normalize_name(name)
    key = STRICT_CACHE_PREFIX + query
    cached = await cache_get(redis_client, key)
    if cached is not None:
        return UsdaMatch(**cached) if cached else None
    try:
        payload = await _search_strict(query)
        match = parse_strict(payload, query)
        if match and (_tokens(match.description) - _tokens(query)) & _VARIETY_WORDS:
            # 只配到小番茄 / 青番茄: 普通款可能没排进前 50, 加上 raw 再搜一次
            more = await _search_strict(f"{query} red raw")
            foods = [*(payload.get("foods") or []), *(more.get("foods") or [])]
            match = parse_strict({"foods": foods}, query)
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as e:
        logger.warning("USDA strict lookup failed for %r: %s", query, e)
        return None
    await cache_set(redis_client, key, asdict(match) if match else {}, ttl=CACHE_TTL)
    return match


# ── 份量(E6, 修订 10)──

async def fetch_foods(fdc_ids: list[str], *, timeout: float | None = None) -> list[dict]:
    """真调 /v1/foods 取完整记录(含 foodPortions), 自动按 20 个一批。出错直接抛, 由调用方决定降级。
    format=full 默认带上全部营养素, 一批 15 条响应很大(线上 3 秒读超时); 份量不需要营养,
    只要一项热量(208)把响应压小。timeout 不传 = 设置里的 usda_timeout_seconds(AI 路径);
    运维命令传更长的。测试里 monkeypatch 掉。"""
    settings = get_settings()
    foods: list[dict] = []
    timeout = settings.usda_timeout_seconds if timeout is None else timeout
    async with httpx.AsyncClient(timeout=timeout) as client:
        for i in range(0, len(fdc_ids), FOODS_BATCH):
            resp = await client.post(
                FOODS_URL,
                headers=_auth(settings),
                json={
                    "fdcIds": [int(x) for x in fdc_ids[i:i + FOODS_BATCH]],
                    "format": "full", "nutrients": [208],
                },
            )
            resp.raise_for_status()
            foods.extend(f for f in resp.json() if isinstance(f, dict))
    return foods


async def portions_for(fdc_ids: Iterable[str]) -> dict[str, dict[str, Decimal]]:
    """AI 新建食材时用(E6): {fdc_id: {单位: 每 1 个多少克}}, 只含白名单单位。

    和 lookup 一样只是增强: 没配 key / 出错 → 缺的那几条当没有(记 warning, 不缓存)。
    结果(含「没有可用份量」)按 fdc_id 在 Redis 存 30 天。"""
    ids = sorted({str(x) for x in fdc_ids if x})
    if not ids or not get_settings().usda_api_key:
        return {}
    out: dict[str, dict[str, Decimal]] = {}
    todo = []
    for fdc in ids:
        cached = await cache_get(redis_client, PORTIONS_CACHE_PREFIX + fdc)
        if cached is None:
            todo.append(fdc)
        else:
            out[fdc] = {u: Decimal(g) for u, g in cached.items()}
    if not todo:
        return out
    try:
        foods = await fetch_foods(todo)
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as e:
        logger.warning("USDA portions failed for %s: %s", todo, e)
        return out
    got = {str(f.get("fdcId")): parse_portions(f).units for f in foods}
    for fdc in todo:
        units = got.get(fdc, {})
        out[fdc] = units
        await cache_set(
            redis_client, PORTIONS_CACHE_PREFIX + fdc,
            {u: str(g) for u, g in units.items()}, ttl=CACHE_TTL,
        )
    return out
