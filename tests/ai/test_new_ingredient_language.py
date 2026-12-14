# tests/ai/test_new_ingredient_language.py
"""AI 新建食材记录语言(F10): AI 同时给中英名 → name_i18n; 缺译名时退回 {生成语言: 名字};
去重认所有名字; 草稿带回生成语言, 确认时用它。"""
import pytest
from sqlalchemy import select

import app.ai.services as svc
from app.ai.client import AiResult
from app.ai.meal_plan_tool import SAVE_MEAL_PLAN_TOOL
from app.ai.prompts import build_meal_plan_message
from app.ai.services import _dedupe_or_create_ingredient, new_ingredient_names
from app.ingredients.models import Ingredient
from app.meal_plans.schemas import NewRecipeIngredient
from tests.factories import make_ingredient, make_user

ASYNC = pytest.mark.asyncio(loop_scope="session")


# ---------- 纯函数 / schema ----------

def test_names_merge_generation_language_wins():
    assert new_ingredient_names("小白菜", {"en": "Bok choy", "zh": "白菜"}, "zh") == {
        "en": "Bok choy", "zh": "小白菜"}                     # 生成语言那项与规范名一致
    assert new_ingredient_names(" 小白菜 ", None, "zh") == {"zh": "小白菜"}   # 缺译名 → 退回 A
    assert new_ingredient_names("bok choy", None, None) == {}                # 旧客户端: 同旧行为


def test_names_cleaned_not_rejected():
    """AI 输出不合规的译名被丢掉, 不报错(草稿响应也走这个模型)。"""
    ln = NewRecipeIngredient(new_name="x", amount=1, names={
        "en": " Bok choy ", "zh": "", "fr": "a" * 101, "x" * 11: "y", "de": 3})
    assert ln.names == {"en": "Bok choy"}
    assert NewRecipeIngredient(new_name="x", amount=1, names="oops").names is None
    assert NewRecipeIngredient(new_name="x", amount=1, names={"zh": " "}).names is None


def test_tool_and_prompt_ask_for_both_names():
    item = SAVE_MEAL_PLAN_TOOL["input_schema"]["properties"]["entries"]["items"]
    line = item["properties"]["new_recipe"]["properties"]["ingredients"]["items"]
    assert set(line["properties"]["names"]["properties"]) == {"en", "zh"}
    msg = build_meal_plan_message([], days=1, meals=["lunch"], allow_new=True, ingredients=[])
    assert "names" in msg


# ---------- 建食材 / 去重 ----------

@ASYNC
async def test_new_ingredient_gets_both_names(db):
    user = await make_user(db, clerk="u_f10_new")
    ing = await _dedupe_or_create_ingredient(
        db, user, "小白菜f", {"calories": 13},
        language="zh", names={"en": "Bok choy f", "zh": "小白菜f"},
    )
    assert ing.name == "小白菜f"                                  # 规范名不变: 生成语言的名字
    assert ing.name_i18n == {"en": "Bok choy f", "zh": "小白菜f"}
    assert ing.source == "ai_generated"


@ASYNC
async def test_old_client_keeps_empty_name_i18n(db):
    user = await make_user(db, clerk="u_f10_old")
    ing = await _dedupe_or_create_ingredient(db, user, "kale f", None)
    assert ing.name_i18n == {}


@ASYNC
async def test_dedupe_matches_via_translation(db):
    """中文建过「小白菜」(没有译名的旧数据);
    英文生成的 Bok choy 带着 zh=小白菜 → 命中, 不重复建。"""
    user = await make_user(db, clerk="u_f10_dedupe")
    old = await make_ingredient(db, "小白菜g", visibility="private", created_by=user.id)
    got = await _dedupe_or_create_ingredient(
        db, user, "Bok choy g", None, language="en", names={"en": "Bok choy g", "zh": "小白菜g"})
    assert got.id == old.id


@ASYNC
async def test_dedupe_translation_hits_other_translation(db):
    """译名对译名: 种子 zh=菠菜h, AI 英文生成别的叫法但 zh 也是菠菜h → 命中种子。"""
    user = await make_user(db, clerk="u_f10_dedupe2")
    seed = await make_ingredient(db, "spinach (raw) h", name_i18n={"zh": "菠菜h"})
    got = await _dedupe_or_create_ingredient(
        db, user, "baby spinach h", None, language="en", names={"zh": "菠菜h"})
    assert got.id == seed.id


@ASYNC
async def test_dedupe_ignores_other_users_private(db):
    other = await make_user(db, clerk="u_f10_other")
    user = await make_user(db, clerk="u_f10_me")
    await make_ingredient(db, "芥兰i", visibility="private", created_by=other.id)
    got = await _dedupe_or_create_ingredient(
        db, user, "Chinese broccoli i", None, language="en", names={"zh": "芥兰i"})
    assert got.created_by_user_id == user.id and got.name == "Chinese broccoli i"


# ---------- 接口: 草稿带语言 → 确认带回 ----------

@ASYNC
async def test_draft_language_round_trip(api_client, monkeypatch):
    client, db, user = api_client
    await make_ingredient(db, "tomato j", visibility="global")      # 调色板非空

    async def fake_raw(prompt):
        return AiResult(tool_input={"entries": [{
            "day_offset": 0, "meal_type": "lunch",
            "new_recipe": {
                "name": "蒜蓉小白菜", "instructions": "炒",
                "ingredients": [{
                    "new_name": "小白菜j", "amount": 200,
                    "names": {"en": "Bok choy j", "zh": "小白菜j"},
                    "per100g": {"calories": 13},
                }],
            },
        }]}, input_tokens=1, output_tokens=1)
    monkeypatch.setattr(svc, "generate_meal_plan_raw", fake_raw)

    draft = (await client.post("/meal-plans/generate", json={
        "days": 1, "meals": ["lunch"], "recipe_source": "new", "language": "zh"})).json()
    assert draft["language"] == "zh"
    assert draft["entries"][0]["new_recipe"]["ingredients"][0]["names"]["en"] == "Bok choy j"

    resp = await client.post("/meal-plans/generate/commit", json={
        "start_date": draft["start_date"], "language": draft["language"],
        "entries": [{k: draft["entries"][0][k] for k in ("day_offset", "meal_type", "new_recipe")}],
    })
    assert resp.status_code == 201, resp.text
    ing = (await db.execute(
        select(Ingredient).where(Ingredient.name_normalized == "小白菜j"))).scalar_one()
    assert ing.name_i18n == {"en": "Bok choy j", "zh": "小白菜j"}


# ---------- F1: 只复用按克计量的食材 ----------

async def _unit_native(db, name, user, **kw):
    """「块」本位食材: 营养按每 1 块记, 不知道一块多少克。"""
    ing = await make_ingredient(db, name, visibility="private", created_by=user.id, **kw)
    ing.nutrition_basis_unit, ing.nutrition_basis_amount, ing.default_unit = "块", 1, "块"
    await db.flush()
    return ing


@ASYNC
async def test_dedupe_skips_unit_native_hit(db):
    """只命中「块」本位食材 → 不复用(否则 200 克变 200 块), 按克新建。"""
    user = await make_user(db, clerk="u_f1_block")
    block = await _unit_native(db, "豆腐k", user)
    got = await _dedupe_or_create_ingredient(db, user, "豆腐k", {"calories": 76}, language="zh")
    assert got.id != block.id
    assert (got.nutrition_basis_unit, got.name) == ("g", "豆腐k")


@ASYNC
async def test_dedupe_skips_unit_native_translation_hit(db):
    user = await make_user(db, clerk="u_f1_block_tr")
    block = await _unit_native(db, "tofu block k", user, name_i18n={"zh": "豆腐块k"})
    got = await _dedupe_or_create_ingredient(db, user, "豆腐块k", None, language="zh")
    assert got.id != block.id and got.nutrition_basis_unit == "g"


@ASYNC
async def test_dedupe_prefers_gram_twin_over_unit_native(db):
    """块和克同名并存(上一条建出的那种) → 复用按克的; 按克的照常复用、不重复建。"""
    user = await make_user(db, clerk="u_f1_twin")
    await _unit_native(db, "豆腐m", user)
    gram = await make_ingredient(db, "豆腐m", visibility="private", created_by=user.id)
    got = await _dedupe_or_create_ingredient(db, user, "豆腐m", None, language="zh")
    assert got.id == gram.id


@ASYNC
async def test_build_recipe_new_name_on_unit_native_stores_grams(db):
    """端到端: AI 新食材 200 克, 名字撞上「块」本位食材 → 配料存 200 g, 不是 200 块。"""
    from app.ai.services import build_ai_recipe

    user = await make_user(db, clerk="u_f1_e2e")
    await _unit_native(db, "豆腐n", user)
    recipe = await build_ai_recipe(db, user, {
        "name": "麻婆豆腐", "instructions": "烧",
        "ingredients": [{"new_name": "豆腐n", "amount": 200, "per100g": {"calories": 76}}],
    }, language="zh")
    ri = recipe.variants[0].ingredients[0]
    assert (ri.input_unit, ri.input_amount) == ("g", 200)
