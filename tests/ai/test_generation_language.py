# tests/ai/test_generation_language.py
"""AI 生成语言(F11): 单菜谱生成跟随界面语言; prompt 写可读语言名; 做法名不写死中文。"""
import pytest

import app.ai.services as svc
from app.ai.client import AiResult
from app.ai.prompts import build_meal_plan_message, build_user_message, language_instruction
from app.ai.services import _ingredient_palette, _inventory_ingredient_ids, generate_recipe
from tests.factories import make_ingredient, make_stock, make_user

ASYNC = pytest.mark.asyncio(loop_scope="session")


# ---------- prompt(纯函数) ----------

def test_language_instruction_uses_readable_name():
    """写语言名而非代码; zh-CN 退到 zh; 不认识的原样给; 不给 → 不加。"""
    assert "简体中文" in language_instruction("zh")
    assert "简体中文" in language_instruction("zh-CN")
    assert "English" in language_instruction("en")
    assert "fr" in language_instruction("fr")
    assert language_instruction(None) is None
    assert language_instruction("") is None


def test_recipe_prompt_has_language_line_only_when_given():
    ings = [{"id": 1, "name": "番茄", "unit": "g"}]
    assert "【语言】" not in build_user_message(ings)          # 旧客户端: 行为不变
    assert "English" in build_user_message(ings, language="en")


def test_meal_plan_prompt_shares_language_line():
    msg = build_meal_plan_message([], days=1, meals=["lunch"], language="zh")
    assert language_instruction("zh") in msg


# ---------- grounding / 端到端 ----------

@ASYNC
async def test_stock_palette_names_follow_language(db):
    """「只用库存」的 grounding = 限定库存的 palette: 中文生成时 AI 看到中文名。"""
    user = await make_user(db, clerk="u_lang_catalog")
    ing = await make_ingredient(db, "spinach l", name_i18n={"zh": "菠菜l"})
    await make_stock(db, user, ing, 300)
    stock = await _inventory_ingredient_ids(db, user.id)

    async def names(lang):
        palette = await _ingredient_palette(db, user.id, only_ids=stock, language=lang)
        return {c["id"]: c["name"] for c in palette}

    assert (await names("zh"))[ing.id] == "菠菜l"
    assert (await names("en"))[ing.id] == "spinach l"
    assert (await names(None))[ing.id] == "spinach l"


@ASYNC
async def test_generate_recipe_passes_language_and_neutral_variant_name(db, monkeypatch):
    """prompt 带语言 + 中文食材名; 做法名是中英通用的「AI」(原「AI 生成」英文界面也显示中文)。"""
    user = await make_user(db, clerk="u_lang_gen")
    ing = await make_ingredient(db, "tomato l", name_i18n={"zh": "番茄l"})
    await make_stock(db, user, ing, 500)
    seen = {}

    async def fake_raw(prompt):
        seen["prompt"] = prompt
        return AiResult(tool_input={
            "name": "番茄炒蛋", "servings": 1, "instructions": "炒",
            "ingredients": [{"ingredient_id": ing.id, "amount": 200}],
        }, input_tokens=10, output_tokens=10)
    monkeypatch.setattr(svc, "generate_recipe_raw", fake_raw)

    recipe = await generate_recipe(db, user, language="zh")

    assert "简体中文" in seen["prompt"]
    assert f"ingredient_id={ing.id}: 番茄l" in seen["prompt"]
    assert recipe.variants[0].name == "AI"


@ASYNC
async def test_generate_endpoint_accepts_language(api_client, monkeypatch):
    client, db, user = api_client
    ing = await make_ingredient(db, "rice l", name_i18n={"zh": "米饭l"})
    await make_stock(db, user, ing, 500)
    seen = {}

    async def fake_raw(prompt):
        seen["prompt"] = prompt
        return AiResult(tool_input={
            "name": "Rice bowl", "servings": 1, "instructions": "cook",
            "ingredients": [{"ingredient_id": ing.id, "amount": 150}],
        }, input_tokens=10, output_tokens=10)
    monkeypatch.setattr(svc, "generate_recipe_raw", fake_raw)

    resp = await client.post("/recipes/generate", json={"language": "en"})
    assert resp.status_code == 201
    assert "English" in seen["prompt"] and "rice l" in seen["prompt"]

    too_long = await client.post("/recipes/generate", json={"language": "x" * 11})
    assert too_long.status_code == 422
