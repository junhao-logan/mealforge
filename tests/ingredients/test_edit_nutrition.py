# tests/ingredients/test_edit_nutrition.py
"""I30: 库存页显示食材营养; 自己建的食材可以照包装改, 用到它的菜谱跟着重算。"""
from decimal import Decimal

import pytest

from tests.factories import (
    TODAY,
    error_code,
    make_entry,
    make_ingredient,
    make_plan,
    make_stock,
    make_variant,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _noodles(db, user):
    ing = await make_ingredient(db, "toomba", visibility="private", created_by=user.id)
    ing.per_100g_calories, ing.per_100g_protein = Decimal("430"), Decimal("9")
    ing.per_100g_carbs, ing.per_100g_fat = Decimal("60"), Decimal("15")
    ing.nutrition_source = "ai_estimate"
    await db.flush()
    return ing


async def test_inventory_shows_nutrition(api_client):
    client, db, user = api_client
    mine = await _noodles(db, user)
    builtin = await make_ingredient(db, "builtin i30")
    for ing in (mine, builtin):
        await make_stock(db, user, ing, 137)
    await db.commit()

    briefs = (await client.get("/inventory/reservations")).json()["ingredients"]
    n = briefs[str(mine.id)]["nutrition"]
    assert (Decimal(n["calories"]), Decimal(n["basis_amount"])) == (430, 100)
    assert n["source"] == "ai_estimate" and n["editable"] is True
    n = briefs[str(builtin.id)]["nutrition"]
    assert n["calories"] is None and n["editable"] is False


async def test_edit_nutrition_updates_recipes_and_summary(api_client):
    client, db, user = api_client
    ing = await _noodles(db, user)
    variant = await make_variant(db, (ing, 137), visibility="private")
    plan = await make_plan(db, user)
    await make_entry(db, plan, variant, 1)
    await db.commit()
    url = f"/meal-plans/daily-summary?date={TODAY}"
    await client.get(url)                       # 先写进缓存

    r = await client.put(f"/ingredients/{ing.id}/nutrition", json={
        "amount": 137, "calories": 600, "protein": 11, "fat": 24})
    assert r.status_code == 200, r.text
    body = r.json()
    assert Decimal(body["per_100g_calories"]) == Decimal("438.0")
    assert Decimal(body["per_100g_protein"]) == Decimal("8.03")
    assert body["per_100g_carbs"] is None and body["nutrition_source"] is None

    await db.refresh(variant)
    assert round(variant.total_calories) == 600 and variant.total_carbs_g is None
    summary = (await client.get(url)).json()
    assert round(Decimal(summary["calories"]["consumed"])) == 600


async def test_edit_nutrition_rejects_builtin_and_impossible(api_client):
    client, db, user = api_client
    builtin = await make_ingredient(db, "builtin i30 b")
    mine = await _noodles(db, user)
    await db.commit()
    r = await client.put(f"/ingredients/{builtin.id}/nutrition", json={
        "amount": 100, "calories": 50})
    assert r.status_code == 403 and error_code(r) == "ingredient.not_editable"
    for bad in ({"amount": 10, "calories": 600}, {"amount": 50, "calories": 100, "carbs": 60},
                {"amount": 100, "calories": 100, "carbs": 80, "protein": 40}):
        r = await client.put(f"/ingredients/{mine.id}/nutrition", json=bad)
        assert r.status_code == 422 and error_code(r) == "ingredient.nutrition_too_high", bad
    r = await client.put(f"/ingredients/{mine.id}/nutrition", json={"amount": 100})
    assert r.status_code == 422
