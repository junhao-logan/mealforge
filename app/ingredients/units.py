# app/ingredients/units.py
"""食材多单位(E1, D-E1): 每个食材对某个用户可选的单位 + 换算到规范单位的系数。

一个食材的单位有四种来源, 按这个顺序给前端(下拉框第一项 = 默认选中):
  1. primary  —— 食材自带的展示单位(D4: default_unit + grams_per_unit, 如鸡胸 1 piece = 120 g),
                 只有规范单位是 g/ml 时才有。保持旧行为: 原来它就排第一。
  2. canonical —— 规范单位本身(nutrition_basis_unit), 系数 1。
  3. fixed    —— 固定换算, 写在代码里不进表: g → kg / 斤 / 两 / lb / oz,
                 ml → L / 汤匙 / 茶匙 / gal / qt / fl oz。
  4. builtin / custom —— ingredient_units 表: 跟着食材走的(created_by 为空, 含 USDA 导入的份量, E6)
                 和当前用户自己加的; 两者同名时用户自己的优先。

存储永远是规范单位量, 单位只在输入那一刻经 resolve_quantity 换算 —— 营养聚合、库存扣减、
采购缺口的计算路径都不用改。
"""
from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError

# 固定换算: 规范单位 → {单位: 1 个该单位 = 多少规范单位}。单位值与前端 lib/units.js 一致。
# 汤匙 / 茶匙只给 ml: 按体积是固定的, 按克(一勺面粉 vs 一勺油)不是。
# 英美制(小票导入, I25): 美国小票按磅 / 盎司 / 加仑计价, 不认这些就对不上数量。
# oz 只给 g(重量盎司), 液量盎司单独叫 fl oz 给 ml; 用美制液量(1 gal = 3.785 L)。
FIXED_CONVERSIONS: dict[str, dict[str, Decimal]] = {
    "g": {
        "kg": Decimal("1000"), "斤": Decimal("500"), "两": Decimal("50"),
        "lb": Decimal("453.592"), "oz": Decimal("28.3495"),
    },
    "ml": {
        "l": Decimal("1000"), "汤匙": Decimal("15"), "茶匙": Decimal("5"),
        "gal": Decimal("3785.41"), "qt": Decimal("946.353"), "fl oz": Decimal("29.5735"),
    },
}

# 一个用户在一个食材上最多加几个单位(防刷, 正常人用不到)
MAX_CUSTOM_UNITS_PER_INGREDIENT = 20

# 按营养反推时, 三大营养素「对不上」的判定(与 D-AI12 同一思路: 相对差和绝对差都要超):
# 用户填的值和「按热量反推的克数 × 食材每克营养」相差超过较大值的 25%, 并且超过 2 g。
# 只看相对差, 0.3 g vs 0.5 g 也算对不上; 只看绝对差, 60 g vs 63 g 也算对不上。
MACRO_MISMATCH_RATIO = Decimal("0.25")
MACRO_MISMATCH_MIN_GRAMS = Decimal("2")
MACROS = ("protein", "carbs", "fat")


def canonical_unit(ingredient) -> str:
    return ingredient.nutrition_basis_unit or "g"


def _option(
    unit, amount, kind, *, id=None, defined_by=None, entered_nutrition=None, deletable=False
) -> dict:
    return {
        "id": id, "unit": unit, "amount_in_canonical": amount, "kind": kind,
        "defined_by": defined_by, "entered_nutrition": entered_nutrition, "deletable": deletable,
    }


def build_unit_options(ingredient, custom_units: Iterable) -> list[dict]:
    """该食材的全部可选单位(去重, 先到先得)。custom_units = 已按用户过滤好的 IngredientUnit 行。"""
    canonical = canonical_unit(ingredient)
    options: list[dict] = []
    seen: set[str] = set()

    def add(opt: dict) -> None:
        if opt["unit"] not in seen:
            seen.add(opt["unit"])
            options.append(opt)

    primary = ingredient.default_unit
    # 展示单位是 g/ml 本身时不算(ml 食材的 default_unit 曾被默认成 'g', 1 g = 1 ml 并不成立)
    if (
        canonical in FIXED_CONVERSIONS and primary
        and primary != canonical and primary not in FIXED_CONVERSIONS
    ):
        add(_option(ingredient.default_unit, ingredient.grams_per_unit, "primary"))
    add(_option(canonical, Decimal("1"), "canonical"))
    for unit, amount in FIXED_CONVERSIONS.get(canonical, {}).items():
        add(_option(unit, amount, "fixed"))
    # 内置在前, 私人在后; 各自按创建顺序。
    # 同名时私人的优先(E6): 内置单位可能是后来才导入的(USDA 份量), 不能把用户早就定义好的盖掉。
    custom_units = list(custom_units)
    private_names = {r.unit for r in custom_units if r.created_by_user_id is not None}
    for row in sorted(custom_units, key=lambda r: (r.created_by_user_id is not None, r.id or 0)):
        is_custom = row.created_by_user_id is not None
        if not is_custom and row.unit in private_names:
            continue
        add(_option(
            row.unit, row.amount_in_canonical, "custom" if is_custom else "builtin",
            id=row.id, defined_by=row.defined_by, deletable=is_custom,
            entered_nutrition=row.entered_nutrition if is_custom else None,
        ))
    return options


def options_for(ingredient) -> list[dict]:
    """同 Ingredient.unit_options, 但只要求对象有那几个列属性(测试里的轻量替身也能用)。"""
    return build_unit_options(ingredient, getattr(ingredient, "custom_units", None) or [])


def unit_factor(ingredient, unit: str) -> Decimal | None:
    """1 个 unit = 多少规范单位量; 该食材(对当前用户)不支持这个单位时返回 None。"""
    for opt in options_for(ingredient):
        if opt["unit"] == unit:
            return opt["amount_in_canonical"]
    return None


async def attach_custom_units(db: AsyncSession, user_id, ingredients: Iterable) -> None:
    """一次查询把「内置 + 该用户的」自定义单位挂到每个食材实例的 custom_units 上。

    读路径(食材列表)和写路径(ensure_visible_ingredients)都走这里, 之后 unit_options /
    allowed_units / resolve_quantity 才认得自定义单位。
    """
    from app.ingredients.models import IngredientUnit

    by_id = {ing.id: ing for ing in ingredients}
    for ing in by_id.values():
        ing.custom_units = []
    if not by_id:
        return
    owner = IngredientUnit.created_by_user_id.is_(None)
    if user_id is not None:
        owner = or_(owner, IngredientUnit.created_by_user_id == user_id)
    rows = (await db.execute(
        select(IngredientUnit)
        .where(IngredientUnit.ingredient_id.in_(by_id.keys()), owner)
        .order_by(IngredientUnit.id)
    )).scalars().all()
    for row in rows:
        by_id[row.ingredient_id].custom_units.append(row)


def per_canonical(ingredient, field: str) -> Decimal | None:
    """每 1 个规范单位的某项营养(食材营养按「每 nutrition_basis_amount 个规范单位」存)。"""
    value = getattr(ingredient, f"per_100g_{field}")
    basis = ingredient.nutrition_basis_amount or Decimal("100")
    return None if value is None else Decimal(value) / Decimal(basis)


def derive_amount_from_nutrition(
    ingredient, nutrition: dict[str, Decimal | None], *, accept_mismatch: bool
) -> Decimal:
    """用户填「1 碗的营养」→ 按热量反推 1 碗 = 多少规范单位量(D-E1)。

    · 食材或用户的热量未知 / 为 0 → 没法反推, 422 ingredient.unit_needs_amount(请直接填换算量)。
    · 蛋白质 / 碳水 / 脂肪任一项与反推结果对不上(双阈值) → 409 ingredient.unit_nutrition_mismatch,
      带上反推量和「按比例应是多少」, 前端提示可能是另一种食物(建成新食物), 或确认后带
      accept_mismatch=true 再提交(只认热量, 其余按食材比例)。
    例: 白米(生) 365 kcal / 100 g, 一碗米饭 200 kcal → 1 碗 ≈ 54.8 g 生米, 碳水 43.9 g 对得上。
    """
    base_cal = per_canonical(ingredient, "calories")
    user_cal = nutrition.get("calories")
    if not base_cal or not user_cal:
        raise AppError(
            422, "ingredient.unit_needs_amount",
            f"Cannot derive the unit size of '{ingredient.name}' from nutrition; "
            "give the amount instead",
            name=ingredient.name, name_i18n=ingredient.name_i18n or {},
        )
    amount = Decimal(user_cal) / base_cal

    mismatched = []
    for field in MACROS:
        entered = nutrition.get(field)
        base = per_canonical(ingredient, field)
        if entered is None or base is None:
            continue    # 任一方未知就不比(D2: 未知 ≠ 0)
        expected = amount * base
        diff = abs(Decimal(entered) - expected)
        larger = max(Decimal(entered), expected)
        if diff > MACRO_MISMATCH_MIN_GRAMS and diff > MACRO_MISMATCH_RATIO * larger:
            mismatched.append({
                "field": field,
                "entered": float(entered),
                "expected": float(round(expected, 1)),
            })
    if mismatched and not accept_mismatch:
        raise AppError(
            409, "ingredient.unit_nutrition_mismatch",
            f"Nutrition entered for this unit does not match '{ingredient.name}'",
            name=ingredient.name, name_i18n=ingredient.name_i18n or {},
            amount=float(round(amount, 2)), unit=canonical_unit(ingredient),
            mismatched=mismatched,
        )
    return amount
