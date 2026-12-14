"""ingredient_last_used: 每用户每食材最后使用时间(I23), 从库存流水回填

选食材「最近」排序(I20)原来聚合 inventory_transactions 的 MAX(occurred_at)。流水要按 90 天保留期
清理(I2), 清掉后久没用的食材会掉出「用过」组。新表把「最后使用时间」单独存一份, 入库 / 完成餐次时
同事务 upsert, 流水清理就不影响排序。

回填口径与 I20 一致: reason IN ('purchase', 'meal_consumption'), 撤销类不算。
线上流水只有几百行, 普通 INSERT ... SELECT 即可。

回滚: downgrade 删表。排序退回读流水需同时回滚代码。

Revision ID: d4f8a2c6e1b3
Revises: c9d3e5f7a1b2
Create Date: 2026-12-14 18:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = 'd4f8a2c6e1b3'
down_revision: str | None = 'c9d3e5f7a1b2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ingredient_last_used",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ingredient_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "last_used_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name=op.f("fk_ingredient_last_used_user_id_users"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["ingredient_id"], ["ingredients.id"],
            name=op.f("fk_ingredient_last_used_ingredient_id_ingredients"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "ingredient_id", name=op.f("pk_ingredient_last_used")),
    )
    op.create_index(
        "idx_ingredient_last_used_user_time",
        "ingredient_last_used",
        ["user_id", "last_used_at"],
    )
    op.execute(
        """
        INSERT INTO ingredient_last_used (user_id, ingredient_id, last_used_at)
        SELECT user_id, ingredient_id, MAX(occurred_at)
        FROM inventory_transactions
        WHERE reason IN ('purchase', 'meal_consumption')
        GROUP BY user_id, ingredient_id
        """
    )


def downgrade() -> None:
    op.drop_index("idx_ingredient_last_used_user_time", table_name="ingredient_last_used")
    op.drop_table("ingredient_last_used")
