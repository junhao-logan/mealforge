"""库存流水保留期清理(I2 / I23)。

当前库存以 inventory_items 为真相源, 不靠流水求和, 所以旧流水可以删(I2 原设计)。
两条规则:
· 没挂餐次的流水(入库 purchase 等): occurred_at 早于截止时间就删。
· 挂了餐次的(meal_consumption / meal_reversal / reversal_lost): **按整餐删** ——
  这一餐的所有流水都早于截止时间才一起删, 有一条还在保留期内就整组保留。
  撤销完成按 source_entry_id 求净额回补(restock_for_entry), 只删一半会算错净额
  (先扣后退的两条删掉一条, 再完成再撤销时就不退库存了)。
整组删光后再撤销这一餐: 没有流水 → 只改回未完成、不退库存。三个月前的食材早已不在, 不退是对的。

「最近使用」排序读 ingredient_last_used(I23), 不受清理影响;
E3 显示单位读 inventory_items, 也不受影响。
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.inventory.models import InventoryTransaction

DEFAULT_BATCH_SIZE = 5000


def cutoff_for(retention_days: int, now: datetime | None = None) -> datetime:
    return (now or datetime.now(UTC)) - timedelta(days=retention_days)


def _purgeable(cutoff: datetime):
    """可删的条件: 早于截止时间, 且(不挂餐次, 或同一餐没有保留期内的流水)。"""
    t = InventoryTransaction
    newer = aliased(InventoryTransaction)
    entry_has_recent = exists().where(
        newer.source_entry_id == t.source_entry_id,
        newer.occurred_at >= cutoff,
    )
    return and_(
        t.occurred_at < cutoff,
        or_(t.source_entry_id.is_(None), ~entry_has_recent),
    )


async def purge_stats(db: AsyncSession, cutoff: datetime) -> dict:
    """dry-run 用: 会删多少(按 reason), 以及因整餐规则暂留的旧流水条数。"""
    t = InventoryTransaction
    by_reason = dict((await db.execute(
        select(t.reason, func.count()).where(_purgeable(cutoff)).group_by(t.reason)
    )).all())
    old_total = (await db.execute(
        select(func.count()).where(t.occurred_at < cutoff)
    )).scalar_one()
    total = (await db.execute(select(func.count()).select_from(t))).scalar_one()
    oldest = (await db.execute(select(func.min(t.occurred_at)))).scalar_one()
    to_delete = sum(by_reason.values())
    return {
        "total": total,
        "to_delete": to_delete,
        "by_reason": by_reason,
        "held_by_entry": old_total - to_delete,
        "oldest": oldest,
    }


async def purge_ledger(
    db: AsyncSession, cutoff: datetime, *, batch_size: int = DEFAULT_BATCH_SIZE,
) -> int:
    """分批删除可删的流水, 每批单独提交(锁时间短, 中途失败已删的不回滚, 下次接着删)。
    返回删除总条数。条件每批重新计算, 可重复跑(幂等)。"""
    t = InventoryTransaction
    deleted = 0
    while True:
        ids = select(t.id).where(_purgeable(cutoff)).order_by(t.id).limit(batch_size)
        n = (await db.execute(
            delete(t).where(t.id.in_(ids.scalar_subquery()))
            .execution_options(synchronize_session=False)
        )).rowcount
        await db.commit()
        deleted += n
        if n < batch_size:
            return deleted
