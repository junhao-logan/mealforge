# tests/recipes/test_build_variant.py
"""F6: build_variant —— 手动建菜谱 / AI 建菜谱共用的 variant 构建(纯函数, 不碰 db)。"""
from decimal import Decimal

import pytest

from app.core.errors import AppError
from app.ingredients.models import Ingredient
from app.recipes.services import build_variant


def _ing(id_, kcal, *, basis_unit="g", default_unit="g", grams_per_unit=None):
    return Ingredient(
        id=id_, name=f"i{id_}", name_i18n={},
        per_100g_calories=Decimal(kcal), per_100g_protein=Decimal("1"),
        per_100g_carbs=Decimal("1"), per_100g_fat=None,
        nutrition_basis_amount=Decimal("100"), nutrition_basis_unit=basis_unit,
        default_unit=default_unit, grams_per_unit=grams_per_unit,
    )


def test_builds_lines_converts_units_and_aggregates_nutrition():
    rice = _ing(1, "100")
    egg = _ing(2, "150", default_unit="piece", grams_per_unit=Decimal("50"))
    v = build_variant(
        [(rice, Decimal("200"), "g"), (egg, Decimal("2"), "piece")],
        name="std", instructions="x", servings=2,
    )
    assert v.name == "std" and v.servings == 2
    assert [(ri.ingredient_id, ri.quantity_grams, ri.input_amount, ri.input_unit)
            for ri in v.ingredients] == [
        (1, Decimal("200"), Decimal("200"), "g"),
        (2, Decimal("100"), Decimal("2"), "piece"),     # 2 个 × 50g → 100g(D5)
    ]
    assert v.ingredients[0].ingredient is rice           # 关联对象挂好(营养聚合要读)
    assert v.total_grams == Decimal("300")
    assert v.total_calories == Decimal("350")            # 200 + 150
    assert v.total_fat_g is None                         # 任一 unknown → NULL(D6)
    assert v.nutrition_computed_at is not None


def test_bad_unit_still_422():
    with pytest.raises(AppError) as e:
        build_variant([(_ing(1, "100"), Decimal("1"), "cup")], name="x", instructions="x")
    assert e.value.code == "ingredient.unit_not_allowed"
