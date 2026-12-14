# tests/meal_plans/test_entry_demand.py
"""F6: 需求构建的共享函数(采购缺口 / 库存预留 / 完成扣减三处共用)。

entry_demand 是纯函数(同步, 不加 asyncio 标记); ingredients_by_variant 需要 db。
"""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.meal_plans.services import entry_demand, ingredients_by_variant
from tests.factories import make_ingredient, make_variant

_db_test = pytest.mark.asyncio(loop_scope="session")


def _ri(ing_id, grams):
    return SimpleNamespace(ingredient_id=ing_id, quantity_grams=Decimal(str(grams)))


def _entry(servings):
    return SimpleNamespace(servings=Decimal(str(servings)))


def test_same_ingredient_lines_merge_in_recipe_order():
    """同一食材在配方里出现两次 → 合并成一项; 键顺序 = 配方里第一次出现的顺序。"""
    needs = entry_demand([_ri(2, 100), _ri(1, 50), _ri(2, 30)], _entry(1))
    assert needs == {2: Decimal("130"), 1: Decimal("50")}
    assert list(needs) == [2, 1]


def test_servings_multiplier_applies_per_line():
    """需求 = 配方用量 × 本餐份数(I13)。"""
    assert entry_demand([_ri(1, 100)], _entry("1.5")) == {1: Decimal("150.0")}


def test_not_quantized_here():
    """不在这里量化到 0.01: 量化时机由调用方决定(预留 / 扣减逐餐, 采购先加总)。"""
    needs = entry_demand([_ri(1, "33.33")], _entry("1.5"))
    assert needs[1] == Decimal("49.995")


def test_empty_recipe_has_no_demand():
    assert entry_demand([], _entry(2)) == {}


@_db_test
async def test_ingredients_by_variant_groups_and_orders(db):
    a = await make_ingredient(db, "f6_a")
    b = await make_ingredient(db, "f6_b")
    v1 = await make_variant(db, (b, 10), (a, 20))
    v2 = await make_variant(db, (a, 5))
    out = await ingredients_by_variant(db, [v1.id, v2.id, v1.id])
    assert [ri.ingredient_id for ri in out[v1.id]] == [b.id, a.id]   # 按配料 id = 配方顺序
    assert [ri.ingredient_id for ri in out[v2.id]] == [a.id]
    assert out.get(-1, []) == []                                      # 没有的 variant → 空


@_db_test
async def test_ingredients_by_variant_empty_input(db):
    assert dict(await ingredients_by_variant(db, set())) == {}
