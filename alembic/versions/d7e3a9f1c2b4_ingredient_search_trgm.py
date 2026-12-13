"""ingredients.search_text + pg_trgm GIN index (D-P6)

食材搜索从「前缀匹配 + EXISTS(jsonb_each_text)」整表扫描, 改为在生成列 search_text 上走
pg_trgm 三元组索引(包含匹配 + 拼写容错兜底)。只做加法, 不改任何已有列。

- CREATE EXTENSION pg_trgm(Neon 支持)
- IMMUTABLE 函数 ingredient_search_text(规范名, 译名 JSONB) → 小写、折叠空白、去重、换行拼接
- 生成列 search_text(STORED): 写入时数据库自动算, 应用不写
- GIN (search_text gin_trgm_ops)

函数定义写死在这里(已发布迁移必须可重放); tests/ingredients/test_search.py 核对它与
app/ingredients/models.py 的 SEARCH_TEXT_FUNCTION_SQL 一致。

回滚: downgrade 删索引、列、函数(search_text 可由本迁移重算, 不丢数据)。

Revision ID: d7e3a9f1c2b4
Revises: c2d8f4a61b93
Create Date: 2026-12-13 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'd7e3a9f1c2b4'
down_revision: str | None = 'c2d8f4a61b93'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEARCH_TEXT_FUNCTION_SQL = r"""
CREATE OR REPLACE FUNCTION ingredient_search_text(canonical text, i18n jsonb)
RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$
    SELECT string_agg(DISTINCT n, E'\n' ORDER BY n)
    FROM (
        SELECT regexp_replace(btrim(lower(v)), '\s+', ' ', 'g') COLLATE "C" AS n
        FROM (SELECT canonical AS v UNION ALL SELECT value FROM jsonb_each_text(i18n)) AS s
    ) AS t
    WHERE n <> ''
$$
"""


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute(SEARCH_TEXT_FUNCTION_SQL)
    op.add_column(
        "ingredients",
        sa.Column(
            "search_text", sa.Text(),
            sa.Computed("ingredient_search_text(name_normalized, name_i18n)", persisted=True),
            nullable=True,
        ),
    )
    op.create_index(
        "idx_ingredients_search_trgm", "ingredients", ["search_text"],
        unique=False, postgresql_using="gin",
        postgresql_ops={"search_text": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index("idx_ingredients_search_trgm", table_name="ingredients")
    op.drop_column("ingredients", "search_text")
    op.execute("DROP FUNCTION IF EXISTS ingredient_search_text(text, jsonb)")
    # pg_trgm 扩展保留: 删扩展需要更高权限, 且留着无害
