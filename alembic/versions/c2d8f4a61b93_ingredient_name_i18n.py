"""ingredients.name_i18n: multilingual names (I18N-3)

加 name_i18n JSONB(默认 {}, CHECK 必须是对象), 按 usda_fdc_id 回填 15 个内置食材的中英名。
不改任何行的 name(规范名)。数据写死在这里: 已发布的迁移必须可重放, 不能读会变的 manifest;
tests/ingredients/test_name_i18n.py 核对它与 curated_ingredients.csv 一致。

回滚: downgrade 删列(译名可由本迁移重放得到, 不丢用户数据)。

Revision ID: c2d8f4a61b93
Revises: a4b7c2d9e813
Create Date: 2026-12-13 00:00:00.000000

"""
import json
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = 'c2d8f4a61b93'
down_revision: str | None = 'a4b7c2d9e813'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# usda_fdc_id → {语言码: 名字}
SEED_NAMES: dict[str, dict[str, str]] = {
    "2646170": {"en": "Chicken breast (raw)", "zh": "鸡胸肉（生）"},
    "2514744": {"en": "Ground beef 80/20 (raw)", "zh": "牛肉末 80/20（生）"},
    "171052": {"en": "Chicken thigh/leg meat (raw)", "zh": "鸡腿肉（生）"},
    "2512381": {"en": "White rice (raw)", "zh": "白米（生）"},
    "2346396": {"en": "Rolled oats", "zh": "燕麦片"},
    "171287": {"en": "Egg (raw)", "zh": "鸡蛋（生）"},
    "2259794": {"en": "Greek yogurt (plain whole milk)", "zh": "希腊酸奶（原味全脂）"},
    "322892": {"en": "Whole milk (3.25%)", "zh": "全脂牛奶（3.25%）"},
    "172475": {"en": "Tofu (firm)", "zh": "老豆腐"},
    "321900": {"en": "Broccoli (raw)", "zh": "西兰花（生）"},
    "2346401": {"en": "Russet potato (raw)", "zh": "土豆（生）"},
    "170000": {"en": "Onion (raw)", "zh": "洋葱（生）"},
    "170393": {"en": "Carrot (raw)", "zh": "胡萝卜（生）"},
    "168462": {"en": "Spinach (raw)", "zh": "菠菜（生）"},
    "325871": {"en": "White bread (commercial)", "zh": "白面包（市售）"},
}


def upgrade() -> None:
    op.add_column(
        "ingredients",
        sa.Column(
            "name_i18n", postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"), nullable=False,
        ),
    )
    op.create_check_constraint(
        "name_i18n_object",          # naming_convention 加前缀 → ck_ingredients_name_i18n_object
        "ingredients",
        "jsonb_typeof(name_i18n) = 'object'",
    )
    stmt = sa.text(
        "UPDATE ingredients SET name_i18n = CAST(:names AS jsonb) WHERE usda_fdc_id = :fdc_id"
    )
    for fdc_id, names in SEED_NAMES.items():
        op.execute(stmt.bindparams(fdc_id=fdc_id, names=json.dumps(names, ensure_ascii=False)))


def downgrade() -> None:
    # op.f: 已是最终名, 不让 naming_convention 再加一次前缀
    op.drop_constraint(op.f("ck_ingredients_name_i18n_object"), "ingredients", type_="check")
    op.drop_column("ingredients", "name_i18n")
