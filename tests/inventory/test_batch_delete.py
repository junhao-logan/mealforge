"""POST /inventory/batch-delete(I31): 一次删掉一张卡片里的全部批次, 要么全删要么都不删。"""
import asyncio

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.core.database import get_db
from app.ingredients.models import Ingredient
from app.inventory import services
from app.inventory.models import EntryBatchPick, InventoryItem, InventoryTransaction
from app.main import app
from app.users.models import User
from tests.factories import (
    error_code,
    make_entry,
    make_ingredient,
    make_plan,
    make_stock,
    make_user,
    make_variant,
    utc_today,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

URL = "/inventory/batch-delete"


async def _alive(db, *items) -> list[int]:
    """这些批次里还在数据库的 id(按传入顺序)。"""
    ids = [i.id for i in items]
    found = set((await db.scalars(select(InventoryItem.id).where(InventoryItem.id.in_(ids)))).all())
    return [i for i in ids if i in found]


async def test_deletes_only_the_listed_batches(api_client):
    client, db, user = api_client
    rice = await make_ingredient(db, "rice")
    a, b = await make_stock(db, user, rice, 450), await make_stock(db, user, rice, 300)
    # 同一食材: 另一个储存区的批次、已用完的批次都没列出来, 不能被带走
    freezer, empty = await make_stock(db, user, rice, 100), await make_stock(db, user, rice, 0)
    freezer.location = "freezer"
    await db.flush()

    resp = await client.post(URL, json={"item_ids": [a.id, b.id]})

    assert resp.status_code == 204
    assert await _alive(db, a, b, freezer, empty) == [freezer.id, empty.id]


async def test_other_users_batch_blocks_the_whole_delete(api_client):
    client, db, user = api_client
    other = await make_user(db, "someone_else")
    rice = await make_ingredient(db, "rice")
    mine, theirs = await make_stock(db, user, rice, 450), await make_stock(db, other, rice, 300)

    resp = await client.post(URL, json={"item_ids": [mine.id, theirs.id]})

    # 404 而不是 403: 不泄漏别人的批次存在
    assert resp.status_code == 404
    assert error_code(resp) == "inventory.item_not_found"
    assert resp.json()["detail"]["params"] == {"id": theirs.id}
    assert await _alive(db, mine, theirs) == [mine.id, theirs.id]


async def test_missing_batch_blocks_the_whole_delete(api_client):
    client, db, user = api_client
    rice = await make_ingredient(db, "rice")
    keep, gone = await make_stock(db, user, rice, 450), await make_stock(db, user, rice, 300)
    gone_id = gone.id
    await db.delete(gone)
    await db.flush()

    resp = await client.post(URL, json={"item_ids": [keep.id, gone_id]})

    assert resp.status_code == 404
    assert resp.json()["detail"]["params"] == {"id": gone_id}
    assert await _alive(db, keep) == [keep.id]


async def test_repeated_id_counts_once(api_client):
    client, db, user = api_client
    a = await make_stock(db, user, await make_ingredient(db, "rice"), 450)

    resp = await client.post(URL, json={"item_ids": [a.id, a.id]})

    assert resp.status_code == 204
    assert await _alive(db, a) == []


@pytest.mark.parametrize("ids", [[], list(range(1, 502)), [0], [2**63]])
async def test_rejects_bad_id_lists(api_client, ids):
    client, _, _ = api_client
    assert (await client.post(URL, json={"item_ids": ids})).status_code == 422


async def test_reserved_batches_can_be_deleted_and_become_a_shortfall(api_client):
    client, db, user = api_client
    rice = await make_ingredient(db, "rice")
    a, b = await make_stock(db, user, rice, 200), await make_stock(db, user, rice, 100)
    plan = await make_plan(db, user, start=utc_today(), end=utc_today())
    entry = await make_entry(db, plan, await make_variant(db, (rice, 250)), 1, day=utc_today())
    # 手选过的批次: 手选记录跟着删
    db.add(EntryBatchPick(
        entry_id=entry.id, ingredient_id=rice.id, inventory_item_id=a.id, position=0,
    ))
    await db.flush()

    assert (await client.post(URL, json={"item_ids": [a.id, b.id]})).status_code == 204

    res = (await client.get("/inventory/reservations")).json()
    assert res["batches"] == []
    assert [(s["ingredient_id"], float(s["amount"])) for s in res["shortfalls"]] == [(rice.id, 250)]
    assert await db.scalar(select(func.count()).select_from(EntryBatchPick)) == 0


async def test_ledger_rows_survive_without_the_batch(api_client):
    client, db, user = api_client
    rice = await make_ingredient(db, "rice")
    created = await client.post(
        "/inventory", json={"ingredient_id": rice.id, "input_amount": "450", "input_unit": "g"},
    )
    item_id = created.json()["id"]

    assert (await client.post(URL, json={"item_ids": [item_id]})).status_code == 204

    rows = (await db.execute(
        select(InventoryTransaction.inventory_item_id)
        .where(InventoryTransaction.ingredient_id == rice.id)
    )).all()
    assert rows == [(None,)]


# ---- 真提交: 上面的用例请求和断言共用一个 session, 漏 commit 或漏加锁都看不出来 ----

@pytest_asyncio.fixture(loop_scope="session")
async def committed(_engine):
    """真正写进数据库的一个用户 + 两批库存; 测完删掉。返回 (user, [批次 id])。"""
    async with AsyncSession(_engine, expire_on_commit=False) as s:
        user = await make_user(s, "batch_delete_committed")
        rice = await make_ingredient(s, "batch_delete_rice")
        ids = [(await make_stock(s, user, rice, g)).id for g in (450, 300)]
        await s.commit()
    yield user, ids
    async with AsyncSession(_engine) as s:
        await s.execute(delete(User).where(User.id == user.id))       # 库存级联删除
        await s.execute(delete(Ingredient).where(Ingredient.id == rice.id))
        await s.commit()


async def _count(engine, ids) -> int:
    async with AsyncSession(engine) as s:
        return await s.scalar(
            select(func.count()).select_from(InventoryItem).where(InventoryItem.id.in_(ids))
        )


async def test_delete_is_committed(_engine, committed):
    user, ids = committed

    async def _own_session():
        async with AsyncSession(_engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[get_db] = _own_session
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(URL, json={"item_ids": ids})
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 204
    assert await _count(_engine, ids) == 0


async def test_concurrent_delete_waits_then_reports_missing(_engine, committed):
    """两个请求同时删同一组: 后到的等前一个提交, 然后得知批次已经没了, 而不是假装删成功。"""
    user, ids = committed
    async with AsyncSession(_engine) as first, AsyncSession(_engine) as second:
        assert await services.delete_owned_items(first, user.id, ids) is None
        task = asyncio.create_task(services.delete_owned_items(second, user.id, ids))
        done, _ = await asyncio.wait({task}, timeout=0.3)
        assert not done
        await first.commit()
        assert await asyncio.wait_for(task, 5) == min(ids)
        await second.rollback()
    assert await _count(_engine, ids) == 0
