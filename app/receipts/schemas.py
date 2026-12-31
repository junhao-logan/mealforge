# app/receipts/schemas.py
"""小票导入(I25)的请求 / 响应结构。

两步走, 和 AI 周计划一样「草稿 → 确认」:
  1. POST /receipts/parse  上传图片 / PDF → ReceiptDraft(不落库, 只记一条 AI 日志)
  2. POST /receipts        用户改完 → ReceiptCreate: 存小票 + 勾选的食物行入库(同一事务)
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.ingredients.schemas import IngredientRead

LineKind = Literal["food", "non_food", "discount", "fee"]
Location = Literal["fridge", "freezer", "pantry"]
# 匹配把握(前端按它分档显示): high = 名字完全对上, 直接选好; medium = AI 从清单里挑的 /
# 名字包含, 预选但标出来; low = 只是拼写相近, 要用户点选; none = 没找到, 建新食物或搜索
Confidence = Literal["high", "medium", "low", "none"]

MONEY_MAX = Decimal("99999999")      # Numeric(10, 2)
MAX_LINES = 100


class Per100g(BaseModel):
    calories: Decimal | None = Field(default=None, ge=0, le=900)
    protein: Decimal | None = Field(default=None, ge=0, le=100)
    carbs: Decimal | None = Field(default=None, ge=0, le=100)
    fat: Decimal | None = Field(default=None, ge=0, le=100)


class NewIngredientDraft(BaseModel):
    """清单外的食物: 确认时走 AI 新食材那条路建(先查重, 再 USDA, 最后用 AI 估的营养)。
    品牌商品(I28): 带 fdc_id = USDA 品牌库(Branded Foods)里对上的那条记录, per100g 是包装营养表
    换算的每 100 g; 确认时按 fdc_id 查重(之前建过同一商品就复用), 否则建成 nutrition_source=
    'usda_branded' 的食材, 不再按名字查重、不再查通用库。"""
    name: str = Field(min_length=1, max_length=200)
    names: dict[str, str] = Field(default_factory=dict)      # {"en": ..., "zh": ...}
    per100g: Per100g | None = None
    fdc_id: str | None = Field(default=None, max_length=20, pattern=r"^[0-9]+$")
    brand: str | None = Field(default=None, max_length=100)
    package_grams: Decimal | None = Field(default=None, gt=0, le=100_000)   # 整包净重(克)
    # 整包的单位词: 盒(固体) / 瓶(液体) / 包(连包里的一小包, 此时 package_grams 是一小包的);
    # 确认时设成新食物的展示单位, 1 个 = package_grams
    package_unit: Literal["盒", "瓶", "包"] | None = None
    # 扫描时在 USDA 通用库对上的记录(「Mushrooms, white, raw」), 核对页显示用;
    # 此时 per100g 就是它的营养。确认时按同一规则重查(有缓存), 不信前端带回来的这个字段
    usda_description: str | None = Field(default=None, max_length=300)
    package_estimated: bool = False          # 整包净重是 AI 按常见规格估的(品牌库没写)
    # 用户在核对页照包装填的营养(I29): per100g 就是它, 不再查 USDA、不用 AI 估的
    manual_nutrition: bool = False
    # 用户只改了名字: 改名前的英文名, 确认时仍按它查 USDA, 和核对页显示的营养一致
    usda_name: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _manual_needs_calories(self):
        if self.manual_nutrition and (self.per100g is None or self.per100g.calories is None):
            raise ValueError("manual_nutrition requires per100g.calories")
        return self


class ProductSearch(BaseModel):
    """搜商品的结果(I32): 每一项都能直接当「建成新食物」的草稿用。"""
    items: list[NewIngredientDraft]


class LinePrediction(BaseModel):
    """识别时系统猜的答案(I25): 草稿里给出, 确认时前端原样带回, 存进 receipt_lines.prediction。
    只用来算准确率, 不影响入库。source: ai = 模型从清单里挑的; search = 按名字搜到的;
    branded = USDA 品牌库对上的商品(I28, 这时 ingredient_id 为空, fdc_id 是那条记录)。
    以后加 alias(个人记忆)/ pinned(管理员)/ shared(共享)/ vector(向量)。"""
    ingredient_id: int | None = None
    candidate_ids: list[int] = Field(default_factory=list, max_length=3)
    confidence: Confidence = "none"
    source: Literal["ai", "search", "branded"] | None = None
    fdc_id: str | None = Field(default=None, max_length=20)
    amount: Decimal | None = Field(default=None, ge=0, le=100_000)
    unit: str | None = Field(default=None, max_length=20)


# ── 1. 识别结果(草稿) ──

class DraftLine(BaseModel):
    raw_text: str
    kind: LineKind
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    total_price: Decimal | None = None
    # 食物行才有下面这些
    names: dict[str, str] = Field(default_factory=dict)
    confidence: Confidence = "none"
    ingredient_id: int | None = None          # 预选的食材(= candidates[0])
    brand: str | None = None  # 认出来的牌子, 核对页搜商品时带上(I32)
    vague: bool = False       # 小票只写了大类(「SPICE」): 默认不入库, 请用户选是哪一种(I32)
    candidates: list[IngredientRead] = Field(default_factory=list)   # 最多 3 个, 最像的在前
    amount: Decimal | None = None             # 预填的入库量(按 unit); None = 要用户填
    unit: str | None = None
    new_ingredient: NewIngredientDraft | None = None   # 没对上时「建成新食物」用
    location: Location | None = None
    amount_estimated: bool = False            # 量是按常见包装规格估的(I26), 前端标「估算」
    expires_at: date | None = None            # 购买日 + AI 估的天数
    expires_estimated: bool = False           # 前端标「估算」
    prediction: LinePrediction | None = None  # 食物行才有; 确认时原样带回


class ReceiptDraft(BaseModel):
    store_name: str | None = None
    purchased_at: date | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    lines: list[DraftLine]
    # 对账: 各行金额 + 税 应等于合计; 对不上时前端提示检查(也是识别准确率的一个指标)
    lines_total: Decimal | None = None
    reconciled: bool | None = None            # None = 小票上没读出合计, 没法对
    # 件数核对(I26): 小票印了「Items Sold N」时, 商品行数要对上; None = 没印, 没法对
    items_sold: int | None = None
    items_match: bool | None = None
    model: str | None = None                  # 最终用的哪个模型(主模型 / 兜底模型)
    ai_log_id: int


# ── 2. 确认入库 ──

class StockIn(BaseModel):
    """这一行要入库: 已有食材给 ingredient_id, 新食物给 new_ingredient(二选一)。"""
    ingredient_id: int | None = None
    new_ingredient: NewIngredientDraft | None = None
    input_amount: Decimal = Field(gt=0, le=100_000)
    input_unit: str = Field(min_length=1, max_length=20)
    expires_at: date | None = None
    location: Location | None = None

    @model_validator(mode="after")
    def _exactly_one_source(self) -> StockIn:
        if (self.ingredient_id is None) == (self.new_ingredient is None):
            raise ValueError("give exactly one of ingredient_id / new_ingredient")
        return self


class ReceiptLineCreate(BaseModel):
    raw_text: str = Field(min_length=1, max_length=200)
    kind: LineKind
    quantity: Decimal | None = Field(default=None, ge=0, le=99999)
    unit_price: Decimal | None = Field(default=None, ge=-MONEY_MAX, le=MONEY_MAX)
    total_price: Decimal | None = Field(default=None, ge=-MONEY_MAX, le=MONEY_MAX)
    stock_in: StockIn | None = None           # None = 只记账不入库
    prediction: LinePrediction | None = None  # 草稿里的预测, 原样带回(手动记账不填)

    @model_validator(mode="after")
    def _only_food_stocks(self) -> ReceiptLineCreate:
        if self.stock_in is not None and self.kind != "food":
            raise ValueError("only food lines can be stocked")
        return self


class ReceiptCreate(BaseModel):
    store_name: str | None = Field(default=None, max_length=120)
    purchased_at: date | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    subtotal: Decimal | None = Field(default=None, ge=-MONEY_MAX, le=MONEY_MAX)
    tax: Decimal | None = Field(default=None, ge=-MONEY_MAX, le=MONEY_MAX)
    total: Decimal | None = Field(default=None, ge=-MONEY_MAX, le=MONEY_MAX)
    source: Literal["photo", "file", "manual"] = "photo"
    ai_log_id: int | None = None
    lines: list[ReceiptLineCreate] = Field(default_factory=list, max_length=MAX_LINES)


class ReceiptLineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int
    raw_text: str
    kind: str
    quantity: Decimal | None
    unit_price: Decimal | None
    total_price: Decimal | None
    ingredient_id: int | None
    inventory_item_id: int | None
    prediction: dict | None = None


class ReceiptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    store_name: str | None
    purchased_at: date | None
    currency: str | None
    subtotal: Decimal | None
    tax: Decimal | None
    total: Decimal | None
    source: str
    created_at: datetime
    lines: list[ReceiptLineRead]
