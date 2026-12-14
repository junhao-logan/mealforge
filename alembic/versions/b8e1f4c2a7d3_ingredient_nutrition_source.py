"""ingredients: 记录营养数据来源(BACKLOG E2 / D-AI11)

加两列(都可空, 只加列 + 回填, 不锁表重写):
- nutrition_source: 'usda'(USDA 数据)/ 'ai_estimate'(AI 估算)/ NULL(用户手填或未知)
- nutrition_ref_fdc_id: 营养取自哪条 USDA 记录(FDC 编号)。与 usda_fdc_id 不同:
  usda_fdc_id 是内置种子的唯一键; 私有食材引用同一条 USDA 记录时不能占用它。

回填: 内置 USDA 种子 → 'usda'(ref = 自己的 fdc 编号); 已有 AI 新建食材 → 'ai_estimate'。

回滚: downgrade 删两列, 不影响其他数据。

Revision ID: b8e1f4c2a7d3
Revises: a4c7e2b9d1f0
Create Date: 2026-12-14 03:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'b8e1f4c2a7d3'
down_revision: str | None = 'a4c7e2b9d1f0'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ingredients", sa.Column("nutrition_source", sa.String(20), nullable=True))
    op.add_column("ingredients", sa.Column("nutrition_ref_fdc_id", sa.String(20), nullable=True))
    op.execute(
        "UPDATE ingredients SET nutrition_source = 'usda', nutrition_ref_fdc_id = usda_fdc_id "
        "WHERE usda_fdc_id IS NOT NULL"
    )
    op.execute(
        "UPDATE ingredients SET nutrition_source = 'ai_estimate' "
        "WHERE source = 'ai_generated' AND nutrition_source IS NULL"
    )


def downgrade() -> None:
    op.drop_column("ingredients", "nutrition_ref_fdc_id")
    op.drop_column("ingredients", "nutrition_source")
