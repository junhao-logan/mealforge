# tests/inventory/test_display_unit.py
"""E3(I22): 库存页按「常用单位」显示 = 该用户最近一次入库这个食材时用的单位。

只影响 GET /inventory/reservations 返回的 ingredients[*].display_unit(+ 换算用的单位列表);
存储 / 预留 / 扣减仍是规范单位。
"""
from datetime import timedelta
from decimal import Decimal

import pytest

from app.ingredients.models import IngredientUnit
from app.inventory.reservations import compute_reservations
from tests.factories import (
    make_entry,
    make_ingredient,
    make_plan,
    make_stock,
    make_user,
    make_variant,
    utc_today,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _rice(db, user, name="米饭e3"):
    rice = await make_ingredient(db, name)
    db.add(IngredientUnit(ingredient_id=rice.id, unit="碗", amount_in_canonical=Decimal("150"),
                          created_by_user_id=user.id))
    await db.flush()
    return rice


async def _stock(db, user, ing, grams, unit, amount):
    it = await make_stock(db, user, ing, grams)
    it.input_unit, it.input_amount = unit, Decimal(str(amount))
    await db.flush()
    return it


async def _brief(db, user, ing):
    res = await compute_reservations(db, user.id, today=utc_today(), with_units=True)
    return res["ingredients"][ing.id]


async def test_last_input_unit_is_display_unit(db):
    user = await make_user(db, "e3_a")
    rice = await _rice(db, user)
    await _stock(db, user, rice, 450, "碗", 3)

    b = await _brief(db, user, rice)
    assert b["unit"] == "g"
    assert b["display_unit"] == "碗"
    bowl = next(o for o in b["unit_options"] if o["unit"] == "碗")
    assert bowl["amount_in_canonical"] == Decimal("150")      # 前端据此 450 g → 3 碗


async def test_latest_batch_wins_including_depleted(db):
    user = await make_user(db, "e3_b")
    rice = await _rice(db, user)
    await _stock(db, user, rice, 450, "碗", 3)
    newer = await _stock(db, user, rice, 500, "斤", 1)          # 固定换算单位也算
    assert (await _brief(db, user, rice))["display_unit"] == "斤"

    newer.quantity_grams = Decimal("0")                         # 用完了: 还是「上次怎么买的」
    await db.flush()
    assert (await _brief(db, user, rice))["display_unit"] == "斤"


async def test_unavailable_unit_falls_back_to_canonical(db):
    user = await make_user(db, "e3_c")
    other = await make_user(db, "e3_c_other")
    rice = await _rice(db, other)                               # 「碗」是别人的私人单位
    await _stock(db, user, rice, 300, "碗", 2)
    assert (await _brief(db, user, rice))["display_unit"] == "g"


async def test_other_users_batches_dont_count(db):
    user = await make_user(db, "e3_d")
    other = await make_user(db, "e3_d_other")
    rice = await _rice(db, user)
    await _stock(db, user, rice, 300, "g", 300)
    await _stock(db, other, rice, 500, "斤", 1)
    assert (await _brief(db, user, rice))["display_unit"] == "g"


async def test_shortfall_only_ingredient_uses_canonical(db):
    user = await make_user(db, "e3_e")
    rice = await _rice(db, user)
    today = utc_today()
    plan = await make_plan(db, user, start=today, end=today + timedelta(days=6))
    await make_entry(db, plan, await make_variant(db, (rice, 200)), servings=1, day=today)

    b = await _brief(db, user, rice)
    assert b["display_unit"] == "g"


async def test_internal_calls_skip_units(db):
    user = await make_user(db, "e3_f")
    rice = await _rice(db, user)
    await _stock(db, user, rice, 450, "碗", 3)
    res = await compute_reservations(db, user.id, today=utc_today())
    assert "display_unit" not in res["ingredients"][rice.id]
    assert "unit_options" not in res["ingredients"][rice.id]


async def test_endpoint_returns_display_unit(api_client):
    client, session, user = api_client
    rice = await _rice(session, user, "米饭e3api")
    r = await client.post("/inventory", json={
        "ingredient_id": rice.id, "input_amount": 2, "input_unit": "碗",
    })
    assert r.status_code == 201, r.text

    res = (await client.get("/inventory/reservations")).json()
    brief = res["ingredients"][str(rice.id)]
    assert brief["display_unit"] == "碗"
    assert "碗" in brief["allowed_units"]
    assert any(o["unit"] == "碗" for o in brief["unit_options"])
