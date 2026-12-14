# tests/ai/test_usda.py
"""E2 / D-AI11: AI 新食材按英文名查 USDA。外部 API 一律 mock(云端测试连不到 USDA)。"""
import pytest
from sqlalchemy import select

import app.ai.usda as usda
from app.ai.services import build_ai_recipe, usda_query
from app.core.config import get_settings
from app.ingredients.models import Ingredient
from tests.factories import make_ingredient, make_user

ASYNC = pytest.mark.asyncio(loop_scope="session")


def _payload(fdc_id=1001, kcal=13.0, energy_id=1008, protein=1.5):
    return {"foods": [{
        "fdcId": fdc_id, "description": "Cabbage, chinese (pak-choi), raw",
        "foodNutrients": [
            {"nutrientId": energy_id, "value": kcal, "unitName": "KCAL"},
            {"nutrientId": 1003, "value": protein, "unitName": "G"},
            {"nutrientId": 1004, "value": 0.2, "unitName": "G"},
            {"nutrientId": 1005, "value": 2.2, "unitName": "G"},
        ],
    }]}


@pytest.fixture(autouse=True)
def fake_cache(monkeypatch):
    """内存版缓存: CI 没有 Redis。
    真 Redis 不可用时 cache.py 降级成「永远未命中」, 测不出缓存逻辑。"""
    store = {}

    async def get(_redis, key):
        return store.get(key)

    async def set_(_redis, key, value, ttl=0):
        store[key] = value
    monkeypatch.setattr(usda, "cache_get", get)
    monkeypatch.setattr(usda, "cache_set", set_)
    return store


@pytest.fixture
def fake_usda(monkeypatch):
    """开启功能 + 替换真 API 调用; calls 记录每次真实查询的词, responses 按词给响应。"""
    monkeypatch.setattr(get_settings(), "usda_api_key", "test-key")
    state = {"calls": [], "responses": {}, "error": None}

    async def fake_search(query):
        state["calls"].append(query)
        if state["error"]:
            raise state["error"]
        return state["responses"].get(query, {"foods": []})
    monkeypatch.setattr(usda, "_search", fake_search)

    async def fake_foods(fdc_ids):     # 份量(E6): 这里的测试不关心, 返回没有份量
        state.setdefault("food_calls", []).append(list(fdc_ids))
        return [{"fdcId": int(x), "foodPortions": []} for x in fdc_ids]
    monkeypatch.setattr(usda, "fetch_foods", fake_foods)
    return state


# ---------- 解析 / 查询词 ----------

def test_parse_first_food_energy_priority_and_missing():
    m = usda.parse_first_food(_payload(energy_id=2047, kcal=20))
    assert (m.fdc_id, m.calories, m.protein, m.carbs, m.fat) == ("1001", 20.0, 1.5, 2.2, 0.2)
    assert usda.parse_first_food({"foods": []}) is None
    no_kcal = _payload()
    no_kcal["foods"][0]["foodNutrients"] = [{"nutrientId": 1003, "value": 1}]
    assert usda.parse_first_food(no_kcal) is None            # 没热量 = 不可信, 不用


def test_usda_query_prefers_english_name():
    assert usda_query("小白菜", {"en": "Bok choy", "zh": "小白菜"}) == "Bok choy"
    assert usda_query("bok choy", {}) == "bok choy"
    assert usda_query("小白菜", {"zh": "小白菜"}) is None      # 只有中文: 不查


# ---------- lookup: 开关 / 缓存 / 降级 ----------

@ASYNC
async def test_lookup_disabled_without_key(monkeypatch):
    monkeypatch.setattr(get_settings(), "usda_api_key", "")
    called = []

    async def boom(q):
        called.append(q)
        return {}
    monkeypatch.setattr(usda, "_search", boom)
    assert await usda.lookup("egg") is None and called == []


@ASYNC
async def test_lookup_caches_hits_and_misses(fake_usda):
    fake_usda["responses"]["bok choy u"] = _payload()
    a = await usda.lookup("Bok  Choy U")
    b = await usda.lookup("bok choy u")
    assert a == b and a.fdc_id == "1001"
    assert await usda.lookup("nothing u") is None
    assert await usda.lookup("nothing u") is None
    assert fake_usda["calls"] == ["bok choy u", "nothing u"]      # 命中和「搜不到」都只查一次


@ASYNC
async def test_lookup_error_falls_back_and_is_not_cached(fake_usda):
    import httpx
    fake_usda["error"] = httpx.ConnectTimeout("timeout")
    assert await usda.lookup("flaky u") is None
    fake_usda["error"] = None
    fake_usda["responses"]["flaky u"] = _payload(fdc_id=1002)
    assert (await usda.lookup("flaky u")).fdc_id == "1002"       # 出错不缓存, 下次重试


# ---------- 接进 AI 建菜谱 ----------

def _recipe(*lines):
    return {"name": "炒青菜", "instructions": "炒", "ingredients": list(lines)}


@ASYNC
async def test_new_ingredient_uses_usda_nutrition(db, fake_usda):
    fake_usda["responses"]["bok choy v"] = _payload(fdc_id=2001, kcal=13)
    user = await make_user(db, clerk="u_usda_new")
    await build_ai_recipe(db, user, _recipe({
        "new_name": "小白菜v", "names": {"en": "Bok choy v"}, "amount": 200,
        "per100g": {"calories": 99},                               # AI 估的, 应被 USDA 取代
    }), language="zh")
    ing = (await db.execute(
        select(Ingredient).where(Ingredient.name_normalized == "小白菜v"))).scalar_one()
    assert (ing.per_100g_calories, ing.nutrition_source, ing.nutrition_ref_fdc_id) == (
        13, "usda", "2001")
    assert ing.usda_fdc_id is None and ing.visibility == "private"


@ASYNC
async def test_usda_match_reuses_seed_across_names(db, fake_usda):
    """名字对不上任何食材, 但 USDA 查到的记录正是内置种子 → 复用种子, 不新建。"""
    seed = await make_ingredient(db, "cabbage, chinese w")
    seed.usda_fdc_id = "3001"
    await db.flush()
    fake_usda["responses"]["pak choi w"] = _payload(fdc_id=3001)
    user = await make_user(db, clerk="u_usda_seed")
    recipe = await build_ai_recipe(db, user, _recipe(
        {"new_name": "青江菜w", "names": {"en": "Pak choi w"}, "amount": 100}), language="zh")
    assert recipe.variants[0].ingredients[0].ingredient_id == seed.id


@ASYNC
async def test_same_usda_record_reuses_own_earlier_ingredient(db, fake_usda):
    fake_usda["responses"]["bok choy x"] = _payload(fdc_id=4001)
    fake_usda["responses"]["pak choi x"] = _payload(fdc_id=4001)
    user = await make_user(db, clerk="u_usda_own")
    r1 = await build_ai_recipe(db, user, _recipe({"new_name": "Bok choy x", "amount": 1}))
    r2 = await build_ai_recipe(db, user, _recipe({"new_name": "Pak choi x", "amount": 1}))
    ids = [r.variants[0].ingredients[0].ingredient_id for r in (r1, r2)]
    assert ids[0] == ids[1]


@ASYNC
async def test_no_usda_result_keeps_ai_estimate(db, fake_usda):
    user = await make_user(db, clerk="u_usda_miss")
    await build_ai_recipe(db, user, _recipe(
        {"new_name": "Dragon fruit jam y", "amount": 30, "per100g": {"calories": 250}}))
    ing = (await db.execute(select(Ingredient).where(
        Ingredient.name_normalized == "dragon fruit jam y"))).scalar_one()
    assert (ing.per_100g_calories, ing.nutrition_source, ing.nutrition_ref_fdc_id) == (
        250, "ai_estimate", None)


@ASYNC
async def test_local_hit_and_chinese_only_skip_usda(db, fake_usda):
    """库里已有的(最常见)和只有中文名的, 都不花外部调用。"""
    await make_ingredient(db, "tomato z")
    user = await make_user(db, clerk="u_usda_skip")
    await build_ai_recipe(db, user, _recipe(
        {"new_name": "Tomato z", "amount": 100},
        {"new_name": "腐乳z", "amount": 10, "per100g": {"calories": 130}},
    ), language="zh")
    assert fake_usda["calls"] == []


@ASYNC
async def test_ingredient_api_exposes_nutrition_source(api_client):
    client, db, user = api_client
    ing = await make_ingredient(db, "nutrition source api")
    ing.nutrition_source = "usda"
    await db.flush()
    rows = (await client.get("/ingredients", params={"q": "nutrition source api"})).json()
    assert rows[0]["nutrition_source"] == "usda"


@ASYNC
async def test_recipe_api_exposes_ingredient_nutrition_source(api_client):
    """菜谱详情的配料带营养来源, 前端打「USDA / AI 估算」标签。"""
    from tests.factories import make_variant

    client, db, user = api_client
    ing = await make_ingredient(db, "recipe source api")
    ing.nutrition_source = "ai_estimate"
    await db.flush()
    variant = await make_variant(db, (ing, 50))
    body = (await client.get(f"/recipes/{variant.recipe_id}")).json()
    assert body["variants"][0]["ingredients"][0]["ingredient_nutrition_source"] == "ai_estimate"
