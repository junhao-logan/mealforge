# tests/inventory/test_ledger_retention.py
"""库存流水保留期清理(I2 / I23) + 「最后使用时间」汇总表。

· 清理: 没挂餐次的按时间删; 挂了餐次的按整餐删(全部过期才删), 撤销净额永远正确。
· ingredient_last_used: 入库 / 完成餐次时同事务写入, 清理流水后「最近使用」排序不受影响。
"""
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, update

import app.ops.purge_inventory_ledger as ops
from app.inventory.models import IngredientLastUsed, InventoryTransaction
from app.inventory.retention import cutoff_for, purge_ledger, purge_stats
from app.inventory.schemas import InventoryItemCreate
from app.inventory.services import (
    create_inventory_item,
    deduct_for_entry,
    restock_for_entry,
    touch_last_used,
)
from tests.factories import (
    make_entry,
    make_ingredient,
    make_plan,
    make_stock,
    make_user,
    make_variant,
    utc_today,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

NOW = datetime.now(UTC)
CUTOFF = cutoff_for(90, now=NOW)
FUTURE = utc_today() + timedelta(days=10)


def ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


async def _txn(db, user, ing, reason, days_ago, *, entry=None, batch=None, delta="100"):
    t = InventoryTransaction(
        user_id=user.id, ingredient_id=ing.id, delta_grams=Decimal(delta), reason=reason,
        occurred_at=ago(days_ago),
        source_entry_id=entry.id if entry else None,
        inventory_item_id=batch.id if batch else None,
    )
    db.add(t)
    await db.flush()
    return t


async def _ids(db, user):
    return set((await db.execute(
        select(InventoryTransaction.id).where(InventoryTransaction.user_id == user.id)
    )).scalars().all())


async def _age_entry_rows(db, entry, days_ago):
    """把某一餐已有的流水整体挪到 N 天前(真实写入路径的 occurred_at 是 now())。"""
    await db.execute(
        update(InventoryTransaction)
        .where(InventoryTransaction.source_entry_id == entry.id)
        .values(occurred_at=ago(days_ago))
    )


async def _completed_meal(db, user, ing, grams, stock_grams=100):
    batch = await make_stock(db, user, ing, stock_grams, expires_at=FUTURE)
    v = await make_variant(db, (ing, grams))
    today = utc_today()
    p = await make_plan(db, user, start=today, end=today + timedelta(days=6))
    e = await make_entry(db, p, v, servings=1, day=today)
    await deduct_for_entry(db, user.id, e)
    e.is_completed = True
    await db.flush()
    return e, batch


# ---------- 清理规则 ----------

async def test_purge_by_time_boundary(db):
    """没挂餐次的流水: 早于 90 天的删, 89 天的留。"""
    u = await make_user(db, "ret_time")
    ing = await make_ingredient(db, "ret_time_ing")
    old = await _txn(db, u, ing, "purchase", 91)
    keep = await _txn(db, u, ing, "purchase", 89)

    assert await purge_ledger(db, CUTOFF) >= 1
    left = await _ids(db, u)
    assert old.id not in left and keep.id in left


async def test_purge_whole_entry_only(db):
    """一餐的流水有一条还在保留期内 → 整组保留; 全部过期 → 整组删除。"""
    u = await make_user(db, "ret_entry")
    ing = await make_ingredient(db, "ret_entry_ing")
    v = await make_variant(db, (ing, 50))
    p = await make_plan(db, u)
    mixed = await make_entry(db, p, v, servings=1)
    gone = await make_entry(db, p, v, servings=1)
    m1 = await _txn(db, u, ing, "meal_consumption", 120, entry=mixed, delta="-50")
    m2 = await _txn(db, u, ing, "meal_reversal", 30, entry=mixed, delta="50")
    g1 = await _txn(db, u, ing, "meal_consumption", 120, entry=gone, delta="-50")
    g2 = await _txn(db, u, ing, "meal_reversal", 100, entry=gone, delta="50")

    stats = await purge_stats(db, CUTOFF)
    assert stats["held_by_entry"] >= 1

    await purge_ledger(db, CUTOFF)
    left = await _ids(db, u)
    assert {m1.id, m2.id} <= left
    assert not ({g1.id, g2.id} & left)


async def test_partial_history_does_not_break_restock(db):
    """完成 → 撤销 → 再完成: 第一轮扣减过期但同一餐有新流水 → 不删, 撤销仍退回库存。
    (若只删最旧那条, 净额 = +60 − 60 = 0, 就不退了。)"""
    u = await make_user(db, "ret_cycle")
    ing = await make_ingredient(db, "ret_cycle_ing")
    e, batch = await _completed_meal(db, u, ing, 60)
    await restock_for_entry(db, u.id, e)                 # 第一轮撤销
    await db.execute(
        update(InventoryTransaction)
        .where(InventoryTransaction.source_entry_id == e.id,
               InventoryTransaction.reason == "meal_consumption")
        .values(occurred_at=ago(100))
    )
    await db.execute(
        update(InventoryTransaction)
        .where(InventoryTransaction.source_entry_id == e.id,
               InventoryTransaction.reason == "meal_reversal")
        .values(occurred_at=ago(60))
    )
    await deduct_for_entry(db, u.id, e)                  # 再完成(今天)
    await db.refresh(batch)
    assert batch.quantity_grams == Decimal("40")

    await purge_ledger(db, CUTOFF)
    assert await restock_for_entry(db, u.id, e) == []
    await db.refresh(batch)
    assert batch.quantity_grams == Decimal("100")       # 退回了


async def test_restock_after_whole_entry_purged_is_noop(db):
    """整餐流水都过期被删 → 撤销不再退库存(三个月前的食材早已不在), 也不报错。"""
    u = await make_user(db, "ret_noop")
    ing = await make_ingredient(db, "ret_noop_ing")
    e, batch = await _completed_meal(db, u, ing, 60)
    await _age_entry_rows(db, e, 100)
    await purge_ledger(db, CUTOFF)

    assert await restock_for_entry(db, u.id, e) == []
    await db.refresh(batch)
    assert batch.quantity_grams == Decimal("40")


async def test_purge_in_batches_and_idempotent(db):
    u = await make_user(db, "ret_batch")
    ing = await make_ingredient(db, "ret_batch_ing")
    for _ in range(5):
        await _txn(db, u, ing, "purchase", 200)
    keep = await _txn(db, u, ing, "purchase", 1)

    await purge_ledger(db, CUTOFF, batch_size=2)
    assert await _ids(db, u) == {keep.id}
    assert await purge_ledger(db, CUTOFF, batch_size=2) == 0


async def test_stats_counts_by_reason(db):
    u = await make_user(db, "ret_stats")
    ing = await make_ingredient(db, "ret_stats_ing")
    await _txn(db, u, ing, "purchase", 95)
    await _txn(db, u, ing, "purchase", 95)
    before = await purge_stats(db, CUTOFF)
    assert before["by_reason"].get("purchase", 0) >= 2
    assert before["to_delete"] == sum(before["by_reason"].values())


# ---------- ingredient_last_used ----------

async def _last_used(db, user, ing):
    return (await db.execute(
        select(IngredientLastUsed.last_used_at).where(
            IngredientLastUsed.user_id == user.id, IngredientLastUsed.ingredient_id == ing.id,
        )
    )).scalar_one_or_none()


async def test_purchase_and_consumption_touch_last_used(db):
    u = await make_user(db, "lu_paths")
    rice = await make_ingredient(db, "lu_rice")
    egg = await make_ingredient(db, "lu_egg")
    await create_inventory_item(db, u.id, InventoryItemCreate(
        ingredient_id=rice.id, input_amount=Decimal("500"), input_unit="g",
    ))
    assert await _last_used(db, u, rice) is not None

    e, _ = await _completed_meal(db, u, egg, 60)
    assert await _last_used(db, u, egg) is not None


async def test_shortfall_only_does_not_touch(db):
    """完成餐次时一点没扣到(没库存) → 没有扣减流水, 也不算用过。"""
    u = await make_user(db, "lu_short")
    ing = await make_ingredient(db, "lu_short_ing")
    v = await make_variant(db, (ing, 60))
    p = await make_plan(db, u)
    e = await make_entry(db, p, v, servings=1)
    await deduct_for_entry(db, u.id, e)
    assert await _last_used(db, u, ing) is None


async def test_restock_does_not_touch(db):
    u = await make_user(db, "lu_rev")
    ing = await make_ingredient(db, "lu_rev_ing")
    e, _ = await _completed_meal(db, u, ing, 60)
    await db.execute(                    # 把完成时记下的时间挪到 5 天前, 看撤销会不会改它
        update(IngredientLastUsed)
        .where(IngredientLastUsed.user_id == u.id)
        .values(last_used_at=ago(5))
    )
    await restock_for_entry(db, u.id, e)
    assert await _last_used(db, u, ing) == ago(5)


async def test_touch_never_moves_backwards(db):
    u = await make_user(db, "lu_greatest")
    ing = await make_ingredient(db, "lu_greatest_ing")
    await touch_last_used(db, u.id, [ing.id], at=ago(1))
    await touch_last_used(db, u.id, [ing.id], at=ago(10))
    assert await _last_used(db, u, ing) == ago(1)


async def test_last_used_survives_purge(api_client):
    """流水删光后, 久没用的食材仍排在没用过的前面(白米半年没买)。"""
    client, db, user = api_client
    rice = await make_ingredient(db, "lusv_rice", visibility="global")
    await make_ingredient(db, "lusv_newer", visibility="global")
    await _txn(db, user, rice, "purchase", 180)
    await touch_last_used(db, user.id, [rice.id], at=ago(180))
    await purge_ledger(db, CUTOFF)

    resp = await client.get("/ingredients", params={"name": "lusv", "sort": "recent"})
    assert [i["name"] for i in resp.json()] == ["lusv_rice", "lusv_newer"]


# ---------- 运维命令 ----------

async def test_ops_rejects_tiny_retention():
    assert ops.main(["--days", "7"]) == 2


async def test_ops_dry_run_prints_counts(capsys):
    assert await ops.run(apply=False, days=90) == 0
    out = capsys.readouterr().out
    assert "DRY-RUN" in out and "可删" in out


async def test_ops_script_registers_models_on_its_own():
    """线上是 `python -m app.ops.purge_inventory_ledger` 单独跑, 不经过 app.main:
    脚本自己 import 的模型要够 SQLAlchemy 解析流水表的外键。干净子进程验证。"""
    import os
    import subprocess
    import sys
    code = (
        "import app.ops.purge_inventory_ledger\n"
        "from app.core.database import Base\n"
        "from sqlalchemy.orm import configure_mappers\n"
        "configure_mappers()\n"
        "print([t.name for t in Base.metadata.sorted_tables])\n"
    )
    env = {**os.environ, "CLERK_ISSUER": os.environ.get("CLERK_ISSUER", "https://ci.placeholder.test")}
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, check=False,
    )
    assert out.returncode == 0, out.stderr
    assert "inventory_transactions" in out.stdout and "meal_plan_entries" in out.stdout
