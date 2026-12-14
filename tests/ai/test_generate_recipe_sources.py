# tests/ai/test_generate_recipe_sources.py
"""单菜谱「食材来源」: 不限(空库存也能生成, 可新建食材) / 只用库存(旧语义);
与周计划现编共用 palette + 配料行格式 + 落库; 用量按食材单位(F1 单菜谱部分)。"""
from decimal import Decimal

import pytest
from sqlalchemy import select

import app.ai.services as svc
from app.ai.client import AiResult
from app.ai.meal_plan_tool import SAVE_MEAL_PLAN_TOOL
from app.ai.models import AiGenerationLog
from app.ai.prompts import build_user_message
from app.ai.recipe_tool import INGREDIENT_LINE_SCHEMA, SAVE_RECIPE_TOOL
from app.ai.services import EmptyInventoryError, RecipeValidationError, generate_recipe
from app.ingredients.models import Ingredient
from tests.factories import error_code, make_ingredient, make_stock, make_user

ASYNC = pytest.mark.asyncio(loop_scope="session")


def _ai(lines, name="AI dish"):
    """假 AI: 返回一份菜谱, 记下 prompt 供断言。"""
    seen = {}

    async def fake_raw(prompt):
        seen["prompt"] = prompt
        return AiResult(tool_input={
            "name": name, "servings": 2, "instructions": "cook",
            "description": "desc", "difficulty": "easy", "cooking_time_minutes": 15,
            "ingredients": lines,
        }, input_tokens=5, output_tokens=5)
    return fake_raw, seen


# ---------- schema / prompt ----------

def test_recipe_and_meal_plan_share_ingredient_line():
    items = SAVE_RECIPE_TOOL["input_schema"]["properties"]["ingredients"]["items"]
    entry = SAVE_MEAL_PLAN_TOOL["input_schema"]["properties"]["entries"]["items"]
    mp = entry["properties"]["new_recipe"]["properties"]["ingredients"]["items"]
    assert items is INGREDIENT_LINE_SCHEMA and mp is INGREDIENT_LINE_SCHEMA


def test_prompt_states_ingredient_source_and_units():
    palette = [{"id": 7, "name": "豆腐", "unit": "块"}]
    any_msg = build_user_message(palette, allow_new=True)
    inv_msg = build_user_message(palette)
    assert "ingredient_id=7: 豆腐（单位: 块）" in inv_msg
    assert "不限" in any_msg and "names" in any_msg
    assert "只用库存" in inv_msg and "不得新建" in inv_msg


# ---------- 不限 ----------

@ASYNC
async def test_any_source_works_with_empty_stock(db, monkeypatch):
    """库存为空 + 不限: 复用库里食材(id) + 新建清单外食材(带中英名、AI 估营养)。"""
    user = await make_user(db, clerk="u_src_any")
    rice = await make_ingredient(db, "rice s", visibility="global")   # 不在库存里
    fake, seen = _ai([
        {"ingredient_id": rice.id, "amount": 150},
        {"new_name": "Bok choy s", "names": {"en": "Bok choy s", "zh": "小白菜s"},
         "amount": 100, "per100g": {"calories": 13, "protein": 1.5}},
    ])
    monkeypatch.setattr(svc, "generate_recipe_raw", fake)

    recipe = await generate_recipe(db, user, ingredient_source="any", language="en")

    assert f"ingredient_id={rice.id}: rice s" in seen["prompt"]
    v = recipe.variants[0]
    assert (v.name, v.difficulty, v.cooking_time_minutes) == ("AI", "easy", 15)
    assert recipe.description == "desc"
    new = (await db.execute(
        select(Ingredient).where(Ingredient.name_normalized == "bok choy s"))).scalar_one()
    assert new.name_i18n == {"en": "Bok choy s", "zh": "小白菜s"}
    assert (new.source, new.visibility, new.created_by_user_id) == (
        "ai_generated", "private", user.id)
    assert new.per_100g_calories == Decimal("13")
    log = (await db.execute(select(AiGenerationLog).where(
        AiGenerationLog.user_id == user.id))).scalar_one()
    assert (log.created_recipe_id, recipe.ai_generation_log_id) == (recipe.id, log.id)


@ASYNC
async def test_any_source_dedupes_new_name(db, monkeypatch):
    """AI 说要新建, 但库里已有同名(或译名) → 复用, 不重复建。"""
    user = await make_user(db, clerk="u_src_dedupe")
    egg = await make_ingredient(db, "egg s", visibility="global", name_i18n={"zh": "鸡蛋s"})
    fake, _ = _ai([{"new_name": "鸡蛋s", "amount": 100, "per100g": {"calories": 999}}])
    monkeypatch.setattr(svc, "generate_recipe_raw", fake)

    recipe = await generate_recipe(db, user, ingredient_source="any", language="zh")
    assert recipe.variants[0].ingredients[0].ingredient_id == egg.id


# ---------- 只用库存 ----------

@ASYNC
async def test_inventory_source_rejects_new_ingredient(db, monkeypatch):
    user = await make_user(db, clerk="u_src_inv_new")
    tomato = await make_ingredient(db, "tomato s")
    await make_stock(db, user, tomato, 500)
    fake, _ = _ai([{"ingredient_id": tomato.id, "amount": 100},
                   {"new_name": "basil", "amount": 5}])
    monkeypatch.setattr(svc, "generate_recipe_raw", fake)

    with pytest.raises(RecipeValidationError):
        await generate_recipe(db, user)            # 默认 = 只用库存(旧客户端)
    log = (await db.execute(select(AiGenerationLog).where(
        AiGenerationLog.user_id == user.id))).scalar_one()
    assert log.status == "failed"


@ASYNC
async def test_inventory_source_rejects_visible_but_unstocked(db, monkeypatch):
    """看得见但不在库存里的食材, 只用库存模式下也算清单外。"""
    user = await make_user(db, clerk="u_src_inv_out")
    tomato = await make_ingredient(db, "tomato s2")
    other = await make_ingredient(db, "garlic s2")
    await make_stock(db, user, tomato, 500)
    fake, seen = _ai([{"ingredient_id": other.id, "amount": 10}])
    monkeypatch.setattr(svc, "generate_recipe_raw", fake)

    with pytest.raises(RecipeValidationError):
        await generate_recipe(db, user, ingredient_source="inventory")
    assert "garlic s2" not in seen["prompt"]


@ASYNC
async def test_inventory_source_empty_stock_raises(db):
    user = await make_user(db, clerk="u_src_inv_empty")
    with pytest.raises(EmptyInventoryError):
        await generate_recipe(db, user, ingredient_source="inventory")


# ---------- F1: 用量按食材单位 ----------

@ASYNC
async def test_unit_native_amount_uses_ingredient_unit(db, monkeypatch):
    """「块」本位食材: AI 给 2 → 2 块(以前按克给, 200 会被当成 200 块)。"""
    user = await make_user(db, clerk="u_src_unit")
    tofu = await make_ingredient(db, "tofu block s", visibility="private", created_by=user.id)
    tofu.nutrition_basis_unit, tofu.nutrition_basis_amount = "块", Decimal("1")
    tofu.default_unit, tofu.per_100g_calories = "块", Decimal("200")
    await db.flush()
    await make_stock(db, user, tofu, 3)
    fake, seen = _ai([{"ingredient_id": tofu.id, "amount": 2}])
    monkeypatch.setattr(svc, "generate_recipe_raw", fake)

    recipe = await generate_recipe(db, user)

    assert "tofu block s（单位: 块）" in seen["prompt"]
    ri = recipe.variants[0].ingredients[0]
    assert (ri.input_amount, ri.input_unit, ri.quantity_grams) == (
        Decimal("2"), "块", Decimal("2"))


# ---------- 接口 ----------

@ASYNC
async def test_endpoint_ingredient_source(api_client, monkeypatch):
    client, db, user = api_client
    fake, _ = _ai([{"new_name": "quinoa s", "amount": 80, "per100g": {"calories": 368}}])
    monkeypatch.setattr(svc, "generate_recipe_raw", fake)

    ok = await client.post("/recipes/generate", json={"ingredient_source": "any"})
    assert ok.status_code == 201, ok.text
    assert ok.json()["variants"][0]["name"] == "AI"

    empty = await client.post("/recipes/generate", json={})        # 默认只用库存, 库存空
    assert empty.status_code == 400 and error_code(empty) == "ai.empty_inventory"

    bad = await client.post("/recipes/generate", json={"ingredient_source": "web"})
    assert bad.status_code == 422
