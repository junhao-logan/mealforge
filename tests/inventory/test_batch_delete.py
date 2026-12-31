"""POST /inventory/batch-delete(I31): 一次删掉一张卡片里的全部批次, 要么全删要么都不删。"""
import pytest
from sqlalchemy import func, select

from app.inventory.models import EntryBatchPick, InventoryItem, InventoryTransaction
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


@pytest.mark.parametrize("ids", [[], list(range(1, 502))])
async def test_rejects_empty_or_oversized_list(api_client, ids):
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
