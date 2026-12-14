# app/inventory/models.py
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class InventoryItem(Base):
    """库存批次 —— 一食材可多行(不同批次/过期日)。FEFO 扣减按 expires_at 排序。"""
    __tablename__ = "inventory_items"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    # user_id UUID 对齐真实 users.id(identity shadow); 删用户带走库存
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    # 库存引用的食材不准删 → RESTRICT(保护库存不悬空)
    ingredient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ingredients.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # 克本位(I3): 计算唯一来源; 扣减/求和都用它
    quantity_grams: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    # D5=B 双表示: 用户原始输入(展示/还原用), 与 recipe_ingredients 一致
    input_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    input_unit: Mapped[str] = mapped_column(String(20), nullable=False)

    purchased_at: Mapped[date | None] = mapped_column(Date)
    # FEFO 排序键; NULL = 无过期日(排最后, 不提醒)
    expires_at: Mapped[date | None] = mapped_column(Date)
    # 存放位置: 'fridge'(冷藏) / 'freezer'(冷冻) / 'pantry'(常温)
    # 影响保质期语义(冷冻远长于冷藏)与找取; 可空, 不填不影响任何逻辑
    location: Mapped[str | None] = mapped_column(String(20))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        # 按食材取批次 + FEFO 排序的高频查询
        Index(
            "idx_inventory_items_user_ingredient_expires",
            "user_id", "ingredient_id", "expires_at",
        ),
        # 不变量: 库存恒非负(I1)。应用层 FEFO 的 min() 已保证, 这里在 DB 层固化兜底
        CheckConstraint("quantity_grams >= 0", name="qty_non_negative"),
    )


class InventoryTransaction(Base):
    """库存变动流水 —— append-only 审计日志(I2)。当前库存不靠它算; 保留 90 天(I23 清理任务)。"""
    __tablename__ = "inventory_transactions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    ingredient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ingredients.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # 关联具体批次; 批次被删/扣光后置空但流水留存 → SET NULL
    inventory_item_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("inventory_items.id", ondelete="SET NULL")
    )

    # +入库 / -扣减 (克本位)
    delta_grams: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    # purchase / meal_consumption / adjustment / waste
    reason: Mapped[str] = mapped_column(String(20), nullable=False)
    # 哪次完成餐次导致的扣减; entry 删了流水仍在 → SET NULL
    source_entry_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("meal_plan_entries.id", ondelete="SET NULL")
    )

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # DB 写入时间; 与 occurred_at 分开 → 事后补录时时间点回放才正确(D 系列决策)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index(
            "idx_inventory_transactions_user_ingredient_time",
            "user_id", "ingredient_id", "occurred_at",
        ),
        Index("idx_inventory_transactions_source_entry", "source_entry_id"),
        # 支撑按时间清理旧流水(90天保留策略)
        Index("idx_inventory_transactions_occurred", "occurred_at"),
    )

class IngredientLastUsed(Base):
    """每个用户每个食材最后一次「使用」的时间(I23, 即 I20 当时暂缓的选项 C)。

    「使用」= 入库(purchase) 或完成餐次扣减(meal_consumption), 与 I20 口径一致, 撤销不算。
    写流水的同一事务里 upsert(取较大值), 选食材弹窗的「最近」排序读这里。
    这样流水可以按保留期整段清理, 排序不受影响 —— 审计日志与派生读模型各管各的生命周期。
    """
    __tablename__ = "ingredient_last_used"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    ingredient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ingredients.id", ondelete="CASCADE"),
        primary_key=True,
    )
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        # 「最近」排序: WHERE user_id = ? ORDER BY last_used_at DESC
        Index("idx_ingredient_last_used_user_time", "user_id", "last_used_at"),
    )


class EntryBatchPick(Base):
    """餐次手选批次(A4): 用户指定某餐的某食材用哪几批, 按 position 顺序取够。

    手选 = 硬预留(持久化); 其余需求仍由读时模拟 FEFO 自动分配(I6 不落库)。
    · 取量不存: 按顺序从勾选批次取, 取够为止, 不够的部分再走自动分配
    · 餐次删 / 批次删 → CASCADE 一并删(批次没了, 这行自然回到自动分配)
    """
    __tablename__ = "entry_batch_picks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    entry_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("meal_plan_entries.id", ondelete="CASCADE"),
        nullable=False,
    )
    ingredient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ingredients.id", ondelete="CASCADE"),
        nullable=False,
    )
    inventory_item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("inventory_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)   # 勾选顺序, 0 起

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("entry_id", "inventory_item_id"),   # 同餐同批只选一次
        Index("idx_entry_batch_picks_entry", "entry_id"),
        Index("idx_entry_batch_picks_item", "inventory_item_id"),
    )
