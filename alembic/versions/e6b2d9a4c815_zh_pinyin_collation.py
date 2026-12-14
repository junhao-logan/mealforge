"""建 ICU 排序规则 zh_pinyin, 中文食材名按拼音排序(BACKLOG F9 / I18N-5)

自己建一个固定名字的 ICU collation, 不依赖系统预置的 "zh-x-icu":
Neon、本地、CI 的 postgres 都带 ICU, 但预置 collation 列表取决于 initdb 时的 ICU 版本,
自建的名字三处一致, 也能干净回滚。

只建 collation, 不建索引: 排序只在可见食材上做(量小), 不留索引也就不怕 ICU 升级后要重建。

回滚: downgrade 删掉 collation(代码回滚到不用它的版本前不要单独降级)。

Revision ID: e6b2d9a4c815
Revises: b8e1f4c2a7d3
Create Date: 2026-12-14 07:10:00.000000

"""
from collections.abc import Sequence

from alembic import op

revision: str = 'e6b2d9a4c815'
down_revision: str | None = 'b8e1f4c2a7d3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE COLLATION IF NOT EXISTS zh_pinyin (provider = icu, locale = 'zh')")


def downgrade() -> None:
    op.execute("DROP COLLATION IF EXISTS zh_pinyin")
