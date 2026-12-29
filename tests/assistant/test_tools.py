"""AI 只读工具(D-AI13): 直接测查询函数, 不经过 MCP。"""
from datetime import timedelta
from decimal import Decimal

import pytest

from app.assistant import tools
from app.nutrition.models import UserNutritionGoal
from tests.factories import (
    TODAY,
    make_entry,
    make_ingredient,
    make_plan,
    make_recipe,
    make_stock,
    make_user,
    make_variant,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _inventory(db, user, **kw):
    return await tools.get_inventory(db, user, today=TODAY, expiry_warning_days=3, **kw)


async def test_inventory_status_and_order(db):
    user = await make_user(db)
    egg = await make_ingredient(db, "egg", name_i18n={"zh": "鸡蛋"})
    for days in (10, -1, 2):
        await make_stock(db, user, egg, 100, expires_at=TODAY + timedelta(days=days))
    await make_stock(db, user, egg, 50)
    r = await _inventory(db, user)
    assert [i.get("status") for i in r["items"]] == ["expired", "expiring", "ok", None]
    assert [i.get("days_until_expiry") for i in r["items"]] == [-1, 2, 10, None]
    assert r["items"][0]["names"] == {"zh": "鸡蛋"}


async def test_inventory_filters(db):
    user = await make_user(db)
    egg = await make_ingredient(db, "egg", name_i18n={"zh": "鸡蛋"})
    rice = await make_ingredient(db, "rice")
    await make_stock(db, user, egg, 100, expires_at=TODAY + timedelta(days=5))
    await make_stock(db, user, rice, 100)
    assert [i["name"] for i in (await _inventory(db, user, search="鸡"))["items"]] == ["egg"]
    assert [i["name"] for i in (await _inventory(db, user, search="RICE"))["items"]] == ["rice"]
    assert (await _inventory(db, user, expiring_within_days=4))["count"] == 0
    assert (await _inventory(db, user, expiring_within_days=5))["count"] == 1


async def test_inventory_amount_also_in_the_unit_shown_in_app(db):
    user = await make_user(db)
    milk = await make_ingredient(db, "milk")
    milk.default_unit, milk.grams_per_unit = "盒", Decimal("450")
    item = await make_stock(db, user, milk, 900)
    item.input_unit, item.input_amount = "盒", Decimal("2")
    await db.flush()
    row = (await _inventory(db, user))["items"][0]
    assert (row["amount"], row["unit"], row["shown_in_app_as"]) == (900, "g", "2 盒")


async def _variant(db, *, kcal, name="soup"):
    ing = await make_ingredient(db, f"ing-{name}")
    v = await make_variant(db, (ing, 100))
    v.total_calories = None if kcal is None else Decimal(kcal)
    v.total_protein_g = v.total_carbs_g = v.total_fat_g = Decimal(10)
    await db.flush()
    await db.refresh(v, ["recipe"])
    v.recipe.name = name
    return v


async def test_nutrition_day_separates_eaten_from_planned(db):
    user = await make_user(db)
    plan = await make_plan(db, user)
    v = await _variant(db, kcal=400)
    await make_entry(db, plan, v, 1.5, completed=True)
    await make_entry(db, plan, v, 1)
    db.add(UserNutritionGoal(
        user_id=user.id, goal_type="fat_loss", daily_calories=Decimal(1800),
        daily_protein_g=Decimal(120), daily_carbs_g=Decimal(180), daily_fat_g=Decimal(50),
    ))
    await db.flush()
    r = await tools.get_nutrition_day(db, user, day=TODAY)
    assert r["goal_type"] == "fat_loss"
    assert r["nutrition"]["calories_kcal"] == {
        "eaten": 600, "planned_not_eaten": 400, "target": 1800,
        "left_after_eaten": 1200, "left_after_plan": 800,
    }
    assert [m["eaten"] for m in r["meals"]] == [True, False]


async def test_nutrition_day_without_goal_and_with_unknown_nutrition(db):
    user = await make_user(db)
    plan = await make_plan(db, user)
    await make_entry(db, plan, await _variant(db, kcal=None, name="mystery"), 1, completed=True)
    r = await tools.get_nutrition_day(db, user, day=TODAY)
    assert r["goal_type"] is None
    assert r["nutrition"]["calories_kcal"] == {"eaten": 0, "planned_not_eaten": 0}
    assert r["recipes_with_unknown_nutrition"] == ["mystery"]


async def test_meal_plan_lists_empty_days_and_limits_range(db):
    user = await make_user(db)
    plan = await make_plan(db, user)
    await make_entry(db, plan, await _variant(db, kcal=400), 1, day=TODAY + timedelta(days=1))
    r = await tools.get_meal_plan(db, user, start=TODAY, end=TODAY + timedelta(days=2))
    assert [len(d["meals"]) for d in r["days"]] == [0, 1, 0]
    await tools.get_meal_plan(db, user, start=TODAY, end=TODAY + timedelta(days=30))
    with pytest.raises(tools.ToolInputError):
        await tools.get_meal_plan(db, user, start=TODAY, end=TODAY + timedelta(days=31))
    with pytest.raises(tools.ToolInputError):
        await tools.get_meal_plan(db, user, start=TODAY, end=TODAY - timedelta(days=1))


async def test_cookable_ignores_expired_stock(db):
    user = await make_user(db)
    tofu = await make_ingredient(db, "tofu")
    await make_variant(db, (tofu, 100))
    item = await make_stock(db, user, tofu, 200, expires_at=TODAY - timedelta(days=1))
    r = await tools.find_cookable_recipes(db, user, today=TODAY, max_missing=0)
    assert r["count"] == 0
    item.expires_at = TODAY            # 当天到期还能用
    await db.flush()
    r = await tools.find_cookable_recipes(db, user, today=TODAY, max_missing=0)
    assert r["count"] == 1


async def test_search_recipes_by_name_or_ingredient(db):
    user = await make_user(db)
    v = await _variant(db, kcal=400, name="100% soup")
    ing = await make_ingredient(db, "leek", name_i18n={"zh": "韭菜"})
    other = await make_variant(db, (ing, 10))
    async def ids(q):
        return [x["recipe_id"] for x in (await tools.search_recipes(db, user, query=q))["recipes"]]
    assert await ids("SOUP") == [v.recipe_id]
    assert await ids("0%") == [v.recipe_id]       # % 是普通字符, 不是通配符
    assert await ids("韭菜") == [other.recipe_id]
    assert await ids(None) == [other.recipe_id, v.recipe_id]


async def test_other_users_data_is_invisible(db):
    me, other = await make_user(db, "me"), await make_user(db, "other")
    ing = await make_ingredient(db, "secret")
    await make_stock(db, other, ing, 100)
    plan = await make_plan(db, other)
    await make_entry(db, plan, await _variant(db, kcal=400), 1, completed=True)
    private = await make_recipe(db, "private dish", visibility="private", created_by=other.id)

    assert (await _inventory(db, me))["count"] == 0
    day = await tools.get_nutrition_day(db, me, day=TODAY)
    assert day["meals"] == [] and day["nutrition"]["calories_kcal"]["eaten"] == 0
    assert (await tools.search_recipes(db, me, query="private"))["count"] == 0
    with pytest.raises(tools.ToolInputError):
        await tools.get_recipe(db, me, recipe_id=private.id)
    assert (await tools.get_recipe(db, other, recipe_id=private.id))["recipe"] == "private dish"
