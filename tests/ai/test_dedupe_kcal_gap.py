# tests/ai/test_dedupe_kcal_gap.py
"""B4.4 / D-AI12: 查重命中但热量和 AI 估算差太多 → USDA 仲裁; 仍不一致就不复用(同名不同物)。"""
from decimal import Decimal

import pytest

import app.ai.usda as usda
from app.ai.services import _dedupe_or_create_ingredient, kcal_too_different
from app.core.config import get_settings
from tests.factories import make_ingredient, make_user

ASYNC = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def fake_usda(monkeypatch):
    """开启 USDA + 内存缓存 + 假 API(CI 没有 Redis, 也连不到 USDA)。"""
    monkeypatch.setattr(get_settings(), "usda_api_key", "test-key")
    store, state = {}, {"calls": [], "responses": {}}

    async def get(_r, key):
        return store.get(key)

    async def set_(_r, key, value, ttl=0):
        store[key] = value

    async def search(query):
        state["calls"].append(query)
        return state["responses"].get(query, {"foods": []})
    monkeypatch.setattr(usda, "cache_get", get)
    monkeypatch.setattr(usda, "cache_set", set_)
    monkeypatch.setattr(usda, "_search", search)

    async def foods(fdc_ids):          # 份量(E6): 不关心
        return []
    monkeypatch.setattr(usda, "fetch_foods", foods)
    return state


def _food(fdc_id, kcal):
    return {"foods": [{"fdcId": fdc_id, "description": "x",
                       "foodNutrients": [{"nutrientId": 1008, "value": kcal}]}]}


async def _ing(db, name, kcal, **kw):
    ing = await make_ingredient(db, name, **kw)
    ing.per_100g_calories = Decimal(str(kcal))
    await db.flush()
    return ing


def test_kcal_gap_needs_both_relative_and_absolute():
    assert not kcal_too_different(13, 25)       # 相对差大, 绝对只差 12: 低热量蔬菜别误判
    assert not kcal_too_different(500, 560)     # 绝对差 60 以上但相对只差 11%
    assert kcal_too_different(100, 300)
    assert kcal_too_different(50, 140)
    assert not kcal_too_different(None, 300) and not kcal_too_different(100, None)


@ASYNC
async def test_close_hit_is_reused_without_usda_call(db, fake_usda):
    user = await make_user(db, clerk="u_gap_close")
    hit = await _ing(db, "cream g1", 340)
    got = await _dedupe_or_create_ingredient(db, user, "Cream g1", {"calories": 300})
    assert got.id == hit.id and fake_usda["calls"] == []


@ASYNC
async def test_far_hit_without_usda_creates_new(db, monkeypatch):
    """差太多且没有 USDA 可仲裁 → 不复用, 新建(用 AI 估算)。"""
    monkeypatch.setattr(get_settings(), "usda_api_key", "")
    user = await make_user(db, clerk="u_gap_nousda")
    hit = await _ing(db, "cream g2", 340)                       # 重奶油
    got = await _dedupe_or_create_ingredient(db, user, "Cream g2", {"calories": 45})
    assert got.id != hit.id
    assert (got.per_100g_calories, got.nutrition_source) == (45, "ai_estimate")


@ASYNC
async def test_usda_sides_with_library_keeps_hit(db, fake_usda):
    """AI 估错了: USDA 和库里一致 → 照常复用。"""
    fake_usda["responses"]["peanut butter g3"] = _food(5001, 588)
    user = await make_user(db, clerk="u_gap_lib")
    hit = await _ing(db, "peanut butter g3", 590)
    got = await _dedupe_or_create_ingredient(db, user, "Peanut butter g3", {"calories": 200})
    assert got.id == hit.id and fake_usda["calls"] == ["peanut butter g3"]


@ASYNC
async def test_usda_sides_with_ai_creates_from_usda(db, fake_usda):
    """库里那个只是同名: USDA 和 AI 一致 → 用 USDA 营养新建。"""
    fake_usda["responses"]["cream g4"] = _food(5002, 40)
    user = await make_user(db, clerk="u_gap_ai")
    hit = await _ing(db, "cream g4", 340)
    got = await _dedupe_or_create_ingredient(db, user, "Cream g4", {"calories": 45})
    assert got.id != hit.id
    assert (got.per_100g_calories, got.nutrition_source, got.nutrition_ref_fdc_id) == (
        40, "usda", "5002")


@ASYNC
async def test_skips_to_next_consistent_candidate(db, monkeypatch):
    """同名的第二个候选和 AI 一致(比如上次新建的那个) → 复用它, 不再新建第三个。"""
    monkeypatch.setattr(get_settings(), "usda_api_key", "")
    user = await make_user(db, clerk="u_gap_twin")
    await _ing(db, "cream g5", 340)
    twin = await _ing(db, "cream g5", 45, visibility="private", created_by=user.id)
    got = await _dedupe_or_create_ingredient(db, user, "Cream g5", {"calories": 40})
    assert got.id == twin.id


@ASYNC
async def test_gap_uses_per_100g_even_with_other_basis(db, monkeypatch):
    """营养基准是 50 g 的按克食材: 100 kcal / 50 g = 200 kcal / 100 g, 与 AI 的 200 一致。"""
    monkeypatch.setattr(get_settings(), "usda_api_key", "")
    user = await make_user(db, clerk="u_gap_basis")
    hit = await _ing(db, "granola g6", 100)
    hit.nutrition_basis_amount = Decimal("50")
    await db.flush()
    got = await _dedupe_or_create_ingredient(db, user, "Granola g6", {"calories": 200})
    assert got.id == hit.id
