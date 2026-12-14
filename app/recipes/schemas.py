from datetime import datetime
from decimal import Decimal

from pydantic import AliasPath, BaseModel, ConfigDict, Field

# ---------- 入参(创建用,Create 后缀) ----------

class RecipeIngredientCreate(BaseModel):
    """配料入参:用户填'用户单位',克数由后端 D5 换算,不在入参里。"""
    ingredient_id: int
    input_amount: Decimal = Field(gt=0, le=100_000)   # 必须 > 0; 上限防列溢出
    input_unit: str = Field(min_length=1)      # 'g' 或该食材的 default_unit(service 校验)


class RecipeVariantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    purpose_tag: str = "default"
    extra_notes: str | None = None
    instructions: str = Field(min_length=1)
    cooking_time_minutes: int | None = Field(default=None, ge=0)
    difficulty: str | None = None
    servings: int = Field(default=1, ge=1, le=100)
    ingredients: list[RecipeIngredientCreate] = Field(min_length=1)  # 至少一条配料


class RecipeCreate(BaseModel):
    """一次性嵌套:建 Recipe 同时带第一个 Variant(含配料)。"""
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    cuisine: str | None = None
    variant: RecipeVariantCreate


# ---------- 出参(读取用,Read 后缀) ----------

class RecipeIngredientRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ingredient_id: int
    quantity_grams: Decimal       # 算好的克
    input_amount: Decimal         # 原始输入(D7 显示用)
    input_unit: str
    # 食材名随配料返回(前端不必再拉 /ingredients, 该列表有 100 条上限, 超出的会显示成 #id)
    ingredient_name: str | None = Field(
        default=None, validation_alias=AliasPath("ingredient", "name")
    )
    # I18N-3 译名(同样随配料返回)
    ingredient_name_i18n: dict[str, str] = Field(
        default_factory=dict, validation_alias=AliasPath("ingredient", "name_i18n")
    )
    # 营养来源(D-AI11): 'usda' / 'ai_estimate' / None —— 前端打「USDA / AI 估算」标签
    ingredient_nutrition_source: str | None = Field(
        default=None, validation_alias=AliasPath("ingredient", "nutrition_source")
    )


class RecipeVariantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    purpose_tag: str
    extra_notes: str | None
    instructions: str
    cooking_time_minutes: int | None
    difficulty: str | None
    servings: int
    # 营养缓存(D6 聚合产出,可能 NULL=不完整)
    total_calories: Decimal | None
    total_protein_g: Decimal | None
    total_carbs_g: Decimal | None
    total_fat_g: Decimal | None
    total_grams: Decimal | None
    nutrition_computed_at: datetime | None
    ingredients: list[RecipeIngredientRead]


class RecipeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str | None
    cuisine: str | None
    source: str
    visibility: str
    created_at: datetime
    variants: list[RecipeVariantRead]


# 列表页用精简版(不嵌套 variant/配料,避免列表查询拉一堆)
class RecipeListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    cuisine: str | None
    source: str
    # 第一个做法的 id: 排餐直接用它, 不必为每道菜再请求一次详情(原来 1 + N 个请求)
    default_variant_id: int | None = None

class MissingIngredient(BaseModel):
    id: int
    name: str
    name_i18n: dict[str, str] = Field(default_factory=dict)


class IngredientStatus(BaseModel):
    """反向推荐里, 某道菜的一样配料 + 库存判定的三态。"""
    id: int
    name: str
    name_i18n: dict[str, str] = Field(default_factory=dict)
    status: str   # 'have'(够) / 'partial'(不够) / 'missing'(没有)


class RecipeRecommendation(BaseModel):
    """反向推荐一项(功能B): 某菜谱的某做法, 完整食材清单(三态) + 缺料汇总。"""
    recipe_id: int
    recipe_name: str
    variant_id: int
    variant_name: str
    missing_count: int                            # partial + missing 数量
    ingredients: list[IngredientStatus]           # 完整食材清单(三态)
    missing_ingredients: list[MissingIngredient]  # 向后兼容: 仅完全没有的