# app/ai/services.py
"""AI 菜谱生成 service —— 串起 grounding / 调用 / 校验 / 落库 / 记日志。

事务策略(决策 a): 成功时菜谱 + 日志同事务提交(两向 FK 互链); 失败时回滚
菜谱、单独提交一条 failed 日志(失败也留痕, 用于 debug)。
"""
from __future__ import annotations

import asyncio
import json
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai import usda
from app.ai.client import AiError, AiResult, generate_meal_plan_raw, generate_recipe_raw
from app.ai.models import AiGenerationLog
from app.ai.prompts import build_meal_plan_message, build_user_message
from app.core.config import get_settings
from app.core.errors import AppError
from app.ingredients.access import (
    local_name,
    normalize_name,
    translated_name_equals,
    visible_to,
)
from app.ingredients.models import Ingredient
from app.inventory.models import InventoryItem
from app.meal_plans.schemas import AMOUNT_MAX
from app.recipes.models import Recipe, RecipeIngredient, RecipeVariant
from app.recipes.services import (
    compute_variant_nutrition,
    recipe_visible_to,
    resolve_quantity,
)


class EmptyInventoryError(Exception):
    """库存为空, 无法从库存生成。"""


class RecipeValidationError(Exception):
    """AI 输出校验失败(幻觉出清单外食材 / 无食材等)。携带原始输出供记录。"""
    def __init__(self, message: str, raw: dict | None = None):
        super().__init__(message)
        self.raw = raw


def _validate_lines(lines, palette_ids: set[int], raw: dict, *, allow_new: bool) -> None:
    """一份菜谱的配料行校验(单菜谱与周计划现编共用)。
    每行要么引用 palette 里的 ingredient_id, 要么(allow_new 时)给 new_name;
    用量与确认接口(NewRecipeIngredient)同一上限: 能预览 / 生成出来的就一定能落库。"""
    if not lines:
        raise RecipeValidationError("菜谱无配料", raw=raw)
    for ln in lines:
        iid = ln.get("ingredient_id")
        if iid is not None and iid not in palette_ids:
            raise RecipeValidationError(f"引用了清单外的食材 id: {iid}", raw=raw)
        name = (ln.get("new_name") or "").strip()
        if iid is None:
            if not name:
                raise RecipeValidationError("配料无 ingredient_id 也无 new_name", raw=raw)
            if not allow_new:
                raise RecipeValidationError(f"当前不允许新建食材: {name}", raw=raw)
        if len(name) > 100:
            raise RecipeValidationError("new_name 过长", raw=raw)
        if not ln.get("amount") or not 0 < float(ln["amount"]) <= AMOUNT_MAX:
            raise RecipeValidationError("amount 必须在 (0, 100000] 内", raw=raw)


def _validate(tool_input: dict, palette_ids: set[int], *, allow_new: bool) -> None:
    """单菜谱防幻觉硬校验: 名字 / 做法非空 + 配料行校验。"""
    if not tool_input.get("name") or not tool_input.get("instructions"):
        raise RecipeValidationError("菜谱缺 name/instructions", raw=tool_input)
    _validate_lines(
        tool_input.get("ingredients") or [], palette_ids, tool_input, allow_new=allow_new
    )


async def _persist_success(
    db: AsyncSession, user, result: AiResult, prompt: str, model: str,
    *, language: str | None = None,
) -> Recipe:
    """成功路径: 日志 + 菜谱同事务, 两向 FK 互链, 一次 commit。
    菜谱本身与周计划现编走同一个 build_ai_recipe(去重 / 新食材双语名 / 按单位换算)。"""
    ti = result.tool_input

    # 1. 先建日志拿 id
    log = AiGenerationLog(
        user_id=user.id, kind="recipe", status="success", model=model,
        prompt=prompt,
        raw_response=json.dumps(ti, ensure_ascii=False),
        input_tokens=result.input_tokens, output_tokens=result.output_tokens,
    )
    db.add(log)
    await db.flush()

    # 2. 建菜谱(source=ai_generated, 私有归属当前用户, 关联日志)
    recipe = await build_ai_recipe(db, user, ti, language=language, log_id=log.id)
    log.created_recipe_id = recipe.id      # 回填反向链
    await db.commit()

    # 重载完整对象(含 variant/ingredients)供返回
    loaded = (await db.execute(
        select(Recipe)
        .where(Recipe.id == recipe.id)
        .options(
            selectinload(Recipe.variants)
            .selectinload(RecipeVariant.ingredients)
            .selectinload(RecipeIngredient.ingredient)   # 响应里带食材名
        )
    )).scalar_one()
    return loaded


def _num(v):
    return None if v is None else Decimal(str(v))


def new_ingredient_names(
    name: str, names: dict[str, str] | None, language: str | None
) -> dict[str, str]:
    """AI 新食材的 name_i18n(F10): AI 给的各语言名 + 生成语言 → new_name。
    生成语言那一项以 new_name 为准(它也是规范名, 两处显示一致)。
    没有语言也没有译名 → {}(同旧行为)。"""
    out = dict(names or {})
    if language:
        out[language] = name.strip()
    return out


# 只复用按克计量的食材(F1 / D-AI10)
_GRAM_BASED = func.coalesce(Ingredient.nutrition_basis_unit, "g") == "g"


async def _find_existing_ingredient(db, user, name: str, i18n: dict[str, str], *, limit: int = 1):
    """按名字查重(全局或本人私有), 返回最多 limit 个候选(按优先级), 没有则空列表。
    去重同时比对译名(I18N-3): 中文生成的「鸡胸肉（生）」命中英文规范名的种子。
    F10: AI 给的其他语言名也参与去重
    (中文建过「小白菜」, 英文生成的 Bok choy 带着 zh=小白菜 也能命中)。
    优先级: new_name 命中规范名 > 其他任何命中; 同级按 id。
    F1: 只复用按克计量的食材 —— 新食材用量是克, 命中「块」本位食材会把 200 克当成 200 块,
    而一块多少克未知、没法换算; 只命中这类食材时按克新建一个(可能与它同名)。"""
    norm = normalize_name(name)
    candidates = {norm} | {normalize_name(v) for v in i18n.values()}
    canonical_hit = Ingredient.name_normalized == norm
    return list((await db.execute(
        select(Ingredient).where(
            or_(
                Ingredient.name_normalized.in_(candidates),
                *(translated_name_equals(c) for c in sorted(candidates)),
            ),
            visible_to(user.id),
            _GRAM_BASED,
        ).order_by(canonical_hit.desc(), Ingredient.id).limit(limit)
    )).scalars().all())


# B4.4 / D-AI12: 名字撞上但营养差太多 = 很可能不是同一种东西。两条都满足才算「差太多」:
# 相差超过较大值的一半(相对), 且每 100 g 相差超过 60 kcal(绝对, 避免低热量蔬菜 13 vs 25 误判)
KCAL_GAP_RATIO = 0.5
KCAL_GAP_ABS = 60


def _kcal_per_100g(ing: Ingredient) -> float | None:
    """按克计量食材的每 100 g 热量(营养基准不一定是 100 g, 如用户按 50 g 填的)。"""
    if ing.per_100g_calories is None or not ing.nutrition_basis_amount:
        return None
    return float(ing.per_100g_calories) * 100 / float(ing.nutrition_basis_amount)


def kcal_too_different(a: float | None, b: float | None) -> bool:
    """两个每 100 g 热量是否差太多; 任一未知 → 不判(当作一致, 照常复用)。"""
    if a is None or b is None:
        return False
    gap = abs(float(a) - float(b))
    return gap > KCAL_GAP_ABS and gap > KCAL_GAP_RATIO * max(float(a), float(b))


def usda_query(name: str, i18n: dict[str, str]) -> str | None:
    """查 USDA 用的英文名(E2): AI 给的 en 译名 > 本身就是英文(ASCII)的 new_name > 不查。"""
    en = (i18n.get("en") or "").strip()
    if en:
        return en
    name = name.strip()
    return name if name and name.isascii() else None


async def _dedupe_or_create_ingredient(
    db, user, name: str, per100g: dict | None,
    *, language: str | None = None, names: dict[str, str] | None = None,
    usda_match: usda.UsdaMatch | None = None,
) -> Ingredient:
    """新食材: 先按名字查重(见 _find_existing_ingredient), 命中 → 复用(用库里准确营养)。
    B4.4 / D-AI12: 命中但热量与 AI 估算差太多时, 请 USDA 仲裁; USDA 也不支持(或查不到)
    → 跳过这个候选(视为同名不同物), 依次看其他候选, 都不行就按下面新建。
    没命中时(E2 / D-AI11):
      · 有 USDA 结果且这条 USDA 记录库里已有(内置种子, 或自己之前建过的) → 复用它
        (跨语言、跨叫法也能对上: 「青江菜」和「小白菜」查到同一条 FDC 记录)
      · 有 USDA 结果 → 用 USDA 营养新建, nutrition_source='usda'
      · 否则 → 用 AI 估算新建, nutrition_source='ai_estimate'
    新建的都是克本位、source=ai_generated、私有。不 commit。"""
    i18n = new_ingredient_names(name, names, language)
    ai_kcal = (per100g or {}).get("calories")
    looked_up = usda_match is not None
    for ing in await _find_existing_ingredient(db, user, name, i18n, limit=5):
        hit_kcal = _kcal_per_100g(ing)
        if not kcal_too_different(hit_kcal, ai_kcal):
            return ing                     # 命中: 用库里的准确营养, 不用 AI 估
        # B4.4: 和 AI 估的差太多 → 请 USDA 仲裁(只在可疑时才查, 不给每次命中加外部调用)
        if not looked_up:
            usda_match = await usda.lookup(usda_query(name, i18n))
            looked_up = True
        if usda_match is not None and not kcal_too_different(hit_kcal, usda_match.calories):
            return ing                     # USDA 站在库这边: AI 估错了, 照常复用
        # 否则跳过这个候选(很可能只是同名), 看下一个; 都不行就新建

    if usda_match is not None:
        ing = (await db.execute(
            select(Ingredient).where(
                or_(
                    Ingredient.usda_fdc_id == usda_match.fdc_id,
                    Ingredient.nutrition_ref_fdc_id == usda_match.fdc_id,
                ),
                visible_to(user.id),
                _GRAM_BASED,
            ).order_by(Ingredient.usda_fdc_id.is_(None), Ingredient.id).limit(1)
        )).scalar_one_or_none()
        if ing is not None:
            return ing                     # 同一条 USDA 记录: 内置种子优先

    p = usda_match.per100g() if usda_match is not None else (per100g or {})
    ing = Ingredient(
        name=name.strip(), name_normalized=normalize_name(name), name_i18n=i18n,
        source="ai_generated", visibility="private", created_by_user_id=user.id,
        default_unit="g", grams_per_unit=Decimal("1"),
        nutrition_basis_unit="g", nutrition_basis_amount=Decimal("100"),
        per_100g_calories=_num(p.get("calories")),
        per_100g_protein=_num(p.get("protein")),
        per_100g_carbs=_num(p.get("carbs")),
        per_100g_fat=_num(p.get("fat")),
        nutrition_source="usda" if usda_match is not None else "ai_estimate",
        nutrition_ref_fdc_id=usda_match.fdc_id if usda_match is not None else None,
    )
    db.add(ing)
    await db.flush()
    return ing


async def _prefetch_usda(db, user, lines: list[dict], language: str | None) -> dict[int, object]:
    """对本菜谱里「查重没命中」的新食材并行查 USDA(E2)→ {配料行下标: UsdaMatch | None}。
    先查重再查 USDA: 命中库里的食材(最常见, 如内置种子)不必花一次外部调用。"""
    todo: dict[int, str] = {}
    for i, ln in enumerate(lines):
        if ln.get("ingredient_id") is not None:
            continue
        i18n = new_ingredient_names(ln["new_name"], ln.get("names"), language)
        if await _find_existing_ingredient(db, user, ln["new_name"], i18n):
            continue
        q = usda_query(ln["new_name"], i18n)
        if q:
            todo[i] = q
    if not todo:
        return {}
    results = await asyncio.gather(*(usda.lookup(q) for q in todo.values()))
    return dict(zip(todo.keys(), results, strict=True))


async def build_ai_recipe(
    db, user, nr: dict, *, language: str | None = None, log_id: int | None = None
) -> Recipe:
    """把一份 AI 菜谱建出来(单菜谱生成 / 周计划确认共用)→ 返回已 flush 的 Recipe。不 commit。
    配料: ingredient_id 直接用(用量按该食材单位); new_name 按名去重(命中复用, 否则新建, 按克)。
    language = 生成时的语言(F10), 新食材的 name_i18n 用它。"""
    matches = await _prefetch_usda(db, user, nr["ingredients"], language)
    resolved = []
    for i, ln in enumerate(nr["ingredients"]):
        iid = ln.get("ingredient_id")
        if iid is not None:
            # 只能引用自己看得见的食材(I11), 与 palette 口径一致
            ing = (await db.execute(
                select(Ingredient).where(Ingredient.id == iid, visible_to(user.id))
            )).scalar_one_or_none()
            if ing is None:
                raise AppError(
                    400, "ai.draft_unknown_ingredient",
                    f"Draft references unknown ingredient {iid}", id=iid,
                )
        else:
            ing = await _dedupe_or_create_ingredient(
                db, user, ln["new_name"], ln.get("per100g"),
                language=language, names=ln.get("names"), usda_match=matches.get(i),
            )
        amount = Decimal(str(ln["amount"]))
        unit = ing.nutrition_basis_unit or "g"
        resolved.append((ing, amount, unit))

    recipe = Recipe(
        name=nr["name"], description=nr.get("description"), cuisine=nr.get("cuisine"),
        source="ai_generated", visibility="private", created_by_user_id=user.id,
        ai_generation_log_id=log_id,
    )
    variant = RecipeVariant(
        # 「AI」: 中英界面通用(F11)
        name="AI", instructions=nr["instructions"],
        cooking_time_minutes=nr.get("cooking_time_minutes"),
        difficulty=nr.get("difficulty"),
        # servings 是整数列: 0.5 之类四舍五入, 至少 1 份(int() 会把 0.5 截成 0)
        servings=max(1, round(float(nr.get("servings") or 1))),
    )
    for ing, amount, unit in resolved:
        qty = resolve_quantity(ing, amount, unit)
        ri = RecipeIngredient(
            ingredient_id=ing.id, quantity_grams=qty,
            input_amount=amount, input_unit=unit,
        )
        ri.ingredient = ing               # 供营养聚合读 per-基准 营养
        variant.ingredients.append(ri)
    compute_variant_nutrition(variant)    # 复用现有聚合(D6)
    variant.recipe = recipe
    db.add(recipe)
    await db.flush()
    return recipe


async def persist_new_recipe(db, user, nr: dict, *, language: str | None = None) -> int:
    """周计划确认: 把一份 AI 现编菜谱落库 → 返回新 recipe_variant_id。不 commit。"""
    recipe = await build_ai_recipe(db, user, nr, language=language)
    return recipe.variants[0].id


async def _persist_failure_log(
    db: AsyncSession, user, prompt: str, model: str, error: str, raw: dict | None,
    kind: str = "recipe",
) -> None:
    """失败路径: 独立事务记一条 failed 日志(留痕 debug)。"""
    log = AiGenerationLog(
        user_id=user.id, kind=kind, status="failed", model=model,
        prompt=prompt,
        raw_response=json.dumps(raw, ensure_ascii=False) if raw else None,
        error_message=error,
    )
    db.add(log)
    await db.commit()


async def generate_recipe(
    db: AsyncSession, user, *,
    free_text: str | None = None,
    cuisine: str | None = None,
    goal: str | None = None,
    servings: int | None = None,
    language: str | None = None,
    ingredient_source: str = "inventory",
) -> Recipe:
    """AI 生成一个菜谱并直接保存。language = 界面语言, 生成文字跟随它(F11)。

    · ingredient_source='inventory': 只用库存食材, 不得新建; 库存为空 → EmptyInventoryError
    · ingredient_source='any': 全部可见食材优先, 清单里没有的可新建(AI 估营养 + 中英名)
    grounding 与周计划现编同一份 palette(带单位), 用量按食材单位(修 F1: 「块」本位不再被当克)。
    """
    allow_new = ingredient_source == "any"
    stock = None if allow_new else await _inventory_ingredient_ids(db, user.id)
    if stock is not None and not stock:
        raise EmptyInventoryError("库存为空, 无法从库存生成菜谱")

    palette = await _ingredient_palette(db, user.id, only_ids=stock, language=language)
    palette_ids = {p["id"] for p in palette}
    prompt = build_user_message(
        palette, allow_new=allow_new, free_text=free_text, cuisine=cuisine,
        goal=goal, servings=servings, language=language,
    )
    model = get_settings().gemini_model

    try:
        result = await generate_recipe_raw(prompt)   # 调 AI(测试 mock)
        _validate(result.tool_input, palette_ids, allow_new=allow_new)   # 防幻觉(在建库前)
        return await _persist_success(db, user, result, prompt, model, language=language)
    except (AiError, RecipeValidationError) as e:
        # 校验先于持久化, 失败时尚未建任何菜谱行 → 无需回滚, 只记 failed 日志
        raw = getattr(e, "raw", None)
        await _persist_failure_log(db, user, prompt, model, str(e), raw)
        raise

class EmptyRecipeCatalogError(Exception):
    """没有可用菜谱做法, 无法排周计划。code 是对外错误码(I18N-2), 区分两种原因。"""
    def __init__(self, message: str, *, code: str):
        super().__init__(message)
        self.code = code


async def _variant_catalog(db: AsyncSession, user_id, language: str | None = None) -> list[dict]:
    """grounding 数据: 用户可见菜谱的所有 variant + 主料名(供 AI 挑选排布)。
    主料名按生成语言给(I18N-3): 中文生成时 AI 看到中文名。"""
    rows = (await db.execute(
        select(
            RecipeVariant.id, Recipe.name, RecipeVariant.name,
            Ingredient.name, Ingredient.name_i18n, RecipeIngredient.ingredient_id,
        )
        .join(Recipe, Recipe.id == RecipeVariant.recipe_id)
        .join(RecipeIngredient, RecipeIngredient.recipe_variant_id == RecipeVariant.id)
        .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
        .where(recipe_visible_to(user_id))
    )).all()

    catalog: dict[int, dict] = {}
    for v_id, r_name, v_name, ing_name, ing_i18n, ing_id in rows:
        c = catalog.setdefault(v_id, {
            "variant_id": v_id, "recipe_name": r_name,
            "variant_name": v_name, "ingredients": [], "ingredient_ids": [],
        })
        c["ingredients"].append(local_name(ing_name, ing_i18n, language))
        c["ingredient_ids"].append(ing_id)
    return list(catalog.values())


async def _inventory_ingredient_ids(db: AsyncSession, user_id) -> set[int]:
    """当前有货(quantity_grams>0)的食材 id 集合 —— 供"只用库存"过滤。"""
    rows = (await db.execute(
        select(InventoryItem.ingredient_id)
        .where(InventoryItem.user_id == user_id, InventoryItem.quantity_grams > 0)
        .distinct()
    )).all()
    return {r[0] for r in rows}


def _validate_plan(tool_input: dict, catalog_ids: set[int], days: int,
                   meals: set[str], *, palette_ids: set[int] | None = None,
                   allow_new: bool = False) -> list[dict]:
    """防幻觉硬校验: 每条 entry 用已有 variant_id 或(allow_new 时)新编 new_recipe;
    day_offset/meal_type 合法; new_recipe 配料要么引用 palette 里的 id, 要么给 new_name。"""
    palette_ids = palette_ids or set()
    entries = tool_input.get("entries") or []
    if not entries:
        raise RecipeValidationError("AI 未返回任何餐次", raw=tool_input)
    for e in entries:
        if not (0 <= e["day_offset"] < days):
            raise RecipeValidationError(f"day_offset 越界: {e['day_offset']}", raw=tool_input)
        if e["meal_type"] not in meals:
            raise RecipeValidationError(f"非法餐段: {e['meal_type']}", raw=tool_input)

        nr = e.get("new_recipe")
        if nr is not None:
            if not allow_new:
                raise RecipeValidationError("当前不允许现编新菜谱", raw=tool_input)
            if not nr.get("name") or not nr.get("instructions"):
                raise RecipeValidationError("new_recipe 缺 name/instructions", raw=tool_input)
            # 周计划现编: 配料可新建食材(与原行为一致)
            _validate_lines(nr.get("ingredients") or [], palette_ids, tool_input, allow_new=True)
            continue

        vid = e.get("recipe_variant_id")
        if vid is None:
            raise RecipeValidationError(
                "entry 无 recipe_variant_id 也无 new_recipe", raw=tool_input)
        if vid not in catalog_ids:
            raise RecipeValidationError(
                f"引用了清单外的做法 id: {vid}", raw=tool_input)
    return entries


async def _ingredient_palette(
    db: AsyncSession, user_id, *, only_ids=None, language: str | None = None
) -> list[dict]:
    """现编新菜谱的 grounding: 用户可见食材(全局或本人私有)的 id + 名字 + 规范单位。
    only_ids 给定时只取这些(用于"只用库存"—— 限定在库存食材里现编)。
    上限 80 条(控 prompt 体积); 先放自己建的、再按名字排, 截断结果稳定可复现。
    名字按生成语言给(I18N-3); 截断顺序仍按规范名, 与语言无关。"""
    stmt = (
        select(
            Ingredient.id, Ingredient.name, Ingredient.nutrition_basis_unit, Ingredient.name_i18n
        )
        .where(visible_to(user_id))
        .order_by((Ingredient.created_by_user_id == user_id).desc(), Ingredient.name)
    )
    if only_ids is not None:
        if not only_ids:
            return []
        stmt = stmt.where(Ingredient.id.in_(only_ids))
    rows = (await db.execute(stmt.limit(80))).all()
    return [
        {"id": r[0], "name": local_name(r[1], r[3], language), "unit": r[2] or "g"} for r in rows
    ]


async def _log_plan_success(db, user, result, prompt, model) -> None:
    """AI 调用成功 → 记一条 meal_plan 成功日志(审计)。
    注意: 生成阶段只出草稿、不建计划/entries —— 计划在用户确认(commit)时才落库。
    """
    ti = result.tool_input
    db.add(AiGenerationLog(
        user_id=user.id, kind="meal_plan", status="success", model=model,
        prompt=prompt, raw_response=json.dumps(ti, ensure_ascii=False),
        input_tokens=result.input_tokens, output_tokens=result.output_tokens,
    ))
    await db.commit()


async def generate_meal_plan(
    db: AsyncSession, user, *,
    start_date, days: int = 7,
    meals: list[str] | None = None,
    free_text: str | None = None,
    ingredient_source: str = "any",
    recipe_source: str = "existing",
    language: str | None = None,
):
    """AI 排 N 天计划 → 返回**草稿**(不落库)。

    · recipe_source='existing': 只用已有菜谱(阶段A)
    · recipe_source='new': 可混用已有 + 现编新菜谱/新食材(阶段B), 确认后才入库
    · ingredient_source='inventory': 只用库存(已有做法只留库存能做的; 现编只用库存食材), 不硬凑
    · ingredient_source='any': 不限(缺料后续采购补齐)
    返回草稿, entries 每条: 已有 → recipe_variant_id; 现编 → is_new + new_recipe。
    """
    meals = meals or ["lunch", "dinner"]
    allow_new = recipe_source == "new"
    inventory_only = ingredient_source == "inventory"
    stock = await _inventory_ingredient_ids(db, user.id) if inventory_only else None

    catalog = await _variant_catalog(db, user.id, language)
    if inventory_only:
        catalog = [
            c for c in catalog
            if c["ingredient_ids"] and set(c["ingredient_ids"]) <= stock
        ]

    # 现编需要食材调色板(库存模式限定库存食材)
    palette = (
        await _ingredient_palette(db, user.id, only_ids=stock, language=language)
        if allow_new else []
    )
    palette_ids = {p["id"] for p in palette}

    # 无已有做法 且 不允许现编(或现编但也没食材) → 无从生成
    if not catalog and not (allow_new and palette):
        if not allow_new:
            raise EmptyRecipeCatalogError(
                "No usable recipes; allow AI to create new ones, or add recipes / stock first",
                code="ai.no_recipes",
            )
        raise EmptyRecipeCatalogError(
            "No usable ingredients in stock; add stock or allow buying ingredients",
            code="ai.no_stock_ingredients",
        )

    by_id = {c["variant_id"]: c for c in catalog}
    catalog_ids = set(by_id)
    prompt = build_meal_plan_message(
        catalog, days=days, meals=meals, free_text=free_text,
        inventory_only=inventory_only, language=language,
        allow_new=allow_new, ingredients=palette,
    )
    model = get_settings().gemini_model

    try:
        result = await generate_meal_plan_raw(prompt)
        entries = _validate_plan(
            result.tool_input, catalog_ids, days, set(meals),
            palette_ids=palette_ids, allow_new=allow_new,
        )
        await _log_plan_success(db, user, result, prompt, model)
    except (AiError, RecipeValidationError) as e:
        raw = getattr(e, "raw", None)
        await _persist_failure_log(
            db, user, prompt, model, str(e), raw, kind="meal_plan"
        )
        raise

    # 组装草稿(不落库)
    draft_entries = []
    for e in entries:
        base = {
            "day_offset": e["day_offset"],
            "meal_type": e["meal_type"],
            "servings": Decimal(str(e.get("servings") or 1)),
        }
        nr = e.get("new_recipe")
        if nr is not None:
            base.update({
                "is_new": True,
                "recipe_name": nr.get("name", ""),
                "new_recipe": nr,
            })
        else:
            c = by_id.get(e["recipe_variant_id"], {})
            base.update({
                "is_new": False,
                "recipe_variant_id": e["recipe_variant_id"],
                "recipe_name": c.get("recipe_name", ""),
                "variant_name": c.get("variant_name"),
            })
        draft_entries.append(base)

    return {
        "start_date": start_date,
        "days": days,
        "meals": meals,
        "entries": draft_entries,
        "language": language,
    }