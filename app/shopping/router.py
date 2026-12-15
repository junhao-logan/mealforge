# app/shopping/router.py
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.dependencies import get_current_user
from app.core.database import get_db
from app.core.dates import get_today
from app.core.errors import AppError
from app.ingredients.access import ingredient_briefs
from app.inventory.reservations import attach_display_units
from app.meal_plans.models import MealPlan
from app.shopping.models import ShoppingList, ShoppingListItem
from app.shopping.schemas import (
    PreviewItem,
    ShoppingItemCreate,
    ShoppingItemPurchase,
    ShoppingListGenerate,
    ShoppingListItemRead,
    ShoppingListListItem,
    ShoppingListRead,
)
from app.shopping.services import (
    add_manual_item,
    close_sibling_items,
    compute_preview,
    generate_shopping_list,
    mark_item_purchased,
    regenerate_auto_items,
)
from app.users.models import User

router = APIRouter(prefix="/shopping-lists", tags=["shopping"])


async def _read_items(db: AsyncSession, items, user_id) -> list[dict]:
    """条目 → 响应 dict, 附带食材名与规范单位(A8)、该用户可选的单位(E5, 结算时选单位)
    和常用单位(I24, 按库存页同一规则显示「需 3 碗」)。"""
    briefs = await ingredient_briefs(
        db, [it.ingredient_id for it in items], units_for=user_id, with_units=True,
    )
    await attach_display_units(db, user_id, briefs)   # I24: 「需 3 碗」, 同库存页的常用单位(I22)
    out = []
    for it in items:
        d = ShoppingListItemRead.model_validate(it).model_dump()
        info = briefs.get(it.ingredient_id, {})
        d["ingredient_name"] = info.get("name")
        d["ingredient_name_i18n"] = info.get("name_i18n", {})
        d["unit"] = info.get("unit", "g")
        d["unit_options"] = info.get("unit_options", [])
        d["allowed_units"] = info.get("allowed_units", [])
        d["display_unit"] = info.get("display_unit", d["unit"])
        out.append(d)
    return out


async def _read_list(db: AsyncSession, sl: ShoppingList) -> dict:
    return {
        **ShoppingListListItem.model_validate(sl).model_dump(),
        "source_meal_plan_id": sl.source_meal_plan_id,
        "items": await _read_items(db, sl.items, sl.user_id),
    }


async def _get_owned_list(
    db: AsyncSession, list_id: int, user: User, *, with_items: bool = False
) -> ShoppingList:
    """取清单并校验归属: 不存在或非本人 → 404(不泄漏存在性)。"""
    stmt = select(ShoppingList).where(ShoppingList.id == list_id)
    if with_items:
        stmt = stmt.options(selectinload(ShoppingList.items))
    sl = (await db.execute(stmt)).scalar_one_or_none()
    if sl is None or sl.user_id != user.id:
        raise AppError(
            404, "shopping_list.not_found", f"Shopping list {list_id} not found", id=list_id
        )
    return sl


@router.post("", response_model=ShoppingListRead, status_code=201)
async def create_shopping_list(
    payload: ShoppingListGenerate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
) -> dict:
    """生成清单: 物化缺口为 auto 条目(快照)。窗口来自计划或显式日期。"""
    start, end = payload.start_date, payload.end_date
    if payload.source_meal_plan_id is not None:
        # 校验计划归属, 并在未显式给日期时从计划推导窗口
        plan = (await db.execute(
            select(MealPlan).where(MealPlan.id == payload.source_meal_plan_id)
        )).scalar_one_or_none()
        if plan is None or plan.user_id != user.id:
            raise AppError(
                404, "meal_plan.not_found",
                f"Meal plan {payload.source_meal_plan_id} not found",
                id=payload.source_meal_plan_id,
            )
        start = start or plan.start_date
        end = end or plan.end_date
    # 计划推导 + 显式日期混用时可能倒挂(如只给了晚于计划结束的 start), 否则撞 DB CHECK → 500
    if end < start:
        raise AppError(
            422, "validation.date_range_inverted", "end_date must not be before start_date"
        )

    sl = await generate_shopping_list(
        db, user.id, start, end,
        source_meal_plan_id=payload.source_meal_plan_id, name=payload.name, today=today,
    )
    await db.commit()
    # 重取(含条目): service 用 FK 插子行, sl.items 内存里未填充
    return await _read_list(db, await _get_owned_list(db, sl.id, user, with_items=True))


@router.get("", response_model=list[ShoppingListListItem])
async def list_shopping_lists(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ShoppingList]:
    stmt = (
        select(ShoppingList)
        .where(ShoppingList.user_id == user.id)
        .order_by(ShoppingList.created_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


@router.get("/preview", response_model=list[PreviewItem])
async def inventory_preview(
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
) -> list[dict]:
    """库存预扣视图(I6): 实际 + 预计剩余(可负)。默认今天起 7 天窗口。

    ⚠️ 必须定义在 GET /{list_id} 之前, 否则 "preview" 会被当成 list_id 匹配。
    """
    if start_date is None:
        start_date = today
    if end_date is None:
        end_date = start_date + timedelta(days=6)
    if end_date < start_date:
        raise AppError(
            422, "validation.date_range_inverted", "end_date must not be before start_date"
        )
    return await compute_preview(db, user.id, start_date, end_date, today=today)


@router.get("/{list_id}", response_model=ShoppingListRead)
async def get_shopping_list(
    list_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _read_list(db, await _get_owned_list(db, list_id, user, with_items=True))


@router.post("/{list_id}/regenerate", response_model=ShoppingListRead)
async def regenerate_shopping_list(
    list_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
) -> dict:
    """重算 auto 条目: 删未购 auto + 按新缺口重插; 保留已购与 manual。"""
    sl = await _get_owned_list(db, list_id, user)
    await regenerate_auto_items(db, sl, today=today)
    await db.commit()
    return await _read_list(db, await _get_owned_list(db, sl.id, user, with_items=True))


@router.delete("/{list_id}", status_code=204)
async def delete_shopping_list(
    list_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    sl = await _get_owned_list(db, list_id, user)
    await db.delete(sl)   # 条目走 CASCADE
    await db.commit()


async def _get_owned_item(
    db: AsyncSession, list_id: int, item_id: int, user: User
) -> ShoppingListItem:
    """取条目并校验归属(经清单关联 user)。"""
    sl = await _get_owned_list(db, list_id, user)
    item = await db.get(ShoppingListItem, item_id)
    if item is None or item.shopping_list_id != sl.id:
        raise AppError(
            404, "shopping_item.not_found", f"Shopping item {item_id} not found", id=item_id
        )
    return item


@router.post("/{list_id}/items", response_model=ShoppingListItemRead, status_code=201)
async def add_item(
    list_id: int,
    payload: ShoppingItemCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """手动加一条采购项(食材项或纯文本项)。"""
    sl = await _get_owned_list(db, list_id, user)
    item = await add_manual_item(db, sl, payload)   # A8: 已有同食材未购 manual 行则并入
    await db.commit()
    await db.refresh(item)
    return (await _read_items(db, [item], user.id))[0]


@router.patch(
    "/{list_id}/items/{item_id}/purchase", response_model=ShoppingListItemRead
)
async def purchase_item(
    list_id: int,
    item_id: int,
    payload: ShoppingItemPurchase,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
) -> dict:
    """打勾购买 → 入库项回流建批次(I9)。"""
    item = await _get_owned_item(db, list_id, item_id, user)
    if item.is_purchased:
        raise AppError(400, "shopping_item.already_purchased", "Item already purchased")
    # 入库项(关联了食材)必须填实际购买量, 否则无法建批次; 纯文本项(如厨房纸)不入库, 不用填
    needs_amount = item.add_to_inventory and item.ingredient_id is not None
    if needs_amount and payload.purchased_amount is None:
        raise AppError(
            422, "shopping_item.amount_required",
            "purchased_amount is required for items added to inventory",
        )

    await mark_item_purchased(
        db, item, user.id,
        purchased_amount=payload.purchased_amount,
        purchased_unit=payload.purchased_unit,
        location=payload.location,
        expires_at=payload.expires_at,
        today=today,
    )
    # A8: 同食材的其他未购行在界面上已合成一行, 一起标记已购(不重复入库)
    await close_sibling_items(db, item)
    await db.commit()
    await db.refresh(item)
    return (await _read_items(db, [item], user.id))[0]