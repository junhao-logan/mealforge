from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class IngredientUnitRead(BaseModel):
    """一个可选单位(E1, D-E1)。amount_in_canonical = 1 个该单位等于多少规范单位量。
    kind: primary(食材自带展示单位)/ canonical(规范单位)/ fixed(斤、两等固定换算)/
          builtin(跟着食材走的自定义单位)/ custom(当前用户自己加的, 可删)。"""
    id: int | None = None
    unit: str
    amount_in_canonical: Decimal
    kind: Literal["primary", "canonical", "fixed", "builtin", "custom"]
    defined_by: str | None = None
    # defined_by='nutrition' 时用户当初填的营养, 编辑表单预填用(E4); 只给本人的单位
    entered_nutrition: dict | None = None
    deletable: bool = False


class UnitNutrition(BaseModel):
    """用户按「1 个该单位」填的营养(defined_by='nutrition')。热量必填 —— 靠它反推换算量。"""
    calories: Decimal = Field(gt=0, le=100000)
    protein: Decimal | None = Field(default=None, ge=0, le=100000)
    carbs: Decimal | None = Field(default=None, ge=0, le=100000)
    fat: Decimal | None = Field(default=None, ge=0, le=100000)


class IngredientUnitSize(BaseModel):
    """一个单位有多大(E1 / E4): 二选一 ——
    · amount_in_canonical: 直接填「1 碗 = 150 g」里的 150(规范单位量);
    · nutrition: 填「1 碗」的营养, 按热量反推换算量; 三大营养素对不上时 409,
      确认后带 accept_mismatch=true 再提交。
    直接用作「改单位大小」(PATCH, E4) 的请求体: 只改大小, 不改名字。"""
    amount_in_canonical: Decimal | None = Field(default=None, gt=0, le=Decimal("999999"))
    nutrition: UnitNutrition | None = None
    accept_mismatch: bool = False

    @model_validator(mode="after")
    def _exactly_one(self):
        if (self.amount_in_canonical is None) == (self.nutrition is None):
            raise ValueError("give exactly one of amount_in_canonical or nutrition")
        return self


class IngredientUnitCreate(IngredientUnitSize):
    """给食材加一个私人单位(E1) = 单位名 + 大小。"""
    unit: str = Field(min_length=1, max_length=20)

    @field_validator("unit")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("unit must not be blank")
        return v


class IngredientRename(BaseModel):
    """给自己的食材改名(I34)。lang = 界面语言: 改的是这个语言下看到的那个名字。"""
    name: str = Field(min_length=1, max_length=200)
    lang: str = Field(max_length=10, pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$")

    @field_validator("name", mode="before")
    @classmethod
    def _clean(cls, v):
        return " ".join(v.split()) if isinstance(v, str) else v


class IngredientNutritionUpdate(BaseModel):
    """改自己食材的营养(I30): 照包装填, 每 amount 个规范单位(克 / 毫升 / 块)含多少。
    热量必填; 其他没填 = 未知。"""
    amount: Decimal = Field(gt=0, le=Decimal("100000"))
    calories: Decimal = Field(ge=0, le=100000)
    protein: Decimal | None = Field(default=None, ge=0, le=100000)
    carbs: Decimal | None = Field(default=None, ge=0, le=100000)
    fat: Decimal | None = Field(default=None, ge=0, le=100000)


class IngredientRead(BaseModel):
    # from_attributes=True: 允许直接把 SQLAlchemy ORM 对象塞进来转换,
    # 不用手动 .dict() —— 跟 UserRead 一致
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    # 多语言名(I18N-3): {"en": ..., "zh": ...}; 用户 / AI 新建的为 {}。前端按界面语言挑, 没有用 name
    name_i18n: dict[str, str] = Field(default_factory=dict)
    category: str | None
    # 营养四宏量: 全 Optional, None 表示"该食材无此数据"(D2: 0 ≠ unknown)
    per_100g_calories: Decimal | None
    per_100g_protein: Decimal | None
    per_100g_carbs: Decimal | None
    per_100g_fat: Decimal | None
    # 单位元数据: 前端展示"1 个 / 1 杯"时要用
    default_unit: str
    grams_per_unit: Decimal
    # 可见性(I11): 'private'(自建, 仅自己可见) / 'global'(共享)
    # 前端可据此打"私人创建"标签
    visibility: str
    # 营养基准 (A2): 营养 = 每 nutrition_basis_amount 个 nutrition_basis_unit
    nutrition_basis_amount: Decimal
    nutrition_basis_unit: str
    # 该食材在库存/菜谱里可选的单位(后端算好, 前端直接用): 质量食材含克, 单位本位只有自己
    allowed_units: list[str]
    # 全部可选单位 + 换算(E1): 前端用来显示「2 碗 ≈ 110 g」、删自己加的单位
    unit_options: list[IngredientUnitRead] = Field(default_factory=list)
    # 营养来源(E2 / D-AI11): 'usda' / 'ai_estimate' / None(用户手填或未知), 前端以后可据此打标签
    nutrition_source: str | None = None


class IngredientCreate(BaseModel):
    """用户自建食材(I11): 服务端固定 source='user'、visibility='private'、
    created_by_user_id=当前用户; 这些不由客户端传。"""
    name: str = Field(min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=50)
    per_100g_calories: Decimal | None = Field(default=None, ge=0)
    per_100g_protein: Decimal | None = Field(default=None, ge=0)
    per_100g_carbs: Decimal | None = Field(default=None, ge=0)
    per_100g_fat: Decimal | None = Field(default=None, ge=0)
    default_unit: str = Field(default="g", max_length=20)
    grams_per_unit: Decimal = Field(default=Decimal("1.0"), gt=0)
    # 营养基准 (A2): 用户自建"单位本位"食材时, 营养按"每 N 个所选单位"填。
    # 默认 (100, 'g') = 传统每100克。前端"创建食物"弹窗据此提交。
    nutrition_basis_amount: Decimal = Field(default=Decimal("100"), gt=0)
    nutrition_basis_unit: str = Field(default="g", max_length=20)
    shelf_life_days: int | None = Field(default=None, ge=0)