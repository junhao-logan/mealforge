# app/ingredients/models.py
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DDL,
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    event,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

# 搜索文本(D-P6): 规范名 + 所有译名, 各自 lower + 折叠空白(同 normalize_name), 去重后用换行拼接。
# 换行当分隔符: 用户输入经 normalize_name 不可能含换行 → 搜索词不会跨两个名字拼出假匹配;
# 而 '\n' || search_text 里「\n词」= 某个名字以该词开头(排序用)。
# IMMUTABLE 才能用于生成列; 内容只依赖入参, 名副其实。
# ⚠️ 与迁移 d7e3a9f1c2b4 里的定义必须一致(tests/ingredients/test_search.py 核对)。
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


class Ingredient(Base):
    __tablename__ = "ingredients"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    name_normalized: Mapped[str] = mapped_column(String(200), nullable=False)
    # 多语言名(I18N-3): {"en": "Chicken breast (raw)", "zh": "鸡胸肉（生）"}。
    # name 仍是规范名(唯一必填); 用户新建的食材这里是 {};
    # AI 新建的食材(F10)有 AI 给的中英名, 至少有 {生成语言: name}。
    # 显示时前端按界面语言挑, 没有就用 name。
    # JSONB 而非 name_zh 列: 加语言不改表; 搜索 / 排序 / AI 都能用上(前端字典做不到)。
    name_i18n: Mapped[dict[str, str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict
    )
    # 搜索用(D-P6): 数据库在写入时按 SEARCH_TEXT_FUNCTION_SQL 自动生成并存储, 应用永远不写它。
    # 存成列而非表达式索引: 短词(如两个汉字)凑不出完整三元组, 索引只能逐行复查;
    # 表达式索引每复查一行都要重新展开 JSONB(原型 554 ms), 存好的列只是一次字符串比较(约 1 ms)。
    search_text: Mapped[str | None] = mapped_column(
        Text, Computed("ingredient_search_text(name_normalized, name_i18n)", persisted=True)
    )
    category: Mapped[str | None] = mapped_column(String(50))

    # 营养 (per 100g) —— 全部 nullable: 0 ≠ unknown (D2)
    # energy: seed 按 1008→2048→2047 取值,单位锁 kcal
    per_100g_calories: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    per_100g_protein: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    per_100g_carbs: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    per_100g_fat: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))

    # UI 单位元数据 (D4: 单 default_unit + grams_per_unit,多单位走 Phase 2)
    default_unit: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'g'")
    )
    grams_per_unit: Mapped[Decimal] = mapped_column(
        Numeric(7, 2), nullable=False, server_default=text("1.0")
    )

    # 营养基准 (A2 单位本位): 上面 4 个营养字段表示"每 nutrition_basis_amount 个
    # nutrition_basis_unit 的营养"。nutrition_basis_unit 即该食材的【规范单位】——
    # 库存量 / 配方量 / 扣减都以它衡量。
    #   · 库存/USDA/系统食材 = (100, 'g'): 与旧 per-100g 语义完全一致, 无行为变化。
    #   · 用户自建"单位本位"食材 = 如 (1, '块'): 营养按"每 1 块"记, 数量也以"块"计, 不换算克。
    # 命名说明: quantity_grams / per_100g_* 沿用旧列名, 语义已泛化为"规范单位下的量/每基准营养";
    #   克是质量食材的规范单位, 故旧名对绝大多数食材仍准确(A2 取舍: 诚实营养基准 + 低迁移风险)。
    nutrition_basis_amount: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, server_default=text("100")
    )
    nutrition_basis_unit: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'g'")
    )

    shelf_life_days: Mapped[int | None] = mapped_column(Integer)

    # 来源 (D1/D3)
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'user'")
    )  # 'usda' / 'system' / 'user'
    usda_fdc_id: Mapped[str | None] = mapped_column(String(20))  # seed upsert key
    # 营养来源(E2 / D-AI11): 'usda' / 'ai_estimate' / None(用户手填或未知)。与 source 正交:
    # source = 谁建的, nutrition_source = 营养数字从哪来(AI 新建的食材也可能用 USDA 数据)
    nutrition_source: Mapped[str | None] = mapped_column(String(20))
    # 营养取自哪条 USDA 记录; 私有食材不能占用 usda_fdc_id(那是内置种子的唯一键)
    nutrition_ref_fdc_id: Mapped[str | None] = mapped_column(String(20))
    # 归属(I11): UUID FK->users, 删用户置空不销毁食材(SET NULL)。usda/system 为 NULL
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # 可见性(I11): 'private'(默认) / 'global'。与 source 正交(source=哪来的, visibility=谁能看)
    visibility: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'private'")
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    @property
    def unit_options(self) -> list[dict]:
        """该食材对【当前用户】可选的全部单位及换算(E1, D-E1), 顺序即前端下拉顺序。

        每项 {id, unit, amount_in_canonical, kind, defined_by, deletable};
        来源见 app/ingredients/units.py。
        自定义单位(ingredient_units 表)要先由 attach_custom_units 挂到实例上, 没挂就只有内置的几种。
        """
        from app.ingredients.units import options_for  # 避免循环 import
        return options_for(self)

    @property
    def allowed_units(self) -> list[str]:
        """该食材在库存/菜谱里可选的单位名(unit_options 的单位列)。
        · 质量食材(规范单位 g/ml): [展示单位(如 piece), 规范单位, 固定换算(kg/斤/两…), 自定义单位]
        · 单位本位食材(规范单位为 块/个 等): [规范单位, 自定义单位]
          —— 没自定义过就只有它自己, 不给克。
        兜底: 未从 DB 刷新时 nutrition_basis_unit 可能为 None, 视为 'g'。
        """
        return [o["unit"] for o in self.unit_options]

    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(name_i18n) = 'object'", name="name_i18n_object"
        ),
        Index("idx_ingredients_name_normalized", "name_normalized"),
        # 包含匹配 / 拼写容错(D-P6): pg_trgm 三元组 GIN 索引
        Index(
            "idx_ingredients_search_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
        Index("idx_ingredients_category", "category"),
        Index("idx_ingredients_source", "source"),
        Index("idx_ingredients_created_by", "created_by_user_id"),
        Index(
            "idx_ingredients_usda_fdc_id",
            "usda_fdc_id",
            unique=True,
            postgresql_where=text("usda_fdc_id IS NOT NULL"),
        ),
    )


# create_all(测试 / CI)建表前先备好扩展和函数, 与迁移建出的结构一致
event.listen(
    Ingredient.__table__, "before_create",
    DDL("CREATE EXTENSION IF NOT EXISTS pg_trgm").execute_if(dialect="postgresql"),
)
event.listen(
    Ingredient.__table__, "before_create",
    DDL(SEARCH_TEXT_FUNCTION_SQL).execute_if(dialect="postgresql"),
)
event.listen(
    Ingredient.__table__, "before_create",
    # 中文拼音排序用的 ICU 排序规则(I18N-5), 与迁移 e6b2d9a4c815 同一条语句
    DDL("CREATE COLLATION IF NOT EXISTS zh_pinyin (provider = icu, locale = 'zh')")
    .execute_if(dialect="postgresql"),
)


class IngredientUnit(Base):
    """食材的自定义单位(E1, D-E1): 「1 碗 = 150 g」这样的换算系数, 不存第二套营养。

    · created_by_user_id 为空 = 跟着食材走的内置单位(谁能看到食材谁就能用); 非空 = 某用户的私人单位,
      可以挂在内置(global)食材上, 只有本人看得到 —— 所以用表而不是食材上的 JSONB 列。
    · 存储一律是规范单位量(库存 / 配方 / 采购), 单位只在输入那一刻换算(resolve_quantity);
      删掉或重建单位不影响历史数据(D5 快照)。
    · 食材自带的展示单位(default_unit + grams_per_unit, D4)和固定换算(kg / 斤 / 两…)
      不进这张表, 见 units.py。
    """
    __tablename__ = "ingredient_units"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ingredient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ingredients.id", ondelete="CASCADE"), nullable=False
    )
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    # 1 个该单位 = 多少规范单位量(如 碗 → 150 表示 1 碗 = 150 g; 片 → 0.25 表示 1 片 = 0.25 块)
    amount_in_canonical: Mapped[Decimal] = mapped_column(Numeric(14, 6), nullable=False)
    # 用户怎么定义的: 'amount'(直接填换算量)/ 'nutrition'(填这一单位的营养, 按热量反推换算量)
    defined_by: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'amount'")
    )
    # defined_by='nutrition' 时用户原样填的营养 {calories, protein, carbs, fat}(展示 / 以后核对用)
    entered_nutrition: Mapped[dict | None] = mapped_column(JSONB)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("amount_in_canonical > 0", name="ingredient_unit_amount_positive"),
        CheckConstraint(
            "defined_by IN ('amount', 'nutrition')", name="ingredient_unit_defined_by"
        ),
        # 同一食材同名单位: 内置的唯一; 每个用户自己的唯一(私人单位与内置同名由接口拦, 不靠约束)
        Index(
            "uq_ingredient_units_builtin", "ingredient_id", "unit", unique=True,
            postgresql_where=text("created_by_user_id IS NULL"),
        ),
        Index(
            "uq_ingredient_units_user", "ingredient_id", "created_by_user_id", "unit",
            unique=True, postgresql_where=text("created_by_user_id IS NOT NULL"),
        ),
    )
