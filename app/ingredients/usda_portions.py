# app/ingredients/usda_portions.py
"""USDA 份量 → 内置单位(BACKLOG E6, 修订 10)。

USDA FoodData Central 的 foodPortions 记录「1 large egg = 50 g」「1 cup, chopped = 160 g」这类份量。
这里把它们写成 ingredient_units 里的内置单位(created_by_user_id 为空, 谁看得见食材谁就能用)。

只收白名单里的单位词, 不存 USDA 原文:
  原文「slice, large (1/4" thick)」又长又只有英文, 中文界面翻不了; 白名单里的词前端都有中英文案
  (lib/units.js)。代价是覆盖面小一些 —— 「package (10 oz)」「stalk」这类直接跳过。

解析(两种数据来源格式不同):
  · Foundation: measureUnit.name = cup / tablespoon …, modifier = 「chopped」之类的修饰语。
  · SR Legacy: measureUnit.name = undetermined, 单位词在 modifier 开头(「large」「cup, chopped」)。
  份量按「每 1 个单位」折算(0.5 cup = 80 g → cup = 160 g)。同一个单位词有多条时,
  优先没有修饰语的那条(「large」胜过「large (2" dia)」), 再按 USDA 自己的顺序(sequenceNumber)。

只给规范单位是 g 的食材导(gramWeight 是克; ml 食材 1 g ≠ 1 ml)。
已有同名单位(展示单位 / 规范单位 / 斤两等固定换算 / 已有内置单位)的跳过, 不覆盖。
用户自己加过同名的私人单位时, 私人的优先(units.build_unit_options), 不会被导入的盖掉。
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from sqlalchemy.ext.asyncio import AsyncSession

from app.ingredients.units import attach_custom_units, canonical_unit, options_for

# USDA 的单位词 → 本项目的单位值(与前端 lib/units.js 的 EN/ZH 文案一致)
PORTION_UNITS: dict[str, str] = {
    "cup": "cup", "cups": "cup",
    "tablespoon": "tbsp", "tablespoons": "tbsp", "tbsp": "tbsp",
    "teaspoon": "tsp", "teaspoons": "tsp", "tsp": "tsp",
    "slice": "slice", "slices": "slice",
    "large": "large", "medium": "medium", "small": "small",
}

# 测出来的单位词(measureUnit.name)里这两个不是单位, 要去 modifier 里找
_NOT_A_UNIT = {"", "undetermined", "racc"}
_HEAD = re.compile(r"^([a-z]+)\s*[,(]?\s*(.*)$")


@dataclass
class PortionParse:
    """一条 USDA 记录的解析结果。
    units: 单位值 → 1 个该单位多少克; skipped: 没认出来的原文(给报告看)。"""
    units: dict[str, Decimal] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)


def _num(v) -> Decimal | None:
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return d if d.is_finite() else None


def _describe(p: dict) -> str:
    mu = ((p.get("measureUnit") or {}).get("name") or "").strip()
    parts = [
        str(p.get("amount") or p.get("value") or ""),
        mu if mu.lower() not in _NOT_A_UNIT else "",
        (p.get("modifier") or "").strip(),
    ]
    return " ".join(x for x in parts if x) + f" = {p.get('gramWeight')} g"


def _unit_and_rest(p: dict) -> tuple[str | None, str]:
    """→ (单位值 或 None, 修饰语)。"""
    mu = ((p.get("measureUnit") or {}).get("name") or "").strip().lower()
    mod = (p.get("modifier") or "").strip().lower()
    if mu not in _NOT_A_UNIT:
        return PORTION_UNITS.get(mu), mod
    m = _HEAD.match(mod)
    if not m:
        return None, mod
    return PORTION_UNITS.get(m.group(1)), m.group(2).strip(" ,")


def parse_portions(food: dict) -> PortionParse:
    """从 /v1/foods 返回的一条食物里取白名单单位 → 每 1 个多少克。"""
    out = PortionParse()
    best: dict[str, tuple[tuple, Decimal]] = {}
    for i, p in enumerate(food.get("foodPortions") or []):
        if not isinstance(p, dict):
            continue
        unit, rest = _unit_and_rest(p)
        grams = _num(p.get("gramWeight"))
        amount = _num(p.get("amount") if p.get("amount") is not None else p.get("value", 1))
        if unit is None or grams is None or grams <= 0 or amount is None or amount <= 0:
            out.skipped.append(_describe(p))
            continue
        seq = _num(p.get("sequenceNumber"))
        rank = (rest != "", seq if seq is not None else Decimal(10**6), i)
        if unit not in best or rank < best[unit][0]:
            best[unit] = (rank, round(grams / amount, 6))
    out.units = {u: g for u, (_, g) in best.items()}
    return out


@dataclass
class ImportResult:
    """一个食材的导入结果: added = 新写入的 {单位: 克}; existing = 已有同名单位而跳过的。"""
    ingredient_id: int
    added: dict[str, Decimal] = field(default_factory=dict)
    existing: list[str] = field(default_factory=list)


async def import_builtin_units(
    db: AsyncSession, ingredients: Iterable, portions_by_fdc: dict[str, dict[str, Decimal]],
) -> list[ImportResult]:
    """把份量写成内置单位(不 commit)。ingredients 的 USDA 编号取 usda_fdc_id(内置种子)
    或 nutrition_ref_fdc_id(AI 新建时用了 USDA 营养, E2)。只处理规范单位是 g 的食材。"""
    from app.ingredients.models import IngredientUnit

    targets = [
        ing for ing in ingredients
        if canonical_unit(ing) == "g" and (ing.usda_fdc_id or ing.nutrition_ref_fdc_id)
    ]
    # 只挂内置单位(user_id=None): 撞名只看跟着食材走的那些, 私人单位由读取时的优先级处理
    await attach_custom_units(db, None, targets)
    results = []
    for ing in targets:
        portions = portions_by_fdc.get(ing.usda_fdc_id or ing.nutrition_ref_fdc_id) or {}
        have = {o["unit"] for o in options_for(ing)}
        res = ImportResult(ingredient_id=ing.id)
        for unit, grams in portions.items():
            if unit in have:
                res.existing.append(unit)
                continue
            row = IngredientUnit(ingredient_id=ing.id, unit=unit, amount_in_canonical=grams)
            db.add(row)
            ing.custom_units.append(row)
            have.add(unit)
            res.added[unit] = grams
        results.append(res)
    await db.flush()
    return results
