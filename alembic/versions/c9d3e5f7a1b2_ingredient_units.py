"""ingredient_units: 食材多单位(BACKLOG E1 / D-E1)

新表, 每行 = 一个食材的一个额外单位 + 换算系数(1 个该单位 = 多少规范单位量), 不存第二套营养。
- created_by_user_id 为空 = 跟着食材走的内置单位; 非空 = 某用户的私人单位(可挂在内置食材上)。
- defined_by: 'amount'(直接填换算量)/ 'nutrition'(填这一单位的营养, 按热量反推), 后者原样留 entered_nutrition。
- 唯一: 内置单位按 (食材, 单位) 唯一; 私人单位按 (食材, 用户, 单位) 唯一 —— 两个部分唯一索引,
  不依赖 PG15 的 NULLS NOT DISTINCT。

不回填: 食材自带的展示单位(default_unit + grams_per_unit, D4)继续从原列读, 种子脚本照旧更新它,
避免同一个系数存两份; 固定换算(kg / 斤 / 两…)写在代码里。所以这条迁移只建空表, 不动已有数据。

回滚: downgrade 删表(用户加的单位会丢, 但库存 / 配方存的是规范单位量, 不受影响)。

Revision ID: c9d3e5f7a1b2
Revises: e6b2d9a4c815
Create Date: 2026-12-14 08:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = 'c9d3e5f7a1b2'
down_revision: str | None = 'e6b2d9a4c815'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ingredient_units",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("ingredient_id", sa.BigInteger(), nullable=False),
        sa.Column("unit", sa.String(20), nullable=False),
        sa.Column("amount_in_canonical", sa.Numeric(14, 6), nullable=False),
        sa.Column("defined_by", sa.String(20), nullable=False, server_default=sa.text("'amount'")),
        sa.Column("entered_nutrition", postgresql.JSONB(), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "amount_in_canonical > 0",
            name=op.f("ck_ingredient_units_ingredient_unit_amount_positive"),
        ),
        sa.CheckConstraint(
            "defined_by IN ('amount', 'nutrition')",
            name=op.f("ck_ingredient_units_ingredient_unit_defined_by"),
        ),
        sa.ForeignKeyConstraint(
            ["ingredient_id"], ["ingredients.id"],
            name=op.f("fk_ingredient_units_ingredient_id_ingredients"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"],
            name=op.f("fk_ingredient_units_created_by_user_id_users"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingredient_units")),
    )
    op.create_index(
        "uq_ingredient_units_builtin", "ingredient_units", ["ingredient_id", "unit"],
        unique=True, postgresql_where=sa.text("created_by_user_id IS NULL"),
    )
    op.create_index(
        "uq_ingredient_units_user", "ingredient_units",
        ["ingredient_id", "created_by_user_id", "unit"],
        unique=True, postgresql_where=sa.text("created_by_user_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_ingredient_units_user", table_name="ingredient_units")
    op.drop_index("uq_ingredient_units_builtin", table_name="ingredient_units")
    op.drop_table("ingredient_units")
