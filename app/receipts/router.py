# app/receipts/router.py
"""小票导入(I25): 识别(草稿)→ 确认(存小票 + 入库), 以及我的小票列表 / 详情 / 删除。"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.dates import get_today
from app.core.errors import AppError
from app.receipts import services
from app.receipts.models import Receipt
from app.receipts.schemas import ProductSearch, ReceiptCreate, ReceiptDraft, ReceiptRead
from app.users.models import User

router = APIRouter(prefix="/receipts", tags=["receipts"])

# 文件头魔数 → MIME。不信客户端给的 Content-Type(iOS 有时给 application/octet-stream)。
_SIGNATURES: list[tuple[bytes, int, str]] = [
    (b"\xff\xd8\xff", 0, "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", 0, "image/png"),
    (b"%PDF-", 0, "application/pdf"),
    (b"WEBP", 8, "image/webp"),
    (b"ftypheic", 4, "image/heic"),
    (b"ftypheix", 4, "image/heic"),
    (b"ftypmif1", 4, "image/heif"),
    (b"ftyphevc", 4, "image/heif"),
]


def sniff_mime(head: bytes) -> str | None:
    for magic, offset, mime in _SIGNATURES:
        if head[offset:offset + len(magic)] == magic:
            return mime
    return None


def _too_large(limit: int) -> AppError:
    mb = limit // (1024 * 1024)
    return AppError(
        413, "receipt.file_too_large", f"Receipt upload is larger than {mb} MB", max_mb=mb,
    )


async def _read_upload(file: UploadFile) -> tuple[bytes, str]:
    limit = get_settings().receipt_max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise _too_large(limit)
    mime = sniff_mime(data[:16])
    if mime is None:
        raise AppError(
            415, "receipt.unsupported_file", "Upload a JPEG, PNG, WebP, HEIC image or a PDF"
        )
    return data, mime


async def _read_uploads(files: list[UploadFile]) -> list[tuple[bytes, str]]:
    """同一张小票的几张图(I35)。先看张数和总大小, 再逐张判断类型。"""
    settings = get_settings()
    if len(files) > settings.receipt_max_files:
        raise AppError(
            422, "receipt.too_many_files",
            f"At most {settings.receipt_max_files} files per receipt",
            max=settings.receipt_max_files,
        )
    read: list[tuple[bytes, str]] = []
    for f in files:
        read.append(await _read_upload(f))
        if sum(len(data) for data, _ in read) > settings.receipt_max_total_bytes:
            raise _too_large(settings.receipt_max_total_bytes)
    return read


@router.post("/parse", response_model=ReceiptDraft)
async def parse_receipt(
    file: list[UploadFile] = File(...),
    lang: str | None = Query(None, max_length=10, pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    today: date = Depends(get_today),
) -> ReceiptDraft:
    """上传小票照片 / PDF → 草稿(不落库)。原图只在内存里, 识别完即丢。
    同一张小票可以分几张图传(file 字段重复, I35), 只算 1 次。"""
    files = await _read_uploads(file)
    try:
        return await services.parse_receipt(db, user, files, language=lang, today=today)
    except services.ReceiptAiError as e:
        raise AppError(
            502, "ai.unavailable", "AI generation is temporarily unavailable"
        ) from e


@router.post("", response_model=ReceiptRead, status_code=201)
async def create_receipt(
    payload: ReceiptCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Receipt:
    """确认草稿: 存小票 + 勾选的食物行入库, 同一事务(任何一行失败整张不存)。"""
    receipt = await services.create_receipt(db, user, payload)
    await db.commit()
    return await _own_receipt(db, user, receipt.id)


@router.get("", response_model=list[ReceiptRead])
async def list_receipts(
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Receipt]:
    """我的小票, 购买日期新的在前(没日期的按录入时间)。"""
    rows = await db.execute(
        select(Receipt).where(Receipt.user_id == user.id)
        .order_by(Receipt.purchased_at.desc().nulls_last(), Receipt.id.desc())
        .limit(limit)
    )
    return list(rows.scalars().all())


@router.get("/products", response_model=ProductSearch)
async def search_products(
    q: str = Query(min_length=1, max_length=100),
    brand: str = Query("", max_length=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProductSearch:
    """核对页搜包装商品(USDA 品牌库 + 通用库), 选中即带营养和包装大小(I32)。"""
    return ProductSearch(items=await services.search_products(db, user, q, brand))


async def _own_receipt(db: AsyncSession, user: User, receipt_id: int) -> Receipt:
    receipt = (await db.execute(
        select(Receipt).where(Receipt.id == receipt_id, Receipt.user_id == user.id)
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if receipt is None:
        raise AppError(404, "receipt.not_found", f"Receipt {receipt_id} not found", id=receipt_id)
    return receipt


@router.get("/{receipt_id}", response_model=ReceiptRead)
async def get_receipt(
    receipt_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Receipt:
    return await _own_receipt(db, user, receipt_id)


@router.delete("/{receipt_id}", status_code=204)
async def delete_receipt(
    receipt_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """删小票(账)。已经入库的批次不动 —— 东西还在冰箱里, 要删去库存页删。"""
    receipt = await _own_receipt(db, user, receipt_id)
    await db.delete(receipt)
    await db.commit()
