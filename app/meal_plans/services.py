from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dates import today_in
from app.meal_plans.models import MealPlan

if TYPE_CHECKING:  # 仅类型标注, 不产生运行时 import(避免耦合/环)
    from app.meal_plans.models import MealPlanEntry
    from app.recipes.models import RecipeIngredient

# 餐次自定义排序: 早 < 午 < 晚 < 加餐(字母序会让 dinner<lunch, 错)
MEAL_TYPE_ORDER = {"breakfast": 0, "lunch": 1, "dinner": 2, "snack": 3}


def meal_type_sort_key(meal_type: str) -> int:
    return MEAL_TYPE_ORDER.get(meal_type, 99)


def line_demand(ri: RecipeIngredient, entry: MealPlanEntry) -> Decimal:
    """一餐一味的需求量(克, I13) = 配方用量 × 这一餐的份数倍率。

    I13 简化: 直接乘 entry.servings(配方倍数), 不除 variant.servings。
    这是"库存扣减(deduct_for_entry)"与"缺口计算(compute_shortfall)"的
    共享公式 —— I13 语义的单一真相源。Phase 3 batch-cooking 拆分
    "做几份 vs 吃几份"时, 变化只落在这里。
    """
    return ri.quantity_grams * entry.servings


async def ingredients_by_variant(
    db: AsyncSession, variant_ids,
) -> dict[int, list[RecipeIngredient]]:
    """一条 IN 批量拉这些 variant 的配料 → {variant_id: [配料]}, 每组按配料 id(= 配方顺序)。

    需求构建的共享前半段(F6): 采购缺口 / 库存预留视图 / 完成扣库存都先走这里, 再逐餐 entry_demand。
    """
    from app.recipes.models import RecipeIngredient  # 运行时才需要; 顶层只做类型标注(避免耦合/环)

    by_variant: dict[int, list[RecipeIngredient]] = defaultdict(list)
    ids = set(variant_ids)
    if not ids:
        return by_variant
    rows = (await db.execute(
        select(RecipeIngredient)
        .where(RecipeIngredient.recipe_variant_id.in_(ids))
        .order_by(RecipeIngredient.id)
    )).scalars().all()
    for ri in rows:
        by_variant[ri.recipe_variant_id].append(ri)
    return by_variant


def entry_demand(ris, entry: MealPlanEntry) -> dict[int, Decimal]:
    """一餐的食材需求(克) → {ingredient_id: 克}; 同一食材在配方里出现多次时合并, 保持配方顺序。

    **不量化**: 量化到 0.01 的时机由调用方决定(F6 故意保留的差异) ——
      · 预留视图 / 完成扣减: 每餐每食材各自量化(两边数字一致, 防「完成 → 撤销」凭空多 0.01)
      · 采购缺口: 先跨餐加总, 比较时再量化
    """
    needs: dict[int, Decimal] = {}
    for ri in ris:
        needs[ri.ingredient_id] = needs.get(ri.ingredient_id, Decimal("0")) + line_demand(ri, entry)
    return needs


async def get_or_create_default_plan(
    db: AsyncSession, user_id, *, today: date | None = None,
) -> MealPlan:
    """取用户的 default plan, 没有就建一个(quick-log 用)。
    default plan: plan_type='default', 首建时 start=end=今天, 后续动态撑大。

    并发安全(D-P8): 「先查后建」在两个首请求同时到达时都会查到「没有」。
    这里用 INSERT ... ON CONFLICT DO NOTHING 撞部分唯一索引 uq_meal_plans_user_default:
    后到的事务会等先到的提交, 然后什么都不插, 再查一次拿到先到那条。
    不抛 IntegrityError, 也就不会让调用方的整个事务回滚。
    """
    stmt = select(MealPlan).where(
        MealPlan.user_id == user_id,
        MealPlan.plan_type == "default",
    )
    plan = (await db.execute(stmt)).scalar_one_or_none()
    if plan is not None:
        return plan

    today = today or today_in(None)
    await db.execute(
        pg_insert(MealPlan)
        .values(
            user_id=user_id, name="My Log", plan_type="default",
            start_date=today, end_date=today, is_template=False,
        )
        .on_conflict_do_nothing(
            index_elements=[MealPlan.user_id],
            # 谓词必须写成字面量: 若绑定成参数($1), Postgres 用通用计划时
            # 无法证明它匹配部分索引, 报「no unique constraint matching ON CONFLICT」
            index_where=text("plan_type = 'default'"),
        )
    )
    # 不 commit(让调用方统一提交); 无论是自己插的还是别人刚插的, 都再查一次拿 ORM 对象
    return (await db.execute(stmt)).scalar_one()


def expand_plan_range(plan: MealPlan, d: date) -> None:
    """动态撑大: 若日期 d 超出 plan 范围, 撑大 start/end 容纳它。"""
    if d < plan.start_date:
        plan.start_date = d
    if d > plan.end_date:
        plan.end_date = d