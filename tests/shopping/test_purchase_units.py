# tests/shopping/test_purchase_units.py
"""E5 采购结算选单位: 清单条目带上可选单位, 按「斤」「碗」结算时入库量换算成规范单位。

换算本身在 E1 的 resolve_quantity(入库那一刻); 这里验证采购这个入口接上了, 且私人单位不串号。
"""
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.auth.dependencies import get_current_user
from app.ingredients.models import Ingredient
from app.inventory.models import InventoryItem
from app.main import app
from app.users.models import User
from tests.factories import error_code, make_shopping_list

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _rice(db, name) -> Ingredient:
    ing = Ingredient(
        name=name, name_normalized=name, visibility="global",
        nutrition_basis_amount=Decimal("100"), nutrition_basis_unit="g",
        default_unit="cup", grams_per_unit=Decimal("185"),
    )
    db.add(ing)
    await db.flush()
    return ing


async def _list_with(client, db, user, ing, needed=450):
    sl = await make_shopping_list(db, user)
    await db.flush()
    r = await client.post(f"/shopping-lists/{sl.id}/items",
                          json={"ingredient_id": ing.id, "needed_grams": needed})
    assert r.status_code == 201, r.text
    return sl, r.json()


async def _purchase(client, sl, item, amount, unit):
    return await client.patch(
        f"/shopping-lists/{sl.id}/items/{item['id']}/purchase",
        json={"purchased_amount": amount, "purchased_unit": unit, "location": "pantry"},
    )


async def test_items_carry_unit_options(api_client):
    """清单条目带上和食材接口同样的单位列表(含自己加的单位), 纯文本项为空。"""
    client, db, user = api_client
    rice = await _rice(db, "rice_e5_opts")
    r = await client.post(f"/ingredients/{rice.id}/units",
                          json={"unit": "碗", "amount_in_canonical": 150})
    assert r.status_code == 201, r.text
    sl, item = await _list_with(client, db, user, rice)

    assert item["allowed_units"][:2] == ["cup", "g"]
    assert {"斤", "两", "kg", "碗"} <= set(item["allowed_units"])
    bowl = next(o for o in item["unit_options"] if o["unit"] == "碗")
    assert Decimal(str(bowl["amount_in_canonical"])) == 150 and bowl["kind"] == "custom"

    r = await client.post(f"/shopping-lists/{sl.id}/items", json={"item_name": "kitchen paper"})
    assert r.status_code == 201, r.text
    detail = (await client.get(f"/shopping-lists/{sl.id}")).json()
    text_item = next(it for it in detail["items"] if it["ingredient_id"] is None)
    assert text_item["unit_options"] == [] and text_item["allowed_units"] == []
    rice_item = next(it for it in detail["items"] if it["ingredient_id"] == rice.id)
    assert "碗" in rice_item["allowed_units"]


async def test_purchase_in_jin_and_custom_unit(api_client):
    """2 斤 → 入库 1000 g; 3 碗(1 碗 = 150 g)→ 450 g。记录保留用户填的原样。"""
    client, db, user = api_client
    rice = await _rice(db, "rice_e5_buy")
    await client.post(f"/ingredients/{rice.id}/units",
                      json={"unit": "碗", "amount_in_canonical": 150})

    sl, item = await _list_with(client, db, user, rice)
    r = await _purchase(client, sl, item, 2, "斤")
    assert r.status_code == 200, r.text
    body = r.json()
    assert Decimal(str(body["purchased_amount"])) == 2 and body["purchased_unit"] == "斤"
    assert Decimal(str(body["purchased_grams"])) == 1000

    sl2, item2 = await _list_with(client, db, user, rice)
    r = await _purchase(client, sl2, item2, 3, "碗")
    assert r.status_code == 200, r.text
    assert Decimal(str(r.json()["purchased_grams"])) == 450

    batches = (await db.execute(
        select(InventoryItem.quantity_grams, InventoryItem.input_unit)
        .where(InventoryItem.ingredient_id == rice.id).order_by(InventoryItem.id)
    )).all()
    assert [(Decimal(q), u) for q, u in batches] == [(1000, "斤"), (450, "碗")]


async def test_other_users_unit_not_offered_or_accepted(api_client):
    """别人加的「碗」不出现在我的清单里, 我拿它结算 → 422, 条目保持未购。"""
    client, db, user = api_client
    rice = await _rice(db, "rice_e5_private")
    other = User(clerk_user_id="e5_other_user")
    db.add(other)
    await db.flush()
    app.dependency_overrides[get_current_user] = lambda: other
    try:
        r = await client.post(f"/ingredients/{rice.id}/units",
                              json={"unit": "碗", "amount_in_canonical": 200})
        assert r.status_code == 201, r.text
    finally:
        app.dependency_overrides[get_current_user] = lambda: user

    sl, item = await _list_with(client, db, user, rice)
    assert "碗" not in item["allowed_units"]

    r = await _purchase(client, sl, item, 1, "碗")
    assert r.status_code == 422
    assert error_code(r) == "ingredient.unit_not_allowed"
    detail = (await client.get(f"/shopping-lists/{sl.id}")).json()
    assert detail["items"][0]["is_purchased"] is False
