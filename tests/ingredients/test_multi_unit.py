# tests/ingredients/test_multi_unit.py
"""E1 食材多单位(D-E1): 固定换算、私人自定义单位(填换算量 / 填营养反推)、可见性、删除。

存储一律是规范单位量 —— 这里只验证「输入那一刻」的换算和单位列表。
"""
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.auth.dependencies import get_current_user
from app.ingredients import router as ingredients_router
from app.ingredients.models import Ingredient, IngredientUnit
from app.inventory.models import InventoryItem
from app.main import app
from app.users.models import User
from tests.factories import error_code

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _rice(db) -> Ingredient:
    """白米(生), 内置: 每 100 g 365 kcal / 7.1 g 蛋白 / 80 g 碳水 / 0.7 g 脂肪;
    展示单位 cup = 185 g。"""
    ing = Ingredient(
        name="white rice (raw)", name_normalized="white rice (raw)",
        name_i18n={"en": "White rice (raw)", "zh": "白米（生）"}, visibility="global",
        per_100g_calories=Decimal("365"), per_100g_protein=Decimal("7.1"),
        per_100g_carbs=Decimal("80"), per_100g_fat=Decimal("0.7"),
        nutrition_basis_amount=Decimal("100"), nutrition_basis_unit="g",
        default_unit="cup", grams_per_unit=Decimal("185"),
    )
    db.add(ing)
    await db.flush()
    return ing


async def _stock_qty(db, ing_id) -> list[Decimal]:
    return list((await db.execute(
        select(InventoryItem.quantity_grams).where(InventoryItem.ingredient_id == ing_id)
        .order_by(InventoryItem.id)
    )).scalars().all())


async def _other_user(db, clerk="other_unit_user") -> User:
    other = User(clerk_user_id=clerk)
    db.add(other)
    await db.flush()
    return other


async def _add_unit(client, ing_id, unit, amount):
    return await client.post(
        f"/ingredients/{ing_id}/units", json={"unit": unit, "amount_in_canonical": amount})


async def _stock(client, ing_id, amount, unit):
    return await client.post(
        "/inventory", json={"ingredient_id": ing_id, "input_amount": amount, "input_unit": unit})


def _options(body) -> dict[str, dict]:
    return {o["unit"]: o for o in body["unit_options"]}


async def test_fixed_conversions_for_mass_food(api_client):
    """g 本位食材不用设置就能按 斤 / 两 / kg 记; ml 本位有 汤匙 / 茶匙。"""
    client, db, user = api_client
    rice = await _rice(db)
    for amount, unit in ((1, "斤"), (2, "两"), (Decimal("0.5"), "kg"), (1, "cup")):
        r = await client.post("/inventory", json={
            "ingredient_id": rice.id, "input_amount": str(amount), "input_unit": unit})
        assert r.status_code == 201, r.text
    assert await _stock_qty(db, rice.id) == [
        Decimal("500.00"), Decimal("100.00"), Decimal("500.00"), Decimal("185.00")]

    r = await client.post("/ingredients", json={"name": "酱油", "nutrition_basis_unit": "ml"})
    assert r.json()["allowed_units"] == ["ml", "l", "汤匙", "茶匙", "gal", "qt", "fl oz"]
    assert _options(r.json())["汤匙"]["amount_in_canonical"] == "15"
    assert _options(r.json())["汤匙"]["kind"] == "fixed"


async def test_add_custom_unit_by_amount(api_client):
    """给内置食材加私人单位「碗 = 150 g」→ 下拉里出现, 可删; 库存 2 碗 = 300 g; 菜谱也认。"""
    client, db, user = api_client
    rice = await _rice(db)
    r = await client.post(f"/ingredients/{rice.id}/units", json={
        "unit": " 碗 ", "amount_in_canonical": 150})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["allowed_units"] == ["cup", "g", "kg", "斤", "两", "lb", "oz", "碗"]
    bowl = _options(body)["碗"]
    assert bowl["kind"] == "custom" and bowl["deletable"] is True
    assert bowl["defined_by"] == "amount" and Decimal(bowl["amount_in_canonical"]) == 150

    r = await client.post("/inventory", json={
        "ingredient_id": rice.id, "input_amount": 2, "input_unit": "碗"})
    assert r.status_code == 201
    assert await _stock_qty(db, rice.id) == [Decimal("300.00")]

    r = await client.post("/recipes", json={
        "name": "米饭", "variant": {"name": "米饭", "instructions": "煮", "ingredients": [
            {"ingredient_id": rice.id, "input_amount": 1, "input_unit": "碗"}]}})
    assert r.status_code == 201, r.text
    v = r.json()["variants"][0]
    assert float(v["total_calories"]) == pytest.approx(547.5)   # 150 g × 3.65

    # 列表接口也带上自定义单位
    r = await client.get("/ingredients", params={"name": "white rice"})
    assert "碗" in r.json()[0]["allowed_units"]


async def test_custom_unit_is_private(api_client):
    """私人单位只有自己看得到 / 用得了; 别人用 → 422 unit_not_allowed。"""
    client, db, user = api_client
    rice = await _rice(db)
    await _add_unit(client, rice.id, "碗", 150)

    other = await _other_user(db)
    app.dependency_overrides[get_current_user] = lambda: other
    try:
        r = await client.get("/ingredients", params={"name": "white rice"})
        assert "碗" not in r.json()[0]["allowed_units"]
        r = await client.post("/inventory", json={
            "ingredient_id": rice.id, "input_amount": 1, "input_unit": "碗"})
        assert r.status_code == 422
        assert error_code(r) == "ingredient.unit_not_allowed"
        # 别人可以加自己同名的「碗」, 大小不同, 互不影响
        r = await client.post(f"/ingredients/{rice.id}/units", json={
            "unit": "碗", "amount_in_canonical": 200})
        assert r.status_code == 201
    finally:
        app.dependency_overrides[get_current_user] = lambda: user


async def test_duplicate_unit_rejected(api_client):
    """与已有单位同名(规范单位 / 展示单位 / 固定换算 / 自己加过的)→ 409 unit_exists。"""
    client, db, user = api_client
    rice = await _rice(db)
    await _add_unit(client, rice.id, "碗", 150)
    for unit in ("g", "cup", "斤", "碗"):
        r = await client.post(f"/ingredients/{rice.id}/units", json={
            "unit": unit, "amount_in_canonical": 1})
        assert r.status_code == 409, unit
        assert error_code(r) == "ingredient.unit_exists"
        assert r.json()["detail"]["params"]["unit"] == unit


async def test_add_unit_by_nutrition(api_client):
    """填「一碗米饭」的营养 → 按热量反推: 200 kcal / 3.65 ≈ 54.79 g 生米;
    碳水 / 蛋白对得上, 直接保存。"""
    client, db, user = api_client
    rice = await _rice(db)
    r = await client.post(f"/ingredients/{rice.id}/units", json={
        "unit": "碗", "nutrition": {"calories": 200, "protein": 4, "carbs": 44, "fat": 0.4}})
    assert r.status_code == 201, r.text
    bowl = _options(r.json())["碗"]
    assert bowl["defined_by"] == "nutrition"
    assert Decimal(bowl["amount_in_canonical"]) == Decimal("54.794521")

    row = (await db.execute(
        select(IngredientUnit).where(IngredientUnit.ingredient_id == rice.id))).scalar_one()
    assert row.entered_nutrition == {"calories": 200.0, "protein": 4.0, "carbs": 44.0, "fat": 0.4}

    r = await client.post("/inventory", json={
        "ingredient_id": rice.id, "input_amount": 2, "input_unit": "碗"})
    assert await _stock_qty(db, rice.id) == [Decimal("109.59")]


async def test_nutrition_mismatch_needs_confirmation(api_client):
    """营养比例对不上(蛋白 20 g, 按热量应 ≈ 3.9 g)→ 409 带细节;
    确认后(accept_mismatch)照热量保存。"""
    client, db, user = api_client
    rice = await _rice(db)
    payload = {"unit": "碗", "nutrition": {"calories": 200, "protein": 20, "carbs": 44}}
    r = await client.post(f"/ingredients/{rice.id}/units", json=payload)
    assert r.status_code == 409
    assert error_code(r) == "ingredient.unit_nutrition_mismatch"
    params = r.json()["detail"]["params"]
    assert params["amount"] == pytest.approx(54.79)
    assert params["unit"] == "g"
    assert params["mismatched"] == [{"field": "protein", "entered": 20.0, "expected": 3.9}]
    assert (await db.execute(select(IngredientUnit))).first() is None   # 没保存

    payload["accept_mismatch"] = True
    r = await client.post(f"/ingredients/{rice.id}/units", json=payload)
    assert r.status_code == 201
    assert "碗" in r.json()["allowed_units"]


async def test_small_macro_gap_is_not_mismatch(api_client):
    """双阈值: 脂肪 0.4 vs 1.9(差 1.5 g < 2 g)不算对不上。"""
    client, db, user = api_client
    rice = await _rice(db)
    r = await client.post(f"/ingredients/{rice.id}/units", json={
        "unit": "碗", "nutrition": {"calories": 200, "fat": 1.9}})
    assert r.status_code == 201


async def test_nutrition_needs_known_calories(api_client):
    """食材热量未知 → 没法反推, 422 unit_needs_amount; 直接填换算量可以。"""
    client, db, user = api_client
    r = await client.post("/ingredients", json={"name": "神秘酱"})
    ing_id = r.json()["id"]
    r = await client.post(f"/ingredients/{ing_id}/units", json={
        "unit": "勺", "nutrition": {"calories": 50}})
    assert r.status_code == 422
    assert error_code(r) == "ingredient.unit_needs_amount"
    r = await _add_unit(client, ing_id, "勺", 12)
    assert r.status_code == 201


async def test_unit_native_food_can_gain_grams(api_client):
    """「块」本位食材加一个「g」(1 g = 0.02 块), 就能按克记: 100 g → 2 块。营养仍按块算。"""
    client, db, user = api_client
    r = await client.post("/ingredients", json={
        "name": "自制豆腐块", "nutrition_basis_amount": 1, "nutrition_basis_unit": "块",
        "per_100g_calories": 200})
    ing_id = r.json()["id"]
    assert r.json()["allowed_units"] == ["块"]
    r = await _add_unit(client, ing_id, "g", "0.02")
    assert r.status_code == 201
    assert r.json()["allowed_units"] == ["块", "g"]
    r = await _stock(client, ing_id, 100, "g")
    assert r.status_code == 201
    assert await _stock_qty(db, ing_id) == [Decimal("2.00")]


async def test_payload_needs_exactly_one_definition(api_client):
    client, db, user = api_client
    rice = await _rice(db)
    for body in (
        {"unit": "碗"},
        {"unit": "碗", "amount_in_canonical": 150, "nutrition": {"calories": 200}},
        {"unit": "   ", "amount_in_canonical": 150},
        {"unit": "碗", "amount_in_canonical": 0},
    ):
        r = await client.post(f"/ingredients/{rice.id}/units", json=body)
        assert r.status_code == 422, body


async def test_cannot_add_unit_to_invisible_ingredient(api_client):
    client, db, user = api_client
    other = await _other_user(db)
    secret = Ingredient(name="secret", name_normalized="secret", visibility="private",
                        created_by_user_id=other.id)
    db.add(secret)
    await db.flush()
    r = await _add_unit(client, secret.id, "碗", 1)
    assert r.status_code == 404
    assert error_code(r) == "ingredient.not_found"


async def test_unit_limit(api_client, monkeypatch):
    client, db, user = api_client
    monkeypatch.setattr(ingredients_router, "MAX_CUSTOM_UNITS_PER_INGREDIENT", 1)
    rice = await _rice(db)
    assert (await client.post(f"/ingredients/{rice.id}/units", json={
        "unit": "碗", "amount_in_canonical": 150})).status_code == 201
    r = await _add_unit(client, rice.id, "勺", 10)
    assert r.status_code == 422
    assert error_code(r) == "ingredient.unit_limit"


async def test_delete_own_unit_keeps_history(api_client):
    """删自己的单位: 下拉里消失, 已入库的量不变; 再用 → 422。"""
    client, db, user = api_client
    rice = await _rice(db)
    r = await _add_unit(client, rice.id, "碗", 150)
    unit_id = _options(r.json())["碗"]["id"]
    await _stock(client, rice.id, 1, "碗")

    r = await client.delete(f"/ingredients/{rice.id}/units/{unit_id}")
    assert r.status_code == 200
    assert "碗" not in r.json()["allowed_units"]
    assert await _stock_qty(db, rice.id) == [Decimal("150.00")]
    r = await _stock(client, rice.id, 1, "碗")
    assert r.status_code == 422


async def test_builtin_units_visible_to_all_but_not_deletable(api_client):
    """created_by 为空的行 = 跟着食材走的内置单位: 所有人可用、排在私人单位前、接口删不掉(404);
    别人的私人单位也删不掉(404, 不泄漏存在性)。"""
    client, db, user = api_client
    rice = await _rice(db)
    builtin = IngredientUnit(ingredient_id=rice.id, unit="碗", amount_in_canonical=Decimal("55"))
    db.add(builtin)
    await db.flush()
    r = await _add_unit(client, rice.id, "勺", 15)
    opts = _options(r.json())
    assert opts["碗"]["kind"] == "builtin" and opts["碗"]["deletable"] is False
    assert r.json()["allowed_units"][-2:] == ["碗", "勺"]

    assert (await client.delete(f"/ingredients/{rice.id}/units/{builtin.id}")).status_code == 404

    other = await _other_user(db, "other_unit_user2")
    app.dependency_overrides[get_current_user] = lambda: other
    try:
        r = await client.get("/ingredients", params={"name": "white rice"})
        assert "碗" in r.json()[0]["allowed_units"] and "勺" not in r.json()[0]["allowed_units"]
        mine_id = opts["勺"]["id"]
        r = await client.delete(f"/ingredients/{rice.id}/units/{mine_id}")
        assert r.status_code == 404
        assert error_code(r) == "ingredient.unit_not_found"
    finally:
        app.dependency_overrides[get_current_user] = lambda: user


# ── E4: 改自己加的单位的大小 ──

async def test_update_own_unit_size_keeps_history(api_client):
    """PATCH 改大小: 之后按新大小换算, 已入库的量和输入原文不变(D5 快照)。"""
    client, db, user = api_client
    rice = await _rice(db)
    r = await _add_unit(client, rice.id, "碗", 150)
    unit_id = _options(r.json())["碗"]["id"]
    await _stock(client, rice.id, 1, "碗")

    r = await client.patch(
        f"/ingredients/{rice.id}/units/{unit_id}", json={"amount_in_canonical": 200})
    assert r.status_code == 200, r.text
    bowl = _options(r.json())["碗"]
    assert Decimal(bowl["amount_in_canonical"]) == 200
    assert bowl["id"] == unit_id and bowl["kind"] == "custom"

    await _stock(client, rice.id, 1, "碗")
    assert await _stock_qty(db, rice.id) == [Decimal("150.00"), Decimal("200.00")]
    inputs = (await db.execute(
        select(InventoryItem.input_amount, InventoryItem.input_unit)
        .where(InventoryItem.ingredient_id == rice.id).order_by(InventoryItem.id)
    )).all()
    assert [(Decimal(a), u) for a, u in inputs] == [(1, "碗"), (1, "碗")]


async def test_update_unit_switches_definition(api_client):
    """填量 → 填营养: 按热量重新反推, 留存营养供下次预填; 再改回填量时清掉。"""
    client, db, user = api_client
    rice = await _rice(db)
    r = await _add_unit(client, rice.id, "碗", 150)
    unit_id = _options(r.json())["碗"]["id"]
    url = f"/ingredients/{rice.id}/units/{unit_id}"

    r = await client.patch(url, json={"nutrition": {"calories": 200, "carbs": 44}})
    bowl = _options(r.json())["碗"]
    assert bowl["defined_by"] == "nutrition"
    assert round(Decimal(bowl["amount_in_canonical"]), 1) == Decimal("54.8")
    assert bowl["entered_nutrition"] == {
        "calories": 200.0, "protein": None, "carbs": 44.0, "fat": None}

    r = await client.patch(url, json={"amount_in_canonical": 60})
    bowl = _options(r.json())["碗"]
    assert bowl["defined_by"] == "amount" and bowl["entered_nutrition"] is None


async def test_update_unit_nutrition_mismatch_needs_confirmation(api_client):
    """改大小也走同一套营养校验: 对不上 409, 带 accept_mismatch 才改; 409 时原值不动。"""
    client, db, user = api_client
    rice = await _rice(db)
    r = await _add_unit(client, rice.id, "碗", 150)
    unit_id = _options(r.json())["碗"]["id"]
    url = f"/ingredients/{rice.id}/units/{unit_id}"
    body = {"nutrition": {"calories": 200, "protein": 20}}

    r = await client.patch(url, json=body)
    assert r.status_code == 409
    assert error_code(r) == "ingredient.unit_nutrition_mismatch"
    r = await client.get("/ingredients", params={"name": "white rice"})
    assert Decimal(_options(r.json()[0])["碗"]["amount_in_canonical"]) == 150

    r = await client.patch(url, json={**body, "accept_mismatch": True})
    assert r.status_code == 200
    assert round(Decimal(_options(r.json())["碗"]["amount_in_canonical"]), 1) == Decimal("54.8")


async def test_cannot_update_builtin_or_others_unit(api_client):
    """内置单位、别人的单位、不存在的单位: 一律 404; 请求体也要二选一(422)。"""
    client, db, user = api_client
    rice = await _rice(db)
    builtin = IngredientUnit(ingredient_id=rice.id, unit="碗", amount_in_canonical=Decimal("55"))
    db.add(builtin)
    await db.flush()
    r = await client.patch(
        f"/ingredients/{rice.id}/units/{builtin.id}", json={"amount_in_canonical": 60})
    assert r.status_code == 404 and error_code(r) == "ingredient.unit_not_found"

    r = await _add_unit(client, rice.id, "勺", 15)
    mine_id = _options(r.json())["勺"]["id"]
    r = await client.patch(f"/ingredients/{rice.id}/units/{mine_id}", json={})
    assert r.status_code == 422
    r = await client.patch(
        f"/ingredients/{rice.id}/units/{mine_id}",
        json={"amount_in_canonical": 1, "nutrition": {"calories": 10}})
    assert r.status_code == 422

    other = await _other_user(db, "other_unit_user3")
    app.dependency_overrides[get_current_user] = lambda: other
    try:
        r = await client.patch(
            f"/ingredients/{rice.id}/units/{mine_id}", json={"amount_in_canonical": 99})
        assert r.status_code == 404
    finally:
        app.dependency_overrides[get_current_user] = lambda: user
    r = await client.patch(
        f"/ingredients/{rice.id}/units/999999", json={"amount_in_canonical": 99})
    assert r.status_code == 404


async def test_entered_nutrition_only_shown_to_owner(api_client):
    """别人看内置单位时不带 entered_nutrition(只有本人的单位才带, 用于编辑预填)。"""
    client, db, user = api_client
    rice = await _rice(db)
    db.add(IngredientUnit(
        ingredient_id=rice.id, unit="碗", amount_in_canonical=Decimal("55"),
        defined_by="nutrition", entered_nutrition={"calories": 200}))
    await db.flush()
    r = await client.get("/ingredients", params={"name": "white rice"})
    assert _options(r.json()[0])["碗"]["entered_nutrition"] is None
