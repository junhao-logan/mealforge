"""meal_plans: 每个用户最多一个默认计划(部分唯一索引, 技术债 #19)

并发首请求的「先查后建」可能建出两条 plan_type='default', 之后按单条取会报错。
加部分唯一索引 uq_meal_plans_user_default ON meal_plans(user_id) WHERE plan_type = 'default',
应用层改为 INSERT ... ON CONFLICT DO NOTHING 后再查。

前置核实: 2026-12-13 线上只读诊断(app/ops/check_hardening.py)显示没有重复, 可直接建。
线上只有几条 meal_plans, 普通 CREATE INDEX 的锁时间可忽略, 不用 CONCURRENTLY
(CONCURRENTLY 不能放在事务里, 会让迁移失去原子性)。

回滚: downgrade 删索引, 不丢数据。

Revision ID: a4c7e2b9d1f0
Revises: d7e3a9f1c2b4
Create Date: 2026-12-13 12:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'a4c7e2b9d1f0'
down_revision: str | None = 'd7e3a9f1c2b4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_meal_plans_user_default",
        "meal_plans",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("plan_type = 'default'"),
    )


def downgrade() -> None:
    op.drop_index("uq_meal_plans_user_default", table_name="meal_plans")
