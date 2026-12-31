# app/inventory/router.py
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.dates import get_today
from app.core.errors import AppError
from app.ingredients.access import ingredient_briefs
from app.inventory import services
from app.inventory.reservations import compute_reservations
from app.inventory.schemas import (
    InventoryBatchDelete,
    InventoryItemCreate,
    InventoryItemRead,
    InventoryItemUpdate,
    ReservationsRead,
)
from app.users.models import User

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.post("", response_model=InventoryItemRead, status_code=201)
async def create_inventory_item(
    payload: InventoryItemCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InventoryItemRead:
    """入库一个批次。service 建 item + 流水(同事务), 这里统一 commit。"""
    item = await services.create_inventory_item(db, user.id, payload)
    await db.commit()       # ← 事务在这里落定: item + 流水 一起生效
    await db.refresh(item)  # 刷新拿 DB 生成的 created_at/updated_at 等
    return item

@router.get("", response_model=list[InventoryItemRead])
async def list_inventory(
    include_empty: bool = Query(False, description="是否包含已用到 0 的批次(A6 默认隐藏)"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
) -> list[InventoryItemRead]:
    """列出我的库存(FEFO 序), 附带临期状态(I4, 查询时算)。
    A6: 用到 0 的批次保留在数据库(撤销完成 / 删餐退回原批次要用), 默认不返回。
    """
    items = await services.list_inventory_items(db, user.id, include_empty=include_empty)
    settings = get_settings()
    briefs = await ingredient_briefs(db, [item.ingredient_id for item in items])

    # ORM 对象 → Read schema, 并填入算出来的 expiry_status 与食材名 / 规范单位(非存储字段)
    return [
        InventoryItemRead.model_validate(item).model_copy(
            update={
                "expiry_status": services.compute_expiry_status(
                    item.expires_at, today, settings.inventory_expiry_warning_days
                ),
                "ingredient_name": briefs.get(item.ingredient_id, {}).get("name"),
                "ingredient_name_i18n": briefs.get(item.ingredient_id, {}).get("name_i18n", {}),
                "unit": briefs.get(item.ingredient_id, {}).get("unit", "g"),
            }
        )
        for item in items
    ]


@router.get("/reservations", response_model=ReservationsRead)
async def list_reservations(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
) -> dict:
    """库存预留视图(A4): 今天及以后所有未完成餐次对各批次的预留 + 每餐明细 + 缺口。
    读时模拟(手选优先, 其余 FEFO 且不用过期批次), 不落库。只读, 无副作用。
    """
    return await compute_reservations(db, user.id, today=today, with_units=True)


@router.post("/batch-delete", status_code=204)
async def batch_delete_inventory_items(
    payload: InventoryBatchDelete,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """一次删多个批次(I31, 库存页「全部删除」)。不记流水。
    有一个不存在或不是自己的就 404, 一批都不删。
    """
    missing = await services.delete_owned_items(db, user.id, payload.item_ids)
    if missing is not None:
        raise AppError(
            404, "inventory.item_not_found", f"Inventory item {missing} not found", id=missing
        )
    await db.commit()


@router.patch("/{item_id}", response_model=InventoryItemRead)
async def update_inventory_item(
    item_id: int,
    payload: InventoryItemUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InventoryItemRead:
    """手动修正批次(改量/补填过期日)。不记流水。"""
    item = await services.get_owned_item(db, user.id, item_id)
    if item is None:
        raise AppError(
            404, "inventory.item_not_found", f"Inventory item {item_id} not found", id=item_id
        )

    item = await services.update_inventory_item(db, item, payload)
    await db.commit()
    await db.refresh(item)
    return item


@router.delete("/{item_id}", status_code=204)
async def delete_inventory_item(
    item_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """删批次(录错/扔了一律直接删, 不记流水)。"""
    item = await services.get_owned_item(db, user.id, item_id)
    if item is None:
        raise AppError(
            404, "inventory.item_not_found", f"Inventory item {item_id} not found", id=item_id
        )

    await db.delete(item)
    await db.commit()