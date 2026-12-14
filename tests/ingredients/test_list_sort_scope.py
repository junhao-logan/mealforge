# tests/ingredients/test_list_sort_scope.py
"""GET /ingredients 的 sort(recent = 最近使用 I20 / name) 与 scope(mine/all) 参数。"""
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.inventory.models import InventoryTransaction
from app.inventory.services import touch_last_used
from app.users.models import User
from tests.factories import make_ingredient

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _names(resp):
    return [i["name"] for i in resp.json()]


async def test_sort_recent_newest_first(api_client):
    """sort=recent: 都没用过时, 后建的排前面(id 倒序)。"""
    client, db, user = api_client
    await make_ingredient(db, "zzz_old", visibility="global")
    await make_ingredient(db, "zzz_new", visibility="global")
    resp = await client.get("/ingredients", params={"name": "zzz", "sort": "recent"})
    names = await _names(resp)
    assert names.index("zzz_new") < names.index("zzz_old")


async def test_sort_name_alphabetical(api_client):
    """sort=name: 按名字 A-Z。"""
    client, db, user = api_client
    await make_ingredient(db, "sortb_banana", visibility="global")
    await make_ingredient(db, "sorta_apple", visibility="global")
    resp = await client.get("/ingredients", params={"name": "sort", "sort": "name"})
    names = await _names(resp)
    assert names.index("sorta_apple") < names.index("sortb_banana")


async def test_scope_mine_only_own(api_client):
    """scope=mine: 只返回自己创建的, 不含公共库。"""
    client, db, user = api_client
    await make_ingredient(db, "mine_scope_tofu", visibility="private", created_by=user.id)
    await make_ingredient(db, "public_scope_salt", visibility="global")
    resp = await client.get("/ingredients", params={"scope": "mine"})
    names = await _names(resp)
    assert "mine_scope_tofu" in names
    assert "public_scope_salt" not in names


async def test_scope_mine_excludes_others_private(api_client):
    """scope=mine 也不含别人的私有。"""
    client, db, user = api_client
    other = User(clerk_user_id="other_scope_user")
    db.add(other)
    await db.flush()
    await make_ingredient(db, "others_secret", visibility="private", created_by=other.id)
    resp = await client.get("/ingredients", params={"scope": "mine"})
    assert "others_secret" not in await _names(resp)


# ── sort=recent = 最近使用(I20): 最后入库 / 餐次扣减时间(I23 起读 ingredient_last_used) ──

_T0 = datetime(2026, 6, 1, 12, tzinfo=UTC)


async def _txn(db, user, ing, reason, minutes):
    """直接写一条流水 + 照写入路径的口径记最后使用时间(只有入库 / 餐次扣减算, I23);
    时间显式给(同一事务里 now() 都一样, 排不出先后)。
    走真实写入路径的见 test_ledger_retention.py。"""
    at = _T0 + timedelta(minutes=minutes)
    db.add(InventoryTransaction(
        user_id=user.id, ingredient_id=ing.id, delta_grams=Decimal("100"),
        reason=reason, occurred_at=at,
    ))
    await db.flush()
    if reason in ("purchase", "meal_consumption"):
        await touch_last_used(db, user.id, [ing.id], at=at)


async def _recent(client, name):
    return await _names(await client.get("/ingredients", params={"name": name, "sort": "recent"}))


async def test_recent_used_global_before_newer_unused(api_client):
    """入库过的内置食材排在更新建但没用过的前面(白米场景)。"""
    client, db, user = api_client
    rice = await make_ingredient(db, "ruse_rice", visibility="global")
    await make_ingredient(db, "ruse_newer", visibility="global")
    await _txn(db, user, rice, "purchase", 0)
    names = await _recent(client, "ruse")
    assert names.index("ruse_rice") < names.index("ruse_newer")


async def test_recent_orders_by_last_use(api_client):
    """用过的按最后一次使用倒序; 餐次扣减也算使用; 同一食材取最晚那次。"""
    client, db, user = api_client
    a = await make_ingredient(db, "rlast_a", visibility="global")
    b = await make_ingredient(db, "rlast_b", visibility="global")
    c = await make_ingredient(db, "rlast_c", visibility="global")
    await _txn(db, user, a, "purchase", 0)
    await _txn(db, user, b, "purchase", 10)
    await _txn(db, user, c, "purchase", 5)
    await _txn(db, user, a, "meal_consumption", 20)     # a 最近被吃掉 → 第一
    assert await _recent(client, "rlast") == ["rlast_a", "rlast_b", "rlast_c"]


async def test_recent_reversal_not_usage(api_client):
    """撤销完成餐次的冲销流水不算使用。"""
    client, db, user = api_client
    a = await make_ingredient(db, "rrev_a", visibility="global")
    b = await make_ingredient(db, "rrev_b", visibility="global")
    await _txn(db, user, a, "purchase", 0)
    await _txn(db, user, b, "purchase", 10)
    await _txn(db, user, a, "meal_reversal", 30)
    await _txn(db, user, a, "reversal_lost", 31)
    assert await _recent(client, "rrev") == ["rrev_b", "rrev_a"]


async def test_recent_unused_fall_back_to_newest_first(api_client):
    """没用过的排在用过的后面, 之间按 id 倒序(新建在前)。"""
    client, db, user = api_client
    used = await make_ingredient(db, "runu_used", visibility="global")
    await make_ingredient(db, "runu_old", visibility="global")
    await make_ingredient(db, "runu_new", visibility="global")
    await _txn(db, user, used, "purchase", 0)
    assert await _recent(client, "runu") == ["runu_used", "runu_new", "runu_old"]


async def test_recent_ignores_other_users_history(api_client):
    """别人的使用记录不影响我的排序。"""
    client, db, user = api_client
    other = User(clerk_user_id="other_recent_user")
    db.add(other)
    await db.flush()
    a = await make_ingredient(db, "roth_a", visibility="global")
    await make_ingredient(db, "roth_b", visibility="global")
    await _txn(db, other, a, "purchase", 0)
    assert await _recent(client, "roth") == ["roth_b", "roth_a"]


async def test_recent_match_rank_still_first(api_client):
    """搜索时匹配度优先(D-P6), 同一档里再按最近使用。"""
    client, db, user = api_client
    exact = await make_ingredient(db, "rmatch", visibility="global")
    contains = await make_ingredient(db, "big rmatch", visibility="global")
    await _txn(db, user, contains, "purchase", 10)
    await _txn(db, user, exact, "purchase", 0)
    assert await _recent(client, "rmatch") == ["rmatch", "big rmatch"]


async def test_recent_after_adding_inventory(api_client):
    """端到端: 走 POST /inventory 入库后, 该食材排到最前。"""
    client, db, user = api_client
    rice = await make_ingredient(db, "re2e_rice", visibility="global")
    await make_ingredient(db, "re2e_newer", visibility="global")
    resp = await client.post("/inventory", json={
        "ingredient_id": rice.id, "input_amount": "500", "input_unit": "g",
    })
    assert resp.status_code == 201, resp.text
    assert (await _recent(client, "re2e"))[0] == "re2e_rice"


async def test_recent_scope_mine(api_client):
    """「我的食物」tab 同样按最近使用。"""
    client, db, user = api_client
    a = await make_ingredient(db, "rmine_a", visibility="private", created_by=user.id)
    await make_ingredient(db, "rmine_b", visibility="private", created_by=user.id)
    await _txn(db, user, a, "purchase", 0)
    resp = await client.get(
        "/ingredients", params={"scope": "mine", "sort": "recent", "name": "rmine"}
    )
    assert await _names(resp) == ["rmine_a", "rmine_b"]


async def test_recent_unfiltered_paginates_across_used_and_unused(api_client):
    """不搜索时(打开弹窗)拆两段查(I20): 翻页跨过「用过 / 没用过」的边界也连续、不重不漏。"""
    client, db, user = api_client
    ings = [
        await make_ingredient(db, f"rpage_{i}", visibility="private", created_by=user.id)
        for i in range(5)
    ]
    await _txn(db, user, ings[1], "purchase", 0)
    await _txn(db, user, ings[3], "purchase", 10)
    expected = ["rpage_3", "rpage_1", "rpage_4", "rpage_2", "rpage_0"]

    async def page(skip, limit):
        resp = await client.get("/ingredients", params={
            "scope": "mine", "sort": "recent", "skip": skip, "limit": limit,
        })
        return [n for n in await _names(resp) if n.startswith("rpage_")]

    assert await page(0, 10) == expected
    for limit in (1, 2, 3):
        got = []
        for skip in range(0, 5, limit):
            got += await page(skip, limit)
        assert got == expected, limit
