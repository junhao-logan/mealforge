# app/ingredients/access.py
"""食材的共享小工具: 名字规范化、可见性(I11)、按 id 批量取名字与单位。

之前这三件事在 ingredients / recipes / ai / inventory / shopping 各写一份,
其中几处创建端点**漏了可见性校验** —— 能引用别人的私有食材(名字随后出现在自己的库存 / 采购里)。
统一到这里, 所有「用户传 ingredient_id 进来」的写入口都走 `ensure_visible_ingredients`。
"""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import case, exists, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.ingredients.models import Ingredient
from app.ingredients.units import attach_custom_units


def normalize_name(name: str) -> str:
    """lower + 去首尾空白 + 折叠连续空格。搜索、入库、种子、AI 去重共用。"""
    return " ".join(name.lower().split())


def escape_like(term: str) -> str:
    """LIKE 通配符转义(配合 escape='\\'): 搜「2%」不再匹配一切。"""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def translated_name_equals(norm: str):
    """任一译名(I18N-3)规范化后等于 norm。AI 新食材去重用。"""
    names = func.jsonb_each_text(Ingredient.name_i18n).table_valued("key", "value")
    return exists(select(1).select_from(names).where(func.lower(func.btrim(names.c.value)) == norm))


# ── 搜索(D-P6): search_text 生成列 + pg_trgm GIN 索引 ──

FUZZY_MIN_LEN = 4            # 容错只对 ≥4 个字符的纯 ASCII 词(英文); 短词 / 中文的相似度没意义
FUZZY_THRESHOLD = 0.5        # word_similarity 下限: 「chiken」对「chicken」正好 0.5


def name_contains(term: str):
    """搜索条件: 规范名或任一译名**包含**查询词(大小写、多余空白不敏感)。
    走 idx_ingredients_search_trgm; 以前的前缀匹配 + EXISTS(jsonb_each_text) 是整表扫描(#21)。"""
    pattern = "%" + escape_like(normalize_name(term)) + "%"
    return Ingredient.search_text.like(pattern, escape="\\")


def name_match_rank(term: str):
    """排序用(越小越靠前): 0 = 某个名字恰好等于查询词, 1 = 某个名字以它开头, 2 = 只是包含。
    search_text 里各名字以换行分隔, 前后补换行后用 LIKE 判断。
    搜 egg: egg → eggplant → holiday eggnog; 搜「蛋」:「蛋」→「蛋黄」→「鸡蛋」。"""
    t = escape_like(normalize_name(term))
    wrapped = literal("\n") + Ingredient.search_text + literal("\n")
    return case(
        (wrapped.like("%\n" + t + "\n%", escape="\\"), 0),
        (wrapped.like("%\n" + t + "%", escape="\\"), 1),
        else_=2,
    )


def fuzzy_eligible(term: str) -> bool:
    norm = normalize_name(term)
    return len(norm) >= FUZZY_MIN_LEN and norm.isascii()


def name_similar(term: str):
    """拼写容错条件: 查询词与 search_text 中某段的 word_similarity ≥ 阈值(阈值由调用方 SET LOCAL)。
    `词 <% 列` 可走 trigram 索引。"""
    return literal(normalize_name(term)).op("<%")(Ingredient.search_text)


def similarity_distance(term: str):
    """越像越小(1 - word_similarity), 容错结果按它排。"""
    return literal(normalize_name(term)).op("<<->")(Ingredient.search_text)


# 按基础语言码选排序规则(I18N-5)。collation 由迁移 e6b2d9a4c815 建(ICU, locale=zh → 拼音序);
# 以后要日文假名序等, 在这里加一项 + 一条迁移即可。
SORT_COLLATIONS: dict[str, str] = {"zh": "zh_pinyin"}


def localized_sort_key(lang: str | None):
    """按某语言的名字排序: 精确语言码 → 基础语言码(zh-CN → zh)→ 规范名。
    与前端 localName 同一顺序。中文用 ICU 排序规则按拼音排(I18N-5), 其他语言沿用库默认。"""
    if not lang:
        return Ingredient.name_normalized
    candidates = [func.lower(Ingredient.name_i18n[lang].astext)]
    base = lang.split("-")[0]
    if base != lang:
        candidates.append(func.lower(Ingredient.name_i18n[base].astext))
    key = func.coalesce(*candidates, Ingredient.name_normalized)
    collation = SORT_COLLATIONS.get(base.lower())
    return key.collate(collation) if collation else key


def local_name(name: str, name_i18n: dict | None, lang: str | None) -> str:
    """按语言挑名字: 精确语言码 → 基础语言码 → 规范名(与前端 lib/localName.js 同一规则)。"""
    names = name_i18n or {}
    if lang:
        for key in (lang, lang.split("-")[0]):
            if names.get(key):
                return names[key]
    return name


def visible_to(user_id):
    """可见性条件(I11): global 的 + 自己建的私有。"""
    return or_(Ingredient.visibility == "global", Ingredient.created_by_user_id == user_id)


async def ensure_visible_ingredients(
    db: AsyncSession, user_id, ids: Iterable[int]
) -> dict[int, Ingredient]:
    """按 id 批量取「当前用户看得见」的食材; 有任何一个不存在或不可见 → 404(不泄漏存在性)。
    返回的食材已挂好该用户可用的自定义单位(E1)。"""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    found = {
        ing.id: ing for ing in (await db.execute(
            select(Ingredient).where(Ingredient.id.in_(wanted), visible_to(user_id))
        )).scalars().all()
    }
    missing = sorted(wanted - found.keys())
    if missing:
        raise AppError(
            404, "ingredient.not_found", f"Ingredient {missing[0]} not found", id=missing[0]
        )
    # 写入口紧接着要按用户单位换算(resolve_quantity), 顺手挂上「内置 + 本人」的自定义单位(E1)
    await attach_custom_units(db, user_id, found.values())
    return found


async def ingredient_briefs(
    db: AsyncSession, ids: Iterable[int], *, units_for=None, with_units: bool = False,
    with_nutrition_for=None,
) -> dict[int, dict]:
    """食材名 + 规范单位(前端不必再分页拉 /ingredients, 也不会把「块」写成 g)。

    调用方传入的 id 都来自用户自己的数据(库存 / 清单 / 餐次), 可见性已在写入时保证。
    with_units=True 时再带上该用户可选的单位(E5: 采购结算选单位): unit_options / allowed_units,
    自定义单位按 units_for(用户 id)过滤, 多一次查询。
    with_nutrition_for=用户 id 时带上营养(I30: 库存页显示); 只有自己建的食材 editable。
    """
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    ingredients = (await db.execute(
        select(Ingredient).where(Ingredient.id.in_(wanted))
    )).scalars().all()
    if with_units:
        await attach_custom_units(db, units_for, ingredients)
    out = {}
    for ing in ingredients:
        brief = {
            "name": ing.name,
            "name_i18n": ing.name_i18n or {},
            "unit": ing.nutrition_basis_unit or "g",
        }
        if with_nutrition_for is not None:
            brief["nutrition"] = {
                "calories": ing.per_100g_calories, "protein": ing.per_100g_protein,
                "carbs": ing.per_100g_carbs, "fat": ing.per_100g_fat,
                "basis_amount": ing.nutrition_basis_amount,
                "source": ing.nutrition_source,
                "editable": ing.created_by_user_id == with_nutrition_for,
            }
        if with_units:
            brief["unit_options"] = ing.unit_options
            brief["allowed_units"] = ing.allowed_units
        out[ing.id] = brief
    return out
