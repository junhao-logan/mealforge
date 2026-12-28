# app/receipts/models.py
"""购物小票(I25): 一张小票 + 它的逐行商品。

小票是「花了多少钱」的账本(以后的每周花销、每顿饭成本、浪费金额都从这里算),
和库存是两回事: 非食物、折扣、费用行也记在这里, 但只有用户确认入库的食物行会建库存批次,
并用 inventory_item_id 连过去(批次单价 = 行金额 / 入库量, 算餐费时用)。
原图不保存(隐私 + 不用接对象存储), 识别出的文字在 ai_generation_logs 里留痕。
"""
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
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

RECEIPT_SOURCES = ("photo", "file", "manual")
LINE_KINDS = ("food", "non_food", "discount", "fee")


class Receipt(Base):
    __tablename__ = "receipts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
    )
    store_name: Mapped[str | None] = mapped_column(String(120))
    # 小票上的购买日期; 入库批次的 purchased_at 也用它
    purchased_at: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str | None] = mapped_column(String(3))      # ISO 4217, 如 USD
    subtotal: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    tax: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    total: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    # 'photo'(拍照)/ 'file'(上传图片或 PDF)/ 'manual'(手动记一笔); 以后加电子小票导入
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    # 识别这张小票的那次 AI 调用(手动记账为空); 删日志不删小票
    ai_log_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("ai_generation_logs.id", ondelete="SET NULL"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now(),
    )

    lines: Mapped[list[ReceiptLine]] = relationship(
        back_populates="receipt", cascade="all, delete-orphan",
        order_by="ReceiptLine.position", lazy="selectin",
    )

    __table_args__ = (
        # 「我的小票」列表 + 以后按周 / 月汇总花销
        Index("idx_receipts_user_purchased", "user_id", "purchased_at"),
        CheckConstraint(f"source IN {RECEIPT_SOURCES}", name="receipt_source_valid"),
    )


class ReceiptLine(Base):
    __tablename__ = "receipt_lines"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    receipt_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("receipts.id", ondelete="CASCADE"), nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)   # 小票上的顺序
    raw_text: Mapped[str] = mapped_column(String(200), nullable=False)
    # 'food' / 'non_food' / 'discount'(金额为负)/ 'fee'(押金、袋子费)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))   # 件数或称重重量
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    total_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    # 确认时对上的食材(食物行); 食材被删 → 置空, 账照样在
    ingredient_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("ingredients.id", ondelete="SET NULL"),
    )
    # 这一行建出的库存批次(没入库的行为空); 删批次不删账
    inventory_item_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("inventory_items.id", ondelete="SET NULL"),
    )
    # 识别时系统的预测快照(算准确率 / 画「越用越准」曲线用, 不参与任何业务逻辑):
    # {"ingredient_id", "candidate_ids"(前 3), "confidence", "source", "amount", "unit"}。
    # 和上面确认后的 ingredient_id / 入库量对比 = 第一候选命中率、前 3 命中率、手改比例。
    # 不加外键: 是历史快照, 食材删了也要保留当时猜的是什么。手动记账 / 非食物行为空。
    prediction: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    receipt: Mapped[Receipt] = relationship(back_populates="lines")

    __table_args__ = (
        Index("idx_receipt_lines_receipt", "receipt_id", "position"),
        # 批次 → 单价(以后算餐费): 从批次反查是哪张小票哪一行
        Index("idx_receipt_lines_inventory_item", "inventory_item_id"),
        CheckConstraint(f"kind IN {LINE_KINDS}", name="receipt_line_kind_valid"),
    )
