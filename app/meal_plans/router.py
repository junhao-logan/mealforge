from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from redis.asyncio import Redis
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.schemas import MealPlanGenerateRequest
from app.ai.services import (
    AiError,
    EmptyRecipeCatalogError,
    RecipeValidationError,
    generate_meal_plan,
    persist_new_recipe,
)
from app.auth.dependencies import get_current_user
from app.core.cache import cache_get, cache_set, invalidate_summary, summary_key
from app.core.database import get_db
from app.core.dates import get_today
from app.core.errors import AppError
from app.core.redis import get_redis
from app.inventory import services as inventory_services
from app.inventory.models import EntryBatchPick, InventoryItem
from app.inventory.reservations import compute_reservations
from app.inventory.schemas import EntryPicksUpdate
from app.meal_plans.models import MealPlan, MealPlanEntry
from app.meal_plans.schemas import (
    CalendarEntryRead,
    DailySummaryRead,
    EntryCompleteRead,
    EntryUncompleteRead,
    MacroSummary,
    MealPlanCommitRequest,
    MealPlanCreate,
    MealPlanDraft,
    MealPlanEntryCreate,
    MealPlanEntryRead,
    MealPlanListItem,
    MealPlanRead,
    QuickLogCreate,
    RestockResult,
    ShortfallItem,
)
from app.meal_plans.services import (
    expand_plan_range,
    get_or_create_default_plan,
    meal_type_sort_key,
)
from app.nutrition.models import UserNutritionGoal
from app.recipes.models import Recipe, RecipeIngredient, RecipeVariant
from app.recipes.services import recipe_visible_to
from app.users.models import User

router = APIRouter(prefix="/meal-plans", tags=["meal-plans"])


@router.post("/generate", response_model=MealPlanDraft)
async def generate_meal_plan_endpoint(
    payload: MealPlanGenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
) -> dict:
    """AI 排布周计划 → 返回**草稿**(不落库)。用户预览确认后再调 /generate/commit。
    无可用菜谱 400; AI 失败 502。阶段A 仅支持 recipe_source='existing'。
    """
    start = payload.start_date or today
    try:
        return await generate_meal_plan(
            db, user, start_date=start, days=payload.days,
            meals=payload.meals, free_text=payload.free_text,
            ingredient_source=payload.ingredient_source,
            recipe_source=payload.recipe_source, language=payload.language,
        )
    except EmptyRecipeCatalogError as e:
        raise AppError(400, e.code, str(e)) from e
    except (AiError, RecipeValidationError) as e:
        raise AppError(
            502, "ai.unavailable", "AI generation is temporarily unavailable"
        ) from e


@router.post("/generate/commit", response_model=MealPlanRead, status_code=201)
async def commit_meal_plan_draft(
    payload: MealPlanCommitRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> MealPlan:
    """确认草稿 → 把(用户已调整的)餐次**追加**进目标计划。
    target_plan_id=None → 新建 ai_generated 计划; 否则追加进该计划(校验归属)。
    校验每个 variant 对用户可见(防越权引用); 追加不清空原有 entries。
    """
    start = payload.start_date

    # 1) 目标计划: 追加进已有 / 新建
    if payload.target_plan_id is not None:
        plan = await _get_owned_plan(db, payload.target_plan_id, user)
    else:
        end = start + timedelta(days=max(e.day_offset for e in payload.entries))
        plan = MealPlan(
            user_id=user.id, start_date=start, end_date=end,
            plan_type="ai_generated",
        )
        db.add(plan)
        await db.flush()

    # 2) 校验已有做法的 variant 对用户可见(global 或本人私有)
    existing_ids = {e.recipe_variant_id for e in payload.entries if e.new_recipe is None}
    missing = await _invisible_variants(db, user, existing_ids)
    if missing:
        raise AppError(
            400, "meal_plan.variants_not_visible",
            f"Recipe variants not visible: {sorted(missing)}", ids=sorted(missing),
        )

    # 3) 逐条追加 entry; new_recipe → 现在才落库(去重食材 + 建菜谱), 按需撑大日期范围
    affected: set[date] = set()
    try:
        for e in payload.entries:
            if e.new_recipe is not None:
                variant_id = await persist_new_recipe(
                    db, user, e.new_recipe.model_dump(), language=payload.language
                )
            elif e.recipe_variant_id is not None:
                variant_id = e.recipe_variant_id
            else:
                raise AppError(
                    400, "meal_plan.entry_source_required",
                    "Each entry needs recipe_variant_id or new_recipe",
                )
            sched = start + timedelta(days=e.day_offset)
            expand_plan_range(plan, sched)
            db.add(MealPlanEntry(
                meal_plan_id=plan.id,
                scheduled_date=sched,
                meal_type=e.meal_type,
                recipe_variant_id=variant_id,
                servings=e.servings,
            ))
            affected.add(sched)
    except RecipeValidationError as ex:
        raise AppError(400, "ai.draft_invalid", str(ex)) from ex

    await db.commit()

    loaded = (await db.execute(
        select(MealPlan)
        .where(MealPlan.id == plan.id)
        .options(selectinload(MealPlan.entries))
    )).scalar_one()
    await invalidate_summary(redis, user.id, *affected)
    return loaded


def _dates_in(start: date, end: date) -> list[date]:
    """start..end(含两端)的每一天 —— 多天计划失效缓存用。"""
    n = (end - start).days
    return [start + timedelta(days=i) for i in range(n + 1)]


async def _get_owned_plan(
    db: AsyncSession, plan_id: int, user: User, *, with_entries: bool = False
) -> MealPlan:
    """取计划并校验归属(P4-3): 不是当前用户的 → 404(不泄漏存在性)。"""
    stmt = select(MealPlan).where(MealPlan.id == plan_id)
    if with_entries:
        stmt = stmt.options(selectinload(MealPlan.entries))
    plan = (await db.execute(stmt)).scalar_one_or_none()
    if plan is None or plan.user_id != user.id:
        raise AppError(404, "meal_plan.not_found", f"Meal plan {plan_id} not found", id=plan_id)
    return plan


def _sorted_entries(plan: MealPlan) -> list[MealPlanEntry]:
    """按 (日期, 餐次自定义序, sort_order) 排序 —— 不能靠 meal_type 字母序。"""
    return sorted(
        plan.entries,
        key=lambda e: (e.scheduled_date, meal_type_sort_key(e.meal_type), e.sort_order),
    )


async def _get_owned_entry(
    db: AsyncSession, plan_id: int, entry_id: int, user: User, *, lock: bool = False
) -> MealPlanEntry:
    """取 entry 并校验归属(经 plan 关联 user)。

    lock=True: 行锁(SELECT ... FOR UPDATE)。完成 / 撤销完成用 —— 双击或并发请求时,
    第二个请求会等第一个提交后再读到最新的 is_completed, 不会重复扣库存 / 重复回补。
    """
    plan = await _get_owned_plan(db, plan_id, user)
    stmt = select(MealPlanEntry).where(MealPlanEntry.id == entry_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    entry = (await db.execute(stmt)).scalar_one_or_none()
    if entry is None or entry.meal_plan_id != plan.id:
        raise AppError(
            404, "meal_plan.entry_not_found", f"Meal entry {entry_id} not found", id=entry_id
        )
    return entry


async def _invisible_variants(db: AsyncSession, user: User, ids) -> set[int]:
    """返回 ids 里当前用户**看不见**(不存在, 或是别人的私有菜谱)的 variant id。

    排餐的三个入口(手动加餐 / quick-log / AI 确认)共用 —— 之前前两个只查存在,
    能把别人私有菜谱排进自己的计划, 菜名和营养随后出现在自己的日历和每日汇总里。
    """
    ids = {i for i in ids if i is not None}
    if not ids:
        return set()
    visible = set((await db.execute(
        select(RecipeVariant.id)
        .join(Recipe, Recipe.id == RecipeVariant.recipe_id)
        .where(RecipeVariant.id.in_(ids), recipe_visible_to(user.id))
    )).scalars().all())
    return ids - visible


# ---------- 计划 CRUD ----------

@router.post("", response_model=MealPlanRead, status_code=201)
async def create_plan(
    payload: MealPlanCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MealPlanRead:
    if payload.end_date < payload.start_date:
        raise AppError(
            422, "validation.date_range_inverted", "end_date must not be before start_date"
        )

    plan = MealPlan(
        user_id=user.id, name=payload.name,
        start_date=payload.start_date, end_date=payload.end_date,
        plan_type=payload.plan_type, is_template=payload.is_template,
    )
    db.add(plan)
    await db.commit()
    await db.refresh(plan)
    return MealPlanRead.model_validate(
        {**plan.__dict__, "entries": []}
    )


@router.get("", response_model=list[MealPlanListItem])
async def list_plans(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
) -> list[MealPlan]:
    # 保证用户永远有一个默认 plan(Quick Log): 没有就建, 幂等。
    # 前端删不了默认 plan(见 delete_plan 守卫), 但历史用户可能没有, 这里兜底。
    await get_or_create_default_plan(db, user.id, today=today)
    await db.commit()
    stmt = (
        select(MealPlan)
        .where(MealPlan.user_id == user.id)
        .order_by(MealPlan.start_date.desc())
        .offset(skip).limit(limit)
    )
    return list((await db.execute(stmt)).scalars().all())


# ---------- 每日营养汇总(静态路径, 必须在 /{plan_id} 之前注册) ----------
# ⚠️ 路由顺序: /daily-summary 是静态路径, 若排在 /{plan_id:int} 之后本可匹配,
#    但用 {plan_id:int} 约束后动态路由只吃整数, 静态路径不会被遮蔽。双保险。

@router.get("/entries", response_model=list[CalendarEntryRead])
async def list_entries_in_range(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    start: date = Query(...),
    end: date = Query(...),
) -> list[CalendarEntryRead]:
    """日历视图数据源: 某用户在 [start, end] 内、跨所有 plan 的餐次。

    一次查询带出菜名(join recipe/variant), 前端各视图(天/周/月)共用。
    无 N+1: 单查询 join。按日期→餐次序→sort_order 排序。
    """
    if end < start:
        raise AppError(422, "validation.date_range_inverted", "end must not be before start")
    if (end - start).days > 400:
        raise AppError(
            422, "validation.date_range_too_large",
            "Date range too large (max 400 days)", max_days=400,
        )
    stmt = (
        select(
            MealPlanEntry.id, MealPlan.id,
            MealPlanEntry.scheduled_date, MealPlanEntry.meal_type,
            MealPlanEntry.sort_order, MealPlanEntry.recipe_variant_id,
            Recipe.id, Recipe.name, RecipeVariant.name,
            MealPlanEntry.servings, MealPlanEntry.is_completed,
        )
        .join(MealPlan, MealPlanEntry.meal_plan_id == MealPlan.id)
        .join(RecipeVariant, RecipeVariant.id == MealPlanEntry.recipe_variant_id)
        .join(Recipe, Recipe.id == RecipeVariant.recipe_id)
        .where(
            MealPlan.user_id == user.id,
            MealPlanEntry.scheduled_date >= start,
            MealPlanEntry.scheduled_date <= end,
        )
    )
    rows = (await db.execute(stmt)).all()
    items = [
        CalendarEntryRead(
            id=r[0], plan_id=r[1], scheduled_date=r[2], meal_type=r[3],
            sort_order=r[4], recipe_variant_id=r[5], recipe_id=r[6],
            recipe_name=r[7], variant_name=r[8], servings=r[9], is_completed=r[10],
        )
        for r in rows
    ]
    # 排序: 日期 → 餐次自定义序 → sort_order
    items.sort(key=lambda e: (e.scheduled_date, meal_type_sort_key(e.meal_type), e.sort_order))
    return items


@router.get("/daily-summary", response_model=DailySummaryRead)
async def daily_summary(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    date_: date = Query(..., alias="date"),  # 必填, URL 里叫 date
) -> DailySummaryRead:
    # ── Cache-Aside: 先查缓存, 命中直接返回, 跳过下面的查询+聚合 ──
    cache_key = summary_key(user.id, date_)
    cached = await cache_get(redis, cache_key)   # Redis 出错会返回 None(降级)
    if cached is not None:
        return DailySummaryRead.model_validate(cached)   # 命中: 反序列化直接返回

    # ── 未命中: 走原有的查询 + 聚合 ──
    stmt = (
        select(MealPlanEntry)
        .join(MealPlan, MealPlanEntry.meal_plan_id == MealPlan.id)
        .where(MealPlan.user_id == user.id, MealPlanEntry.scheduled_date == date_)
        .options(selectinload(MealPlanEntry.recipe_variant))
    )
    entries = list((await db.execute(stmt)).scalars().all())

    sums: dict[str, Decimal | None] = {
        "calories": Decimal("0"), "protein": Decimal("0"),
        "carbs": Decimal("0"), "fat": Decimal("0"),
    }
    variant_fields = {
        "calories": "total_calories", "protein": "total_protein_g",
        "carbs": "total_carbs_g", "fat": "total_fat_g",
    }
    for e in entries:
        v = e.recipe_variant
        for key, col in variant_fields.items():
            if sums[key] is None:
                continue
            val = getattr(v, col)
            if val is None:
                sums[key] = None
            else:
                sums[key] += val * e.servings

    goal = (await db.execute(
        select(UserNutritionGoal).where(UserNutritionGoal.user_id == user.id)
    )).scalar_one_or_none()

    def macro(consumed, target):
        pct = None
        if consumed is not None and target is not None and target != 0:
            pct = (consumed / target * Decimal("100")).quantize(Decimal("0.1"))
        return MacroSummary(consumed=consumed, target=target, percent=pct)

    result = DailySummaryRead(
        date=date_,
        entry_count=len(entries),
        calories=macro(sums["calories"], goal.daily_calories if goal else None),
        protein_g=macro(sums["protein"], goal.daily_protein_g if goal else None),
        carbs_g=macro(sums["carbs"], goal.daily_carbs_g if goal else None),
        fat_g=macro(sums["fat"], goal.daily_fat_g if goal else None),
        has_goal=goal is not None,
    )

    # ── 算完存缓存(存不了不影响返回); 序列化成 JSON 友好格式 ──
    await cache_set(redis, cache_key, result.model_dump(mode="json"))
    return result


# ---------- 快捷记录(记录型用户, 无感 default plan) ----------

@router.post("/quick-log", response_model=MealPlanEntryRead, status_code=201)
async def quick_log(
    payload: QuickLogCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
    redis: Redis = Depends(get_redis),
) -> MealPlanEntry:
    if await _invisible_variants(db, user, [payload.recipe_variant_id]):
        raise AppError(
            404, "recipe_variant.not_found",
            f"Recipe variant {payload.recipe_variant_id} not found",
            id=payload.recipe_variant_id,
        )

    d = payload.scheduled_date or today

    plan = await get_or_create_default_plan(db, user.id, today=today)
    expand_plan_range(plan, d)

    entry = MealPlanEntry(
        meal_plan_id=plan.id,
        scheduled_date=d,
        meal_type=payload.meal_type,
        recipe_variant_id=payload.recipe_variant_id,
        servings=payload.servings,
        sort_order=0,
        notes=payload.notes,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    await invalidate_summary(redis, user.id, d)   # 该天营养变了 → 失效缓存
    return entry


# ---------- 单个计划(动态路径, {plan_id:int} 只匹配整数, 避免遮蔽静态路径) ----------

@router.get("/{plan_id:int}", response_model=MealPlanRead)
async def get_plan(
    plan_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MealPlanRead:
    plan = await _get_owned_plan(db, plan_id, user, with_entries=True)
    return MealPlanRead.model_validate({
        **plan.__dict__,
        "entries": [
            MealPlanEntryRead.model_validate(e) for e in _sorted_entries(plan)
        ],
    })


@router.delete("/{plan_id:int}", response_model=RestockResult)
async def delete_plan(
    plan_id: int,
    restock: bool = Query(False, description="计划里已完成的餐次是否退回库存(A5)"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> dict:
    """删除计划。restock=true 时先把其中已完成餐次扣掉的库存退回原批次(同事务)。
    前端在计划里有已完成餐次时统一问一次用户(A5)。
    """
    plan = await _get_owned_plan(db, plan_id, user, with_entries=True)
    # 默认 plan(Quick Log)是系统级收纳计划, 不可删除(前端也不显示删除按钮, 这里硬兜底)
    if plan.plan_type == "default":
        raise AppError(
            400, "meal_plan.default_undeletable", "The default plan (Quick Log) cannot be deleted"
        )
    days = _dates_in(plan.start_date, plan.end_date)   # 删前记下覆盖的天

    losses: list[dict] = []
    if restock:
        # 必须在删之前退: 删 entry 后流水的 source_entry_id 会被置空, 就找不到了
        for e in plan.entries:
            if e.is_completed:
                losses += await inventory_services.restock_for_entry(db, user.id, e)
    losses = _merge_losses(losses)
    unrestorable = await inventory_services.describe_losses(db, losses)

    await db.delete(plan)
    await db.commit()
    await invalidate_summary(redis, user.id, *days)
    return {"unrestorable": unrestorable}


def _merge_losses(losses: list[dict]) -> list[dict]:
    """多个餐次退不回去的部分按食材合并。"""
    merged: dict[int, Decimal] = {}
    for x in losses:
        merged[x["ingredient_id"]] = merged.get(x["ingredient_id"], Decimal("0")) + x["amount"]
    return [{"ingredient_id": i, "amount": a} for i, a in sorted(merged.items())]


# ---------- 计划里的 entry ----------

@router.post("/{plan_id:int}/entries", response_model=MealPlanEntryRead, status_code=201)
async def add_entry(
    plan_id: int,
    payload: MealPlanEntryCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> MealPlanEntry:
    plan = await _get_owned_plan(db, plan_id, user)

    # 日期超出 plan 范围 → 自动扩展(与 quick-log 一致, 统一排餐行为)
    expand_plan_range(plan, payload.scheduled_date)

    if await _invisible_variants(db, user, [payload.recipe_variant_id]):
        raise AppError(
            404, "recipe_variant.not_found",
            f"Recipe variant {payload.recipe_variant_id} not found",
            id=payload.recipe_variant_id,
        )

    entry = MealPlanEntry(
        meal_plan_id=plan.id,
        scheduled_date=payload.scheduled_date,
        meal_type=payload.meal_type,
        recipe_variant_id=payload.recipe_variant_id,
        servings=payload.servings,
        sort_order=payload.sort_order,
        notes=payload.notes,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    await invalidate_summary(redis, user.id, payload.scheduled_date)  # 失效该天
    return entry


@router.delete("/{plan_id:int}/entries/{entry_id}", response_model=RestockResult)
async def delete_entry(
    plan_id: int,
    entry_id: int,
    restock: bool = Query(False, description="已完成的餐次是否把扣掉的库存退回(A5)"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> dict:
    """删除餐次。已完成的餐次由前端问用户: 删除并退回库存(restock=true) / 只删记录。
    退回必须在删除之前做(删后流水的 source_entry_id 置空)。
    """
    entry = await _get_owned_entry(db, plan_id, entry_id, user, lock=True)
    affected_date = entry.scheduled_date          # 删前记下日期(删后取不到)

    losses: list[dict] = []
    if restock and entry.is_completed:
        losses = await inventory_services.restock_for_entry(db, user.id, entry)
    unrestorable = await inventory_services.describe_losses(db, losses)

    await db.delete(entry)
    await db.commit()
    await invalidate_summary(redis, user.id, affected_date)  # 失效该天
    return {"unrestorable": unrestorable}


@router.patch("/{plan_id:int}/entries/{entry_id}/complete", response_model=EntryCompleteRead)
async def complete_entry(
    plan_id: int,
    entry_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
    redis: Redis = Depends(get_redis),
) -> EntryCompleteRead:
    """标记完成 + 按 FEFO 扣减库存(同事务)。
    库存不足不阻止完成(I1/决策①): 短缺只作为信息返回。
    """
    entry = await _get_owned_entry(db, plan_id, entry_id, user, lock=True)

    if entry.is_completed:
        return EntryCompleteRead(
            entry=MealPlanEntryRead.model_validate(entry),
            shortfalls=[],
        )

    entry.is_completed = True
    entry.completed_at = datetime.now(UTC)

    shortfalls = await inventory_services.deduct_for_entry(db, user.id, entry, today=today)

    await db.commit()
    await db.refresh(entry)
    await invalidate_summary(redis, user.id, entry.scheduled_date)  # 失效该天

    return EntryCompleteRead(
        entry=MealPlanEntryRead.model_validate(entry),
        shortfalls=[ShortfallItem(**s) for s in shortfalls],
    )


@router.patch(
    "/{plan_id:int}/entries/{entry_id}/uncomplete", response_model=EntryUncompleteRead
)
async def uncomplete_entry(
    plan_id: int,
    entry_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> dict:
    """撤销完成 + 把完成时扣的库存退回原批次(同事务, I2)。
    幂等: 未完成的 entry 直接返回, 不重复回补。原批次已删的部分退不回去, 在响应里提示(A5)。
    """
    entry = await _get_owned_entry(db, plan_id, entry_id, user, lock=True)

    if not entry.is_completed:
        return {"entry": entry, "unrestorable": []}   # 本就未完成, 无需回补

    entry.is_completed = False
    entry.completed_at = None

    losses = await inventory_services.restock_for_entry(db, user.id, entry)
    unrestorable = await inventory_services.describe_losses(db, losses)

    await db.commit()
    await db.refresh(entry)
    await invalidate_summary(redis, user.id, entry.scheduled_date)  # 失效该天

    return {"entry": MealPlanEntryRead.model_validate(entry), "unrestorable": unrestorable}


@router.put("/{plan_id:int}/entries/{entry_id}/picks", status_code=204)
async def set_entry_picks(
    plan_id: int,
    entry_id: int,
    payload: EntryPicksUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
) -> None:
    """A4: 设定某餐某食材用哪几批(按列表顺序取够, 不够的部分仍自动分配)。
    只能选「还没被其他餐次预留」的余量(本餐自己当前占的也算可选)。过期批次可手选。
    空列表 = 清掉手选, 恢复自动分配。整组替换, 不做增量。
    """
    entry = await _get_owned_entry(db, plan_id, entry_id, user)
    if entry.is_completed:
        raise AppError(
            400, "picks.entry_completed",
            "Meal already completed; batches can no longer be changed",
        )

    ids = payload.inventory_item_ids
    if len(set(ids)) != len(ids):
        raise AppError(400, "picks.duplicate_batch", "Duplicate batch in selection")

    in_recipe = (await db.execute(
        select(RecipeIngredient.id).where(
            RecipeIngredient.recipe_variant_id == entry.recipe_variant_id,
            RecipeIngredient.ingredient_id == payload.ingredient_id,
        ).limit(1)
    )).scalar_one_or_none()
    if in_recipe is None:
        raise AppError(400, "picks.ingredient_not_in_meal", "Ingredient is not used by this meal")

    if ids:
        items = {
            it.id: it for it in (await db.execute(
                select(InventoryItem).where(InventoryItem.id.in_(ids))
            )).scalars().all()
        }
        # 可选量 = 批次未预留 + 本餐当前从它取的(与前端显示同一口径)
        res = await compute_reservations(db, user.id, today=today)
        free = {b["batch_id"]: b["free"] for b in res["batches"]}
        own: dict[int, Decimal] = {}
        for e in res["entries"]:
            if e["entry_id"] != entry.id:
                continue
            for ln in e["lines"]:
                if ln["ingredient_id"] == payload.ingredient_id:
                    for a in ln["allocations"]:
                        own[a["batch_id"]] = own.get(a["batch_id"], Decimal("0")) + a["amount"]
        for bid in ids:
            it = items.get(bid)
            if (it is None or it.user_id != user.id
                    or it.ingredient_id != payload.ingredient_id):
                raise AppError(
                    400, "picks.batch_unavailable",
                    f"Batch {bid} is not available for this ingredient", id=bid,
                )
            if free.get(bid, Decimal("0")) + own.get(bid, Decimal("0")) <= 0:
                raise AppError(
                    400, "picks.batch_fully_reserved",
                    f"Batch {bid} is fully reserved by other meals", id=bid,
                )

    await db.execute(delete(EntryBatchPick).where(
        EntryBatchPick.entry_id == entry.id,
        EntryBatchPick.ingredient_id == payload.ingredient_id,
    ))
    for pos, bid in enumerate(ids):
        db.add(EntryBatchPick(
            entry_id=entry.id, ingredient_id=payload.ingredient_id,
            inventory_item_id=bid, position=pos,
        ))
    await db.commit()
