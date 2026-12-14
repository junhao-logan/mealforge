# tests/ai/test_ai_units.py
"""E1 第 3 步: AI 也认食材的其他单位(palette 列出「也可用」, 配料行可带 unit),
以及修订 D-AI10 ——「块」本位食材有 g 换算时, AI 新食材查重也能复用它。"""
from decimal import Decimal

import pytest

import app.ai.services as svc
from app.ai.client import AiResult
from app.ai.prompts import build_ingredient_palette
from app.ai.services import (
    RecipeValidationError,
    _dedupe_or_create_ingredient,
    _kcal_per_100g,
    build_ai_recipe,
    generate_recipe,
)
from app.ingredients.models import IngredientUnit
from app.meal_plans.schemas import NewRecipeIngredient
from tests.factories import make_ingredient, make_stock, make_user

ASYNC = pytest.mark.asyncio(loop_scope="session")


def _ai(lines):
    seen = {}

    async def fake_raw(prompt):
        seen["prompt"] = prompt
        return AiResult(tool_input={
            "name": "AI rice", "servings": 1, "instructions": "cook", "ingredients": lines,
        }, input_tokens=1, output_tokens=1)
    return fake_raw, seen


async def _rice(db, user, clerk_suffix):
    rice = await make_ingredient(db, f"rice {clerk_suffix}")
    rice.default_unit, rice.grams_per_unit = "cup", Decimal("185")
    rice.per_100g_calories = Decimal("365")
    db.add(IngredientUnit(ingredient_id=rice.id, unit="碗", amount_in_canonical=Decimal("150"),
                          created_by_user_id=user.id))
    await db.flush()
    return rice


async def _block(db, user, name):
    """「块」本位食材: 每 1 块 200 kcal。"""
    ing = await make_ingredient(db, name, visibility="private", created_by=user.id)
    ing.nutrition_basis_unit, ing.nutrition_basis_amount, ing.default_unit = "块", 1, "块"
    ing.per_100g_calories = Decimal("200")
    await db.flush()
    return ing


def test_palette_lists_other_units_with_sizes():
    text = build_ingredient_palette([
        {"id": 7, "name": "白米", "unit": "g",
         "other_units": [{"unit": "cup", "amount": Decimal("185.00")},
                         {"unit": "碗", "amount": Decimal("54.794521")}]},
        {"id": 8, "name": "豆腐", "unit": "块"},
    ])
    assert "ingredient_id=7: 白米（单位: g；也可用: cup=185g, 碗=54.79g）" in text
    assert "ingredient_id=8: 豆腐（单位: 块）" in text


def test_draft_line_keeps_unit():
    """草稿经 NewRecipeIngredient 往返, unit 不能丢(确认时要按它换算)。"""
    ln = NewRecipeIngredient(ingredient_id=7, amount=Decimal("1.5"), unit="碗")
    assert ln.model_dump()["unit"] == "碗"


@ASYNC
async def test_ai_can_use_custom_unit(db, monkeypatch):
    """palette 带上「碗=150g」(本人加的); AI 写 1.5 碗 → 存 225 g, 配料显示 1.5 碗。"""
    user = await make_user(db, clerk="u_ai_unit_bowl")
    rice = await _rice(db, user, "b1")
    await make_stock(db, user, rice, 500)
    fake, seen = _ai([{"ingredient_id": rice.id, "amount": 1.5, "unit": "碗"}])
    monkeypatch.setattr(svc, "generate_recipe_raw", fake)

    recipe = await generate_recipe(db, user)

    assert "也可用: cup=185g, 碗=150g" in seen["prompt"]
    ri = recipe.variants[0].ingredients[0]
    assert (ri.input_amount, ri.input_unit, ri.quantity_grams) == (
        Decimal("1.5"), "碗", Decimal("225.00"))


@ASYNC
async def test_ai_fixed_conversion_unit_is_accepted(db, monkeypatch):
    """斤 / 两不列进 prompt(省 token), 但 AI 用了也认。"""
    user = await make_user(db, clerk="u_ai_unit_jin")
    rice = await _rice(db, user, "b2")
    await make_stock(db, user, rice, 500)
    fake, seen = _ai([{"ingredient_id": rice.id, "amount": 1, "unit": "斤"}])
    monkeypatch.setattr(svc, "generate_recipe_raw", fake)

    recipe = await generate_recipe(db, user)
    assert "斤" not in seen["prompt"]
    assert recipe.variants[0].ingredients[0].quantity_grams == Decimal("500.00")


@ASYNC
async def test_ai_unknown_unit_is_rejected(db, monkeypatch):
    """单位编错 = 用量全错, 当幻觉拒绝(和引用清单外 id 一样)。别人的私人单位也不算。"""
    user = await make_user(db, clerk="u_ai_unit_bad")
    other = await make_user(db, clerk="u_ai_unit_other")
    rice = await _rice(db, other, "b3")          # 「碗」是别人的
    await make_stock(db, user, rice, 500)
    fake, _ = _ai([{"ingredient_id": rice.id, "amount": 1, "unit": "碗"}])
    monkeypatch.setattr(svc, "generate_recipe_raw", fake)

    with pytest.raises(RecipeValidationError):
        await generate_recipe(db, user)


@ASYNC
async def test_dedupe_reuses_unit_native_food_with_gram_unit(db):
    """修订 D-AI10: 「块」食材有 g 换算(1 g = 0.02 块)→ 查重复用它, 不再另建同名按克食材。"""
    user = await make_user(db, clerk="u_ai_unit_block_g")
    block = await _block(db, user, "豆腐u1")
    db.add(IngredientUnit(ingredient_id=block.id, unit="g", amount_in_canonical=Decimal("0.02"),
                          created_by_user_id=user.id))
    await db.flush()

    got = await _dedupe_or_create_ingredient(db, user, "豆腐u1", {"calories": 400}, language="zh")
    assert got.id == block.id
    # 每块 200 kcal、1 g = 0.02 块 → 每 100 g = 400 kcal, 与 AI 估算一致, 不触发 USDA 仲裁
    assert _kcal_per_100g(got) == pytest.approx(400)


@ASYNC
async def test_dedupe_ignores_other_users_gram_unit(db):
    """g 换算是别人的私人单位 → 对我不算, 照旧不复用(D-AI10 原行为)。"""
    user = await make_user(db, clerk="u_ai_unit_block_me")
    other = await make_user(db, clerk="u_ai_unit_block_other")
    block = await make_ingredient(db, "豆腐u2")                    # 全局「块」食材
    block.nutrition_basis_unit, block.nutrition_basis_amount, block.default_unit = "块", 1, "块"
    db.add(IngredientUnit(ingredient_id=block.id, unit="g", amount_in_canonical=Decimal("0.02"),
                          created_by_user_id=other.id))
    await db.flush()

    got = await _dedupe_or_create_ingredient(db, user, "豆腐u2", None, language="zh")
    assert got.id != block.id and got.nutrition_basis_unit == "g"


@ASYNC
async def test_build_recipe_new_name_converts_through_gram_unit(db):
    """端到端: AI 新食材 200 克, 查重命中有 g 换算的「块」食材 → 存 4 块, 配料显示 200 g。"""
    user = await make_user(db, clerk="u_ai_unit_block_e2e")
    block = await _block(db, user, "豆腐u3")
    db.add(IngredientUnit(ingredient_id=block.id, unit="g", amount_in_canonical=Decimal("0.02"),
                          created_by_user_id=user.id))
    await db.flush()

    recipe = await build_ai_recipe(db, user, {
        "name": "麻婆豆腐", "instructions": "炒",
        "ingredients": [{"new_name": "豆腐u3", "amount": 200, "per100g": {"calories": 400}}],
    }, language="zh")
    ri = recipe.variants[0].ingredients[0]
    assert ri.ingredient_id == block.id
    assert (ri.input_amount, ri.input_unit, ri.quantity_grams) == (
        Decimal("200"), "g", Decimal("4.00"))
    assert recipe.variants[0].total_calories == Decimal("800.0")    # 4 块 × 200
