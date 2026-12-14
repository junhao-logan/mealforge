from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.core.database import get_db
from app.core.errors import AppError
from app.ingredients.access import (
    FUZZY_THRESHOLD,
    ensure_visible_ingredients,
    fuzzy_eligible,
    localized_sort_key,
    name_contains,
    name_match_rank,
    name_similar,
    normalize_name,
    similarity_distance,
    visible_to,
)
from app.ingredients.models import Ingredient, IngredientUnit
from app.ingredients.schemas import (
    IngredientCreate,
    IngredientRead,
    IngredientUnitCreate,
    IngredientUnitSize,
)
from app.ingredients.units import (
    MAX_CUSTOM_UNITS_PER_INGREDIENT,
    attach_custom_units,
    derive_amount_from_nutrition,
)
from app.inventory.models import InventoryTransaction
from app.users.models import User

router = APIRouter(prefix="/ingredients", tags=["ingredients"])

# 算「使用」的流水(I20): 入库 + 完成餐次扣减。撤销(meal_reversal / reversal_lost)不算
USAGE_REASONS = ("purchase", "meal_consumption")


def _last_used_subquery(user_id):
    """当前用户每个食材最后一次使用时间(I20)。
    读现有库存流水, 走 (user_id, ingredient_id, occurred_at) 复合索引, 不加表不迁移。"""
    return (
        select(
            InventoryTransaction.ingredient_id,
            func.max(InventoryTransaction.occurred_at).label("last_used_at"),
        )
        .where(
            InventoryTransaction.user_id == user_id,
            InventoryTransaction.reason.in_(USAGE_REASONS),
        )
        .group_by(InventoryTransaction.ingredient_id)
        .subquery("last_used")
    )


async def _list_recent_unfiltered(
    db: AsyncSession, user_id, base, skip: int, limit: int
) -> list[Ingredient]:
    """不搜索时的「最近使用」(I20), 结果与左连接 + ORDER BY 一样, 但不排序全表。

    一条 SQL 的写法要把全部可见食材(10 万级)连上使用时间再排序, 取前 50 也得全排。
    拆成两段: ① 用过的(流水 90 天保留, 最多几百个)按最后使用时间排;
    ② 不够一页再补没用过的, 按 id 倒序走主键索引, 取够即停。分页语义不变。"""
    last_used = _last_used_subquery(user_id)
    used_stmt = base.join(last_used, last_used.c.ingredient_id == Ingredient.id)
    used = list((await db.execute(
        used_stmt.order_by(last_used.c.last_used_at.desc(), Ingredient.id.desc())
        .offset(skip).limit(limit)
    )).scalars().all())
    if len(used) == limit:
        return used

    # ② 的偏移: 本页已有用过的 → 从头补; 整页越过了用过的 → 减掉用过的总数
    if used:
        unused_skip = 0
    else:
        n_used = (await db.execute(
            select(func.count()).select_from(used_stmt.subquery())
        )).scalar_one()
        unused_skip = max(skip - n_used, 0)
    unused = (await db.execute(
        base.outerjoin(last_used, last_used.c.ingredient_id == Ingredient.id)
        .where(last_used.c.ingredient_id.is_(None))
        .order_by(Ingredient.id.desc())
        .offset(unused_skip).limit(limit - len(used))
    )).scalars().all()
    return used + list(unused)


@router.get("", response_model=list[IngredientRead])
async def list_ingredients(
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    # 分页: offset/limit 风格。limit 设上限 100 防止一次拉爆
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    # name 过滤: 可选, 规范名或任一译名包含该词(D-P6); 一条都没有时英文词走拼写容错
    name: str | None = Query(None, min_length=1),
    # 排序: 'recent'(最近使用, I20) / 'name'(字母 A-Z); 其他/缺省 = id 升序(旧行为)
    sort: str | None = Query(None),
    # 范围: 'mine'(只看自己建的) / 'all'(缺省, 可见性过滤)
    scope: str | None = Query(None),
    # 界面语言(I18N-3): sort=name 时按该语言的译名排, 没译名的按规范名
    lang: str | None = Query(None, max_length=10, pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$"),
) -> list[Ingredient]:
    if scope == "mine":
        # 我的食物: 只看自己创建的(不论可见性)
        stmt = select(Ingredient).where(Ingredient.created_by_user_id == user.id)
    else:
        # 全部食物: 可见性过滤(I11) —— global 的 + 自己建的私有
        stmt = select(Ingredient).where(visible_to(user.id))

    base = stmt
    if name:
        # 包含匹配(D-P6), 走 search_text 的 trigram 索引; 完全相同 > 开头 > 包含, 再按所选排序
        stmt = stmt.where(name_contains(name)).order_by(name_match_rank(name))

    # 排序(补 id 兜底保证全序稳定分页)
    if sort == "recent" and not name:
        # 打开弹窗的默认请求: 拆两段查, 不对全部可见食材排序(I20)
        rows = await _list_recent_unfiltered(db, user.id, stmt, skip, limit)
    else:
        if sort == "recent":
            # 最近使用(I20): 用过的按最后入库 / 餐次扣减时间倒序; 没用过的排后面, 按 id 倒序。
            # 搜索时候选已被 trigram 索引缩小, 直接左连接排序即可
            last_used = _last_used_subquery(user.id)
            stmt = stmt.outerjoin(last_used, last_used.c.ingredient_id == Ingredient.id).order_by(
                last_used.c.last_used_at.desc().nulls_last(), Ingredient.id.desc()
            )
        elif sort == "name":
            # 字母序; 带 lang 时按该语言的译名(I18N-3)
            stmt = stmt.order_by(localized_sort_key(lang).asc(), Ingredient.id.asc())
        else:
            stmt = stmt.order_by(Ingredient.id)                 # 缺省: id 升序(旧行为)
        rows = list((await db.execute(stmt.offset(skip).limit(limit))).scalars().all())

    if name and not rows and skip == 0 and fuzzy_eligible(name):
        # 拼写容错兜底(D-P6): 一条都没搜到才启用, 按相似度排; 响应头告诉前端「这是相近结果」
        await db.execute(select(func.set_config(
            "pg_trgm.word_similarity_threshold", str(FUZZY_THRESHOLD), True   # 仅本事务
        )))
        fuzzy = (
            base.where(name_similar(name))
            .order_by(similarity_distance(name), Ingredient.id)
            .limit(limit)
        )
        rows = list((await db.execute(fuzzy)).scalars().all())
        if rows:
            response.headers["X-Search-Mode"] = "fuzzy"
    await attach_custom_units(db, user.id, rows)    # 多单位(E1): 内置 + 本人的自定义单位
    return rows


@router.post("", response_model=IngredientRead, status_code=201)
async def create_ingredient(
    payload: IngredientCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Ingredient:
    """创建私有食材(I11): source/visibility/归属由服务端固定, 客户端不可指定。"""
    # A2: 单位本位食材(规范单位非 g/ml)—— 规范单位即其唯一单位, 无克换算:
    #   default_unit 对齐规范单位, grams_per_unit=1(不使用)。
    #   质量食材(g/ml)保留前端传入的展示单位 + 克换算。
    basis_unit = payload.nutrition_basis_unit
    is_mass = basis_unit in ("g", "ml")
    ing = Ingredient(
        name=payload.name,
        name_normalized=normalize_name(payload.name),
        category=payload.category,
        per_100g_calories=payload.per_100g_calories,
        per_100g_protein=payload.per_100g_protein,
        per_100g_carbs=payload.per_100g_carbs,
        per_100g_fat=payload.per_100g_fat,
        # 展示单位填成另一个 g/ml(前端不传时默认 'g')没有意义, 对齐规范单位(E1)
        default_unit=(
            payload.default_unit
            if is_mass and payload.default_unit not in ("g", "ml")
            else basis_unit
        ),
        grams_per_unit=(payload.grams_per_unit if is_mass else Decimal("1")),
        nutrition_basis_amount=payload.nutrition_basis_amount,
        nutrition_basis_unit=basis_unit,
        shelf_life_days=payload.shelf_life_days,
        source="user",
        visibility="private",
        created_by_user_id=user.id,
    )
    db.add(ing)
    await db.commit()
    await db.refresh(ing)
    ing.custom_units = []       # 刚建的食材还没有自定义单位(E1)
    return ing


async def _visible_ingredient(db: AsyncSession, user: User, ingredient_id: int) -> Ingredient:
    """取一个当前用户看得见的食材(已挂好自定义单位), 不可见 → 404。"""
    return (await ensure_visible_ingredients(db, user.id, [ingredient_id]))[ingredient_id]


def _unit_size(ing: Ingredient, payload: IngredientUnitSize) -> tuple[Decimal, str, dict | None]:
    """按请求算出单位大小(规范单位量) + 怎么定义的 + 原样留存的营养。加单位(E1)和改大小(E4)共用。"""
    if payload.nutrition is not None:
        nutrition = payload.nutrition.model_dump()
        amount = derive_amount_from_nutrition(
            ing, nutrition, accept_mismatch=payload.accept_mismatch
        )
        defined_by = "nutrition"
        entered = {k: (None if v is None else float(v)) for k, v in nutrition.items()}
    else:
        amount, defined_by, entered = payload.amount_in_canonical, "amount", None
    amount = round(amount, 6)
    if amount <= 0:     # 极小的反推值四舍五入后可能是 0
        raise AppError(
            422, "ingredient.unit_needs_amount",
            f"Cannot derive the unit size of '{ing.name}' from nutrition; give the amount instead",
            name=ing.name, name_i18n=ing.name_i18n or {},
        )
    return amount, defined_by, entered


@router.post("/{ingredient_id}/units", response_model=IngredientRead, status_code=201)
async def add_ingredient_unit(
    ingredient_id: int,
    payload: IngredientUnitCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Ingredient:
    """给看得见的食材加一个私人单位(E1, D-E1), 内置食材也行 —— 只有自己看得到。
    返回更新后的食材(带全部可选单位), 前端直接替换。"""
    ing = await _visible_ingredient(db, user, ingredient_id)
    unit = payload.unit
    if unit in ing.allowed_units:
        raise AppError(
            409, "ingredient.unit_exists",
            f"Ingredient '{ing.name}' already has unit '{unit}'",
            name=ing.name, name_i18n=ing.name_i18n or {}, unit=unit,
        )
    mine = [u for u in ing.custom_units if u.created_by_user_id == user.id]
    if len(mine) >= MAX_CUSTOM_UNITS_PER_INGREDIENT:
        raise AppError(
            422, "ingredient.unit_limit",
            f"At most {MAX_CUSTOM_UNITS_PER_INGREDIENT} custom units per ingredient",
            max=MAX_CUSTOM_UNITS_PER_INGREDIENT,
        )

    amount, defined_by, entered = _unit_size(ing, payload)
    db.add(IngredientUnit(
        ingredient_id=ing.id, unit=unit, amount_in_canonical=amount,
        defined_by=defined_by, entered_nutrition=entered, created_by_user_id=user.id,
    ))
    await db.commit()
    return await _visible_ingredient(db, user, ingredient_id)


async def _own_unit(
    db: AsyncSession, user: User, ingredient_id: int, unit_id: int
) -> IngredientUnit:
    """自己加的那个单位; 内置单位和别人的单位一律 404(不泄漏存在性)。"""
    row = (await db.execute(
        select(IngredientUnit).where(
            IngredientUnit.id == unit_id,
            IngredientUnit.ingredient_id == ingredient_id,
            IngredientUnit.created_by_user_id == user.id,
        )
    )).scalar_one_or_none()
    if row is None:
        raise AppError(404, "ingredient.unit_not_found", f"Unit {unit_id} not found", id=unit_id)
    return row


@router.patch("/{ingredient_id}/units/{unit_id}", response_model=IngredientRead)
async def update_ingredient_unit(
    ingredient_id: int,
    unit_id: int,
    payload: IngredientUnitSize,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Ingredient:
    """改自己加的单位的大小(E4), 可换填法(填量 ↔ 填营养), 校验同添加。只改大小不改名:
    库存「按常用单位显示」(E3 / I22) 按单位名记, 改名会让显示悄悄退回规范单位。
    历史库存 / 配方存的是规范单位量和当时的输入原文, 不受影响(D5 快照);
    按这个单位显示的库存会按新大小重新折算。"""
    ing = await _visible_ingredient(db, user, ingredient_id)
    row = await _own_unit(db, user, ingredient_id, unit_id)
    row.amount_in_canonical, row.defined_by, row.entered_nutrition = _unit_size(ing, payload)
    await db.commit()
    return await _visible_ingredient(db, user, ingredient_id)


@router.delete("/{ingredient_id}/units/{unit_id}", response_model=IngredientRead)
async def delete_ingredient_unit(
    ingredient_id: int,
    unit_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Ingredient:
    """删自己加的单位。历史库存 / 配方存的是规范单位量, 不受影响(D5 快照)。
    内置单位和别人的单位一律 404(不泄漏存在性)。"""
    await _visible_ingredient(db, user, ingredient_id)
    row = await _own_unit(db, user, ingredient_id, unit_id)
    await db.delete(row)
    await db.commit()
    return await _visible_ingredient(db, user, ingredient_id)