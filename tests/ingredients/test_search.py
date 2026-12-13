# tests/ingredients/test_search.py
"""食材搜索(D-P6): search_text 生成列 + pg_trgm —— 包含匹配、开头优先、拼写容错兜底。"""
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import select, update

from app.ingredients.access import fuzzy_eligible
from app.ingredients.models import SEARCH_TEXT_FUNCTION_SQL, Ingredient
from app.users.models import User
from tests.factories import make_ingredient

ASYNC = pytest.mark.asyncio(loop_scope="session")
ROOT = Path(__file__).resolve().parents[2]


def _ids(resp) -> list[int]:
    assert resp.status_code == 200, resp.text
    return [x["id"] for x in resp.json()]


# ---------- 迁移 / 生成列 ----------

def test_migration_function_matches_model():
    """迁移里写死的函数(已发布迁移必须可重放)与 create_all 用的定义一致。"""
    path = ROOT / "alembic" / "versions" / "d7e3a9f1c2b4_ingredient_search_trgm.py"
    spec = importlib.util.spec_from_file_location("mig_search_trgm", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.SEARCH_TEXT_FUNCTION_SQL == SEARCH_TEXT_FUNCTION_SQL


@ASYNC
async def test_search_text_generated_and_normalized(db):
    """数据库自动生成: 小写、折叠空白、去重(en 译名 = 规范名只留一份)、换行分隔。"""
    ing = await make_ingredient(
        db, "chicken  breast", name_i18n={"en": "Chicken Breast", "zh": "  鸡胸肉 "}
    )
    text = (await db.execute(
        select(Ingredient.search_text).where(Ingredient.id == ing.id)
    )).scalar_one()
    assert sorted(text.split("\n")) == ["chicken breast", "鸡胸肉"]


@ASYNC
async def test_search_text_follows_name_i18n_update(api_client):
    """改了译名, 生成列跟着变(应用不用记得同步)。"""
    client, session, _ = api_client
    ing = await make_ingredient(session, "qx tofu")
    assert _ids(await client.get("/ingredients", params={"name": "豆腐"})) == []
    await session.execute(
        update(Ingredient).where(Ingredient.id == ing.id).values(name_i18n={"zh": "老豆腐"})
    )
    await session.flush()
    assert _ids(await client.get("/ingredients", params={"name": "豆腐"})) == [ing.id]


# ---------- 包含匹配 ----------

@ASYNC
async def test_contains_matches_middle_of_any_name(api_client):
    client, session, _ = api_client
    ing = await make_ingredient(session, "chicken breast", name_i18n={"zh": "鸡胸肉"})
    await make_ingredient(session, "beef")
    assert _ids(await client.get("/ingredients", params={"name": "breast"})) == [ing.id]
    assert _ids(await client.get("/ingredients", params={"name": "胸"})) == [ing.id]
    assert _ids(await client.get("/ingredients", params={"name": "BREAST  "})) == [ing.id]


@ASYNC
async def test_contains_does_not_span_two_names(api_client):
    """规范名和译名之间用换行分隔: 「beef 猪」不会因为 'beef' + '猪肉' 拼起来而命中。"""
    client, session, _ = api_client
    await make_ingredient(session, "beef", name_i18n={"zh": "猪肉"})
    assert _ids(await client.get("/ingredients", params={"name": "beef 猪"})) == []


@ASYNC
async def test_names_starting_with_term_rank_first(api_client):
    """搜 egg: 完全相同 > 以 egg 开头 > 只是包含, 即使后者更新(sort=recent)。"""
    client, session, _ = api_client
    egg = await make_ingredient(session, "egg", name_i18n={"zh": "鸡蛋"})
    nog = await make_ingredient(session, "holiday eggnog")             # 包含, 不在开头
    plant = await make_ingredient(session, "eggplant", name_i18n={"zh": "茄子"})
    ids = _ids(await client.get("/ingredients", params={"name": "egg", "sort": "recent"}))
    assert ids == [egg.id, plant.id, nog.id]
    # 中文同理: 「蛋」→「蛋黄」→「鸡蛋」
    yolk = await make_ingredient(session, "yolk", name_i18n={"zh": "蛋黄"})
    dan = await make_ingredient(session, "qx dan", name_i18n={"zh": "蛋"})
    ids = _ids(await client.get("/ingredients", params={"name": "蛋", "sort": "recent"}))
    assert ids == [dan.id, yolk.id, egg.id]


@ASYNC
async def test_search_respects_visibility_and_scope(api_client):
    client, session, user = api_client
    other = User(clerk_user_id="search_other")
    session.add(other)
    await session.flush()
    mine = await make_ingredient(session, "qx sauce mine", visibility="private",
                                 created_by=user.id)
    await make_ingredient(session, "qx sauce theirs", visibility="private",
                          created_by=other.id)
    glob = await make_ingredient(session, "qx sauce global")
    assert sorted(_ids(await client.get("/ingredients", params={"name": "sauce"}))) == sorted(
        [mine.id, glob.id]
    )
    assert _ids(await client.get(
        "/ingredients", params={"name": "sauce", "scope": "mine"}
    )) == [mine.id]


# ---------- 拼写容错兜底 ----------

@ASYNC
async def test_fuzzy_fallback_when_nothing_matches(api_client):
    client, session, _ = api_client
    chicken = await make_ingredient(session, "chicken thigh")
    await make_ingredient(session, "salmon")
    resp = await client.get("/ingredients", params={"name": "chiken"})
    assert _ids(resp) == [chicken.id]
    assert resp.headers.get("x-search-mode") == "fuzzy"


@ASYNC
async def test_exact_hits_never_mixed_with_fuzzy(api_client):
    """有包含匹配时只返回包含匹配, 也不带 fuzzy 头。"""
    client, session, _ = api_client
    hit = await make_ingredient(session, "chicken thigh")
    await make_ingredient(session, "chickpea")
    resp = await client.get("/ingredients", params={"name": "chicken"})
    assert _ids(resp) == [hit.id]
    assert "x-search-mode" not in resp.headers


@ASYNC
async def test_fuzzy_respects_visibility(api_client):
    client, session, _ = api_client
    other = User(clerk_user_id="fuzzy_other")
    session.add(other)
    await session.flush()
    await make_ingredient(session, "broccoli secret", visibility="private", created_by=other.id)
    resp = await client.get("/ingredients", params={"name": "brocoli"})
    assert _ids(resp) == []
    assert "x-search-mode" not in resp.headers


@ASYNC
async def test_fuzzy_skipped_for_short_or_non_ascii_terms(api_client):
    client, session, _ = api_client
    await make_ingredient(session, "egg", name_i18n={"zh": "鸡蛋"})
    for term in ("egx", "鸡旦"):
        resp = await client.get("/ingredients", params={"name": term})
        assert _ids(resp) == [], term
        assert "x-search-mode" not in resp.headers


@pytest.mark.parametrize("term,ok", [
    ("chiken", True), ("Brocoli ", True), ("egg", False), ("鸡胸肉肉", False), ("café", False),
])
def test_fuzzy_eligible(term, ok):
    assert fuzzy_eligible(term) is ok


@ASYNC
async def test_fuzzy_header_readable_cross_origin(api_client):
    """前端(另一个域名)要读得到 X-Search-Mode: CORS 必须 expose 它。"""
    client, session, _ = api_client
    await make_ingredient(session, "chicken thigh")
    resp = await client.get(
        "/ingredients", params={"name": "chiken"}, headers={"Origin": "http://localhost:5173"}
    )
    assert resp.headers.get("x-search-mode") == "fuzzy"
    assert "x-search-mode" in resp.headers.get("access-control-expose-headers", "").lower()


def test_direct_connections_force_custom_plans():
    """直连时每次按实际参数规划(对齐生产 pooled 端点), 避免搜索被通用计划拖慢; pooled 不传。"""
    from app.core.database import _build_connect_args

    direct = _build_connect_args("postgresql+asyncpg://u:p@localhost:5432/db")
    assert direct["server_settings"]["plan_cache_mode"] == "force_custom_plan"
    pooled = _build_connect_args("postgresql+asyncpg://u:p@ep-x-pooler.neon.tech/db")
    assert "server_settings" not in pooled and pooled["statement_cache_size"] == 0
