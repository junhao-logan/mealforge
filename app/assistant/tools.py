# app/assistant/tools.py
"""给 AI 用的只读查询工具(D-AI13)。

纯函数: (db, user, ...) -> 可直接转 JSON 的 dict, 不认识 MCP、也不认识任何一家模型。
现在由 mcp_server.py 开放给用户自己的 AI(Claude / ChatGPT); 以后 App 内聊天直接复用这一套。

约定:
- user 永远由调用方从登录凭证得出, 不是工具参数 —— 模型没有办法指定「查谁的数据」。
- 只读: 这里不写库; 调用方再用 READ ONLY 事务兜底(见 mcp_server.read_session)。
- 数字算好再给: 剩余量、几天后过期都在这里算, 不让模型自己做减法。
- 名字给规范名 + 译名(names), 模型按用户说的语言挑。
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ingredients.access import ingredient_briefs
from app.ingredients.models import Ingredient
from app.inventory.reservations import attach_display_units
from app.inventory.services import compute_expiry_status, list_inventory_items
from app.meal_plans.models import MealPlan, MealPlanEntry
from app.meal_plans.services import meal_type_sort_key
from app.nutrition.models import UserNutritionGoal
from app.recipes.models import Recipe, RecipeIngredient, RecipeVariant
from app.recipes.services import recipe_visible_to, recommend_recipes

MAX_ITEMS = 200          # 一次最多返回多少条库存批次
MAX_RECIPES = 30
MAX_PLAN_DAYS = 31

_MACROS = {
    "calories_kcal": ("total_calories", "daily_calories"),
    "protein_g": ("total_protein_g", "daily_protein_g"),
    "carbs_g": ("total_carbs_g", "daily_carbs_g"),
    "fat_g": ("total_fat_g", "daily_fat_g"),
}


class ToolInputError(Exception):
    """参数不对或查不到; message 给模型看, 让它自己改正(写英文, 各家模型都稳)。"""


def _num(v: Decimal | float | None, digits: int = 1) -> float | int | None:
    """Decimal → 短数字: 150.00 → 150, 54.794 → 54.8(省 token, 也免得模型念出一串小数)。"""
    if v is None:
        return None
    f = round(float(v), digits)
    return int(f) if f == int(f) else f


def _named(name: str, name_i18n: dict | None) -> dict[str, Any]:
    return {"name": name, **({"names": name_i18n} if name_i18n else {})}


def _amount(quantity: Decimal, brief: dict) -> dict[str, Any]:
    """规范单位量 + 用户在库存页看到的那个单位(I22): 说「2 盒」而不是只说「900 g」。"""
    unit = brief["unit"]
    out: dict[str, Any] = {"amount": _num(quantity), "unit": unit}
    shown = brief.get("display_unit")
    if shown and shown != unit:
        factor = next(
            (o["amount_in_canonical"] for o in brief["unit_options"] if o["unit"] == shown), None
        )
        # 换算后太小(3 g 米 = 0 斤)就只给规范单位, 与前端 makeAmountFmt 同一规则
        if factor and (converted := _num(Decimal(quantity) / Decimal(factor), 2)):
            out["shown_in_app_as"] = f"{converted} {shown}"
    return out


async def get_inventory(
    db: AsyncSession, user, *, today: date, expiry_warning_days: int,
    search: str | None = None, expiring_within_days: int | None = None,
) -> dict:
    """库存批次, 先过期的在前。expiring_within_days 只留 N 天内过期的(含已过期)。"""
    items = await list_inventory_items(db, user.id)
    briefs = await ingredient_briefs(
        db, [i.ingredient_id for i in items], units_for=user.id, with_units=True
    )
    await attach_display_units(db, user.id, briefs)

    needle = (search or "").strip().casefold()
    out = []
    for item in items:
        brief = briefs[item.ingredient_id]
        if needle and not any(
            needle in n.casefold() for n in (brief["name"], *brief["name_i18n"].values())
        ):
            continue
        days_left = (item.expires_at - today).days if item.expires_at else None
        if expiring_within_days is not None and (
            days_left is None or days_left > expiring_within_days
        ):
            continue
        row = {
            **_named(brief["name"], brief["name_i18n"]),
            **_amount(item.quantity_grams, brief),
            "location": item.location,
        }
        if days_left is not None:
            row["expires_at"] = item.expires_at.isoformat()
            row["days_until_expiry"] = days_left
            # I4 的 "expiring" 包含已过期的; 对 AI 要分开: 过期的不该推荐吃
            row["status"] = "expired" if days_left < 0 else (
                compute_expiry_status(item.expires_at, today, expiry_warning_days) or "ok"
            )
        out.append(row)
    return {
        "today": today.isoformat(),
        "count": len(out),
        "items": out[:MAX_ITEMS],
        **({"truncated": True} if len(out) > MAX_ITEMS else {}),
    }


async def _entries(db: AsyncSession, user, start: date, end: date) -> list[MealPlanEntry]:
    rows = list((await db.execute(
        select(MealPlanEntry)
        .join(MealPlan, MealPlan.id == MealPlanEntry.meal_plan_id)
        .where(
            MealPlan.user_id == user.id,
            MealPlanEntry.scheduled_date.between(start, end),
        )
        .options(selectinload(MealPlanEntry.recipe_variant).selectinload(RecipeVariant.recipe))
    )).scalars().all())
    rows.sort(key=lambda e: (
        e.scheduled_date, meal_type_sort_key(e.meal_type), e.sort_order, e.id
    ))
    return rows


def _entry_row(e: MealPlanEntry) -> dict:
    v = e.recipe_variant
    return {
        "meal_type": e.meal_type,
        "recipe_id": v.recipe_id,
        "recipe": v.recipe.name,
        "portions": _num(e.servings, 2),
        "eaten": e.is_completed,
        "calories_kcal": (
            _num(v.total_calories * e.servings) if v.total_calories is not None else None
        ),
    }


async def get_nutrition_day(db: AsyncSession, user, *, day: date) -> dict:
    """某天的营养: 已吃(已完成的餐) 和 还没吃的计划 分开, 并给出相对目标的剩余。

    今日概览(daily-summary)把没完成的餐也算作已摄入; 问「今天还能吃多少」时那样会答错,
    所以这里不复用那个接口。
    """
    entries = await _entries(db, user, day, day)
    goal = (await db.execute(
        select(UserNutritionGoal).where(UserNutritionGoal.user_id == user.id)
    )).scalar_one_or_none()

    nutrition = {}
    unknown: set[str] = set()
    for key, (col, goal_col) in _MACROS.items():
        eaten = planned = Decimal(0)
        for e in entries:
            value = getattr(e.recipe_variant, col)
            if value is None:
                unknown.add(e.recipe_variant.recipe.name)
            elif e.is_completed:
                eaten += value * e.servings
            else:
                planned += value * e.servings
        row = {"eaten": _num(eaten), "planned_not_eaten": _num(planned)}
        if goal is not None:
            target = getattr(goal, goal_col)
            row["target"] = _num(target)
            row["left_after_eaten"] = _num(target - eaten)
            row["left_after_plan"] = _num(target - eaten - planned)
        nutrition[key] = row
    return {
        "date": day.isoformat(),
        "goal_type": goal.goal_type if goal else None,
        "nutrition": nutrition,
        "meals": [_entry_row(e) for e in entries],
        # 营养不全的菜没算进上面的合计, 要让模型知道合计偏低
        **({"recipes_with_unknown_nutrition": sorted(unknown)} if unknown else {}),
    }


async def get_meal_plan(db: AsyncSession, user, *, start: date, end: date) -> dict:
    if end < start:
        raise ToolInputError("end_date must not be before start_date")
    if (end - start).days >= MAX_PLAN_DAYS:
        raise ToolInputError(f"Date range too large, at most {MAX_PLAN_DAYS} days")
    days: dict[str, list] = {
        (start + timedelta(days=i)).isoformat(): [] for i in range((end - start).days + 1)
    }
    for e in await _entries(db, user, start, end):
        days[e.scheduled_date.isoformat()].append(_entry_row(e))
    return {"days": [{"date": d, "meals": meals} for d, meals in days.items()]}


async def find_cookable_recipes(
    db: AsyncSession, user, *, today: date, max_missing: int = 1
) -> dict:
    """库存能做哪些已有菜谱。过期批次不算有货(菜谱页的推荐算, 那边行为不变)。"""
    rows = await recommend_recipes(db, user, max_missing=max_missing, usable_on=today)
    return {
        "count": len(rows),
        "recipes": [
            {
                "recipe_id": r["recipe_id"],
                "recipe": r["recipe_name"],
                "variant": r["variant_name"],
                "have": [
                    _named(i["name"], i["name_i18n"])
                    for i in r["ingredients"] if i["status"] == "have"
                ],
                "missing_or_not_enough": [
                    {**_named(i["name"], i["name_i18n"]), "status": i["status"]}
                    for i in r["ingredients"] if i["status"] != "have"
                ],
            }
            for r in rows[:MAX_RECIPES]
        ],
        **({"truncated": True} if len(rows) > MAX_RECIPES else {}),
    }


def _variant_nutrition(v: RecipeVariant) -> dict:
    return {key: _num(getattr(v, col)) for key, (col, _) in _MACROS.items()}


async def search_recipes(db: AsyncSession, user, *, query: str | None = None) -> dict:
    """按菜名 / 菜系 / 食材名(任一语言)找看得见的菜谱; 不给 query 就列最近建的。"""
    stmt = (
        select(Recipe)
        .where(recipe_visible_to(user.id))
        .options(selectinload(Recipe.variants))
        .order_by(Recipe.id.desc())
        .limit(MAX_RECIPES)
    )
    if q := (query or "").strip():
        # autoescape: 用户输入里的 % 和 _ 当普通字符
        by_ingredient = (
            select(RecipeVariant.recipe_id)
            .join(RecipeIngredient, RecipeIngredient.recipe_variant_id == RecipeVariant.id)
            .join(Ingredient, Ingredient.id == RecipeIngredient.ingredient_id)
            .where(or_(
                Ingredient.name.icontains(q, autoescape=True),
                *(Ingredient.name_i18n[lang].astext.icontains(q, autoescape=True)
                  for lang in ("zh", "en")),
            ))
        )
        stmt = stmt.where(or_(
            Recipe.name.icontains(q, autoescape=True),
            Recipe.cuisine.icontains(q, autoescape=True),
            Recipe.id.in_(by_ingredient),
        ))
    recipes = (await db.execute(stmt)).scalars().all()
    return {
        "count": len(recipes),
        "recipes": [
            {
                "recipe_id": r.id,
                "recipe": r.name,
                "cuisine": r.cuisine,
                "variants": [
                    {"variant": v.name, "whole_recipe_nutrition": _variant_nutrition(v)}
                    for v in sorted(r.variants, key=lambda v: v.id)
                ],
            }
            for r in recipes
        ],
    }


async def get_recipe(db: AsyncSession, user, *, recipe_id: int) -> dict:
    recipe = (await db.execute(
        select(Recipe)
        .where(Recipe.id == recipe_id, recipe_visible_to(user.id))
        .options(
            selectinload(Recipe.variants)
            .selectinload(RecipeVariant.ingredients)
            .selectinload(RecipeIngredient.ingredient)
        )
    )).scalar_one_or_none()
    if recipe is None:      # 别人的私有菜谱与不存在同一种回答(不泄漏存在性)
        raise ToolInputError(f"Recipe {recipe_id} not found")
    return {
        "recipe_id": recipe.id,
        "recipe": recipe.name,
        "cuisine": recipe.cuisine,
        "description": recipe.description,
        "variants": [
            {
                "variant": v.name,
                "serves": v.servings,
                "cooking_time_minutes": v.cooking_time_minutes,
                "ingredients": [
                    {
                        **_named(ri.ingredient.name, ri.ingredient.name_i18n),
                        "amount": _num(ri.input_amount, 2), "unit": ri.input_unit,
                    }
                    for ri in sorted(v.ingredients, key=lambda ri: ri.id)
                ],
                "instructions": v.instructions,
                "whole_recipe_nutrition": _variant_nutrition(v),
            }
            for v in sorted(recipe.variants, key=lambda v: v.id)
        ],
    }
