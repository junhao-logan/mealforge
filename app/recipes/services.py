from __future__ import annotations

from datetime import UTC, date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.ingredients.models import Ingredient
from app.ingredients.units import options_for, unit_factor
from app.inventory.models import InventoryItem
from app.recipes.models import Recipe, RecipeIngredient, RecipeVariant


def recipe_visible_to(user_id):
    """菜谱可见性(I11): global 的 + 自己建的。菜谱列表 / 详情 / 推荐 / AI 目录 / 排餐共用。"""
    return or_(Recipe.visibility == "global", Recipe.created_by_user_id == user_id)


def resolve_quantity(
    ingredient: Ingredient, input_amount: Decimal, input_unit: str
) -> Decimal:
    """把'用户单位 + 数量'换算成该食材【规范单位】下的量(A2, E1)。

    规范单位 = ingredient.nutrition_basis_unit(质量食材为 'g'/'ml', 单位本位为 '块'/'个' 等)。
    可选单位与系数来自 ingredient.unit_options(D-E1): 规范单位(×1)、展示单位(× grams_per_unit)、
    固定换算(斤 / 两 / kg…)、自定义单位(ingredient_units 表, 需先 attach_custom_units ——
    ensure_visible_ingredients 已经挂好)。不在其中 → 422。
    兜底: 未从 DB 刷新时 nutrition_basis_unit 可能为 None, 视为 'g'。
    """
    factor = unit_factor(ingredient, input_unit)
    if factor is not None:
        return _within_limit(ingredient, input_amount * factor)
    allowed = [o["unit"] for o in options_for(ingredient)]
    raise AppError(
        422, "ingredient.unit_not_allowed",
        f"Ingredient '{ingredient.name}' only supports units {allowed}, got '{input_unit}'",
        name=ingredient.name, name_i18n=ingredient.name_i18n or {},
        unit=input_unit, allowed=allowed,
    )


# 换算后的规范量上限: 最窄的存储列是 recipe_ingredients.quantity_grams Numeric(8,2)。
# 所有换算都经过 resolve_quantity, 在这里拦一次, 超大输入返回 422 而不是入库时 500。
QUANTITY_MAX = Decimal("999999")


def _within_limit(ingredient: Ingredient, quantity: Decimal) -> Decimal:
    if quantity > QUANTITY_MAX:
        raise AppError(
            422, "ingredient.quantity_too_large",
            f"Quantity too large for ingredient '{ingredient.name}'",
            name=ingredient.name, name_i18n=ingredient.name_i18n or {},
        )
    return quantity


def compute_variant_nutrition(variant: RecipeVariant) -> None:
    """D6: 聚合配料营养,写回 variant 的缓存列。原地修改,不返回。

    前提: variant.ingredients 已加载, 且每条 .ingredient 关系已加载。
    NULL 传播: 任一配料的某营养是 NULL(unknown), 该营养总和也设 NULL(D2 延续,
    不把 unknown 当 0)。
    """
    total_grams = Decimal("0")
    # 四宏量分别累加; None 标记表示遇到了 unknown, 该项最终为 NULL
    sums: dict[str, Decimal | None] = {
        "calories": Decimal("0"), "protein": Decimal("0"),
        "carbs": Decimal("0"), "fat": Decimal("0"),
    }
    # per-100g 营养字段名映射
    fields = {
        "calories": "per_100g_calories", "protein": "per_100g_protein",
        "carbs": "per_100g_carbs", "fat": "per_100g_fat",
    }

    for ri in variant.ingredients:
        qty = ri.quantity_grams   # 规范单位下的量(质量食材=克, 单位本位=个/块)
        total_grams += qty
        ing = ri.ingredient
        # 营养基准: 每 basis_amount 个规范单位。兜底 100(未刷新的对象)。
        basis_amount = ing.nutrition_basis_amount or Decimal("100")
        for key, col in fields.items():
            if sums[key] is None:
                continue  # 已被标记 unknown, 跳过
            per_basis = getattr(ing, col)
            if per_basis is None:
                sums[key] = None  # 这条食材该营养未知 → 整道菜该项 unknown
            else:
                sums[key] += per_basis * qty / basis_amount

    variant.total_grams = total_grams
    variant.total_calories = sums["calories"]
    variant.total_protein_g = sums["protein"]
    variant.total_carbs_g = sums["carbs"]
    variant.total_fat_g = sums["fat"]
    # nutrition_computed_at 用 DB 时间, 这里用 Python now 也可; 简单起见标记已算
    from datetime import datetime
    variant.nutrition_computed_at = datetime.now(UTC)


async def recompute_variants_using(db: AsyncSession, ingredient_id: int) -> None:
    """食材的营养改了(I30): 重算所有用到它的做法的缓存列。不 commit。
    只有自己建的私有食材能改, 所以涉及的都是本人的菜谱。"""
    variants = (await db.execute(
        select(RecipeVariant)
        .where(RecipeVariant.id.in_(
            select(RecipeIngredient.recipe_variant_id)
            .where(RecipeIngredient.ingredient_id == ingredient_id)
        ))
        .options(selectinload(RecipeVariant.ingredients).selectinload(RecipeIngredient.ingredient))
    )).scalars().all()
    for v in variants:
        compute_variant_nutrition(v)


def build_variant(lines, **fields) -> RecipeVariant:
    """建一个 variant(含配料行)并算好营养缓存列(D6)。手动建菜谱 / AI 建菜谱共用(F6)。

    lines: [(ingredient, input_amount, input_unit)] —— ingredient 须已查出且调用方已做可见性校验。
    fields: RecipeVariant 自身字段(name / instructions / servings ...), 原样传给构造函数。
    每行经 resolve_quantity 换算成规范单位量(D5, 超大输入 422); 不挂 recipe、不 add、不 flush,
    由调用方决定事务边界。
    """
    variant = RecipeVariant(**fields)
    for ingredient, amount, unit in lines:
        ri = RecipeIngredient(
            ingredient_id=ingredient.id,
            quantity_grams=resolve_quantity(ingredient, amount, unit),
            input_amount=amount,
            input_unit=unit,
        )
        ri.ingredient = ingredient   # 关联对象, 供营养聚合读 per-基准 营养
        variant.ingredients.append(ri)
    compute_variant_nutrition(variant)
    return variant

async def recommend_recipes(
    db: AsyncSession, user, *, max_missing: int = 2, usable_on: date | None = None,
) -> list[dict]:
    """反向推荐(功能B): 库存能做哪些【已有可见菜谱的做法】。

    以 variant 为单位。每样配料按库存判定三态(D-R1 增强: 从"只看有无"升级为看克数):
      - have    : 库存有该食材且总量 >= 配方需求
      - partial : 库存有该食材但总量 < 配方需求(不够)
      - missing : 库存完全没有该食材

    缺料数(missing_count)= partial + missing 的数量(不够或没有都算"缺")。
    返回完整食材清单(ingredients)供前端可视化, 同时保留 missing_ingredients 向后兼容。
    按缺料数升序: 全齐最前, 缺 ≤max_missing 列出, 缺太多过滤。

    无 N+1: 几条固定查询 + 内存运算。
    usable_on: 给了就不算那天已过期的批次(AI 工具用, D-AI13); 不给 = 原行为, 全部批次都算。
    """
    # 1. 我库存: 每样食材的总克数(同食材多批次求和)
    stock_stmt = (
        select(InventoryItem.ingredient_id, func.sum(InventoryItem.quantity_grams))
        .where(InventoryItem.user_id == user.id, InventoryItem.quantity_grams > 0)
        .group_by(InventoryItem.ingredient_id)
    )
    if usable_on is not None:
        stock_stmt = stock_stmt.where(
            or_(InventoryItem.expires_at.is_(None), InventoryItem.expires_at >= usable_on)
        )
    stock_grams = {r[0]: r[1] for r in (await db.execute(stock_stmt)).all()}

    # 2. 一次拉全: 可见菜谱的 variant + 每条配料(id/名字/需求克数)
    rows_stmt = (
        select(
            Recipe.id, Recipe.name,
            RecipeVariant.id, RecipeVariant.name,
            RecipeIngredient.ingredient_id, Ingredient.name, Ingredient.name_i18n,
            RecipeIngredient.quantity_grams,
        )
        .join(RecipeVariant, RecipeVariant.recipe_id == Recipe.id)
        .join(RecipeIngredient, RecipeIngredient.recipe_variant_id == RecipeVariant.id)
        .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
        .where(recipe_visible_to(user.id))
    )
    rows = (await db.execute(rows_stmt)).all()

    # 3. 内存聚合: 按 variant 归组, 每样配料判三态
    variants: dict[int, dict] = {}
    for r_id, r_name, v_id, v_name, ing_id, ing_name, ing_i18n, need_grams in rows:
        v = variants.setdefault(v_id, {
            "recipe_id": r_id, "recipe_name": r_name,
            "variant_id": v_id, "variant_name": v_name,
            "ingredients": [],
        })
        have_grams = stock_grams.get(ing_id)
        if have_grams is None:
            status = "missing"                       # 库存完全没有
        elif need_grams is not None and have_grams < need_grams:
            status = "partial"                       # 有但不够
        else:
            status = "have"                          # 够(或配方未标克数)
        v["ingredients"].append({
            "id": ing_id, "name": ing_name, "name_i18n": ing_i18n or {}, "status": status,
        })

    # 4. 过滤 + 排序: 缺料数(partial+missing) <= max_missing 才留
    result = []
    for v in variants.values():
        missing = [i for i in v["ingredients"] if i["status"] == "missing"]
        short = [i for i in v["ingredients"] if i["status"] in ("missing", "partial")]
        if len(short) <= max_missing:
            v["missing_count"] = len(short)
            # 向后兼容: missing_ingredients 保留(只含完全没有的)
            v["missing_ingredients"] = [
                {"id": i["id"], "name": i["name"], "name_i18n": i["name_i18n"]} for i in missing
            ]
            result.append(v)
    result.sort(key=lambda x: (x["missing_count"], x["recipe_id"], x["variant_id"]))
    return result