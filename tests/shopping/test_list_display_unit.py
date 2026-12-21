# tests/shopping/test_list_display_unit.py
"""I24: 采购清单 / 缺口页按「常用单位」显示。

规则同库存页(I22) = 该用户最近一次入库这个食材用的单位。

只多返回 display_unit(+ 缺口行的单位列表); needed_grams / 缺口量等仍是规范单位。
"""
from decimal import Decimal

import pytest

from app.ingredients.models import Ingredient
from app.shopping.services import compute_preview
from tests.factories import TODAY, WEEK_END, make_entry, make_plan, make_shopping_list, make_variant

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _rice(db, name) -> Ingredient:
    ing = Ingredient(
        name=name, name_normalized=name, visibility="global",
        nutrition_basis_amount=Decimal("100"), nutrition_basis_unit="g",
    )
    db.add(ing)
    await db.flush()
    return ing


async def _add_bowl(client, rice):
    r = await client.post(f"/ingredients/{rice.id}/units",
                          json={"unit": "碗", "amount_in_canonical": 150})
    assert r.status_code == 201, r.text
    return next(o for o in r.json()["unit_options"] if o["unit"] == "碗")


async def _stock_in(client, ing, amount, unit):
    r = await client.post("/inventory", json={
        "ingredient_id": ing.id, "input_amount": amount, "input_unit": unit, "location": "pantry",
    })
    assert r.status_code == 201, r.text


async def _list_item(client, db, user, ing, needed=450):
    sl = await make_shopping_list(db, user)
    await db.flush()
    r = await client.post(f"/shopping-lists/{sl.id}/items",
                          json={"ingredient_id": ing.id, "needed_grams": needed})
    assert r.status_code == 201, r.text
    return sl, r.json()


async def test_list_item_uses_last_stock_in_unit(api_client):
    """按「碗」入过库 → 清单条目 display_unit = 碗; needed_grams 不变(仍是规范量)。"""
    client, db, user = api_client
    rice = await _rice(db, "rice_i24_list")
    await _add_bowl(client, rice)
    await _stock_in(client, rice, 3, "碗")

    sl, item = await _list_item(client, db, user, rice)
    assert item["unit"] == "g" and item["display_unit"] == "碗"
    assert Decimal(str(item["needed_grams"])) == 450

    detail = (await client.get(f"/shopping-lists/{sl.id}")).json()
    [row] = [it for it in detail["items"] if it["ingredient_id"] == rice.id]
    assert row["display_unit"] == "碗"


async def test_purchase_in_new_unit_changes_display_unit(api_client):
    """采购结算也是入库: 按「斤」买一次, 之后清单和库存页都按斤显示。"""
    client, db, user = api_client
    rice = await _rice(db, "rice_i24_switch")
    await _add_bowl(client, rice)
    await _stock_in(client, rice, 3, "碗")

    sl, item = await _list_item(client, db, user, rice)
    r = await client.patch(
        f"/shopping-lists/{sl.id}/items/{item['id']}/purchase",
        json={"purchased_amount": 1, "purchased_unit": "斤", "location": "pantry"},
    )
    assert r.status_code == 200, r.text

    _, item2 = await _list_item(client, db, user, rice)
    assert item2["display_unit"] == "斤"
    res = (await client.get("/inventory/reservations")).json()
    assert res["ingredients"][str(rice.id)]["display_unit"] == "斤"


async def test_fallbacks_to_canonical(api_client):
    """没入过库 → 规范单位; 纯文本项 → 规范单位(g)。"""
    client, db, user = api_client
    rice = await _rice(db, "rice_i24_never")
    sl, item = await _list_item(client, db, user, rice)
    assert item["display_unit"] == "g"

    r = await client.post(f"/shopping-lists/{sl.id}/items", json={"item_name": "kitchen paper i24"})
    assert r.status_code == 201, r.text
    assert r.json()["display_unit"] == "g"


async def test_deleted_custom_unit_falls_back(api_client):
    """上次用的私人单位删了 → 退回规范单位, 不会显示一个换算不了的单位。"""
    client, db, user = api_client
    rice = await _rice(db, "rice_i24_deleted")
    bowl = await _add_bowl(client, rice)
    await _stock_in(client, rice, 3, "碗")
    r = await client.delete(f"/ingredients/{rice.id}/units/{bowl['id']}")
    assert r.status_code == 200, r.text

    _, item = await _list_item(client, db, user, rice)
    assert item["display_unit"] == "g"


async def test_preview_rows_carry_display_unit_and_options(api_client):
    """缺口页: 每行带 display_unit + unit_options / allowed_units; 数量字段仍是规范单位。"""
    client, db, user = api_client
    rice = await _rice(db, "rice_i24_preview")
    await _add_bowl(client, rice)
    await _stock_in(client, rice, 1, "碗")                 # 有 150 g
    v = await make_variant(db, (rice, 300))
    p = await make_plan(db, user)
    await make_entry(db, p, v, servings=1)                 # 需 300 g → 缺 150 g
    await db.flush()

    [row] = [r for r in await compute_preview(db, user.id, TODAY, WEEK_END, today=TODAY)
             if r["ingredient_id"] == rice.id]
    assert row["display_unit"] == "碗"
    assert "碗" in row["allowed_units"]
    assert row["projected_remaining_grams"] == Decimal("-150.00")

    r = await client.get("/shopping-lists/preview",
                         params={"start_date": TODAY.isoformat(), "end_date": WEEK_END.isoformat()})
    assert r.status_code == 200, r.text
    [api_row] = [x for x in r.json() if x["ingredient_id"] == rice.id]
    assert api_row["display_unit"] == "碗"
    bowl = next(o for o in api_row["unit_options"] if o["unit"] == "碗")
    assert Decimal(str(bowl["amount_in_canonical"])) == 150
