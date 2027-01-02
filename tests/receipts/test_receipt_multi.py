# tests/receipts/test_receipt_multi.py
"""I35: 一次上传同一张小票 / 订单的几张图(长订单截屏), 一起读成一份草稿。"""
from decimal import Decimal

import pytest
from sqlalchemy import func, select

import app.ai.client as ai_client
from app.ai.client import AiResult
from app.ai.models import AiGenerationLog
from app.core.config import get_settings
from tests.factories import error_code

pytestmark = pytest.mark.asyncio(loop_scope="session")

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _no_fallback(monkeypatch):
    monkeypatch.setattr(get_settings(), "receipt_fallback_model", "")


def _model(monkeypatch, *lines, **top):
    calls = []

    async def fake(prompt, files, model=None):
        calls.append((prompt, files))
        return AiResult(tool_input={"is_receipt": True, "lines": list(lines), **top},
                        input_tokens=1, output_tokens=1)
    monkeypatch.setattr(ai_client, "generate_receipt_raw", fake)

    async def no_sizes(message):
        return AiResult(tool_input={"items": []}, input_tokens=1, output_tokens=1)
    monkeypatch.setattr(ai_client, "generate_package_options_raw", no_sizes)
    return calls


async def _upload(client, *blobs):
    return await client.post(
        "/receipts/parse?lang=zh", files=[("file", ("r", b, "image/jpeg")) for b in blobs])


def _food(text, **extra):
    return {"raw_text": text, "kind": "food", "names": {"en": "dumplings", "zh": "水饺"},
            "brand": "", "package_size": "16 oz", "total_price": 6.92, **extra}


async def test_several_images_are_read_together_as_one_receipt(api_client, monkeypatch):
    client, db, user = api_client
    calls = _model(monkeypatch, {"raw_text": "X", "kind": "non_food", "total_price": 1})
    r = await _upload(client, JPEG, PNG)
    assert r.status_code == 200, r.text
    assert len(calls) == 1
    prompt, files = calls[0]
    assert files == [(JPEG, "image/jpeg"), (PNG, "image/png")]      # 顺序和类型都保留
    assert "同一张" in prompt and "只列一次" in prompt
    # 只占每天的 1 次
    used = (await db.execute(select(func.count()).select_from(AiGenerationLog).where(
        AiGenerationLog.user_id == user.id, AiGenerationLog.kind == "receipt"))).scalar_one()
    assert used == 1

    await _upload(client, JPEG)
    assert "只列一次" not in calls[1][0]                            # 单张不加这段话


async def test_upload_limits(api_client, monkeypatch):
    client, _, _ = api_client
    calls = _model(monkeypatch, {"raw_text": "X", "kind": "non_food", "total_price": 1})
    assert (await _upload(client, *[JPEG] * 6)).status_code == 200
    r = await _upload(client, *[JPEG] * 7)
    assert r.status_code == 422 and error_code(r) == "receipt.too_many_files"
    assert r.json()["detail"]["params"] == {"max": 6}
    # 每张都没超, 加起来超了
    monkeypatch.setattr(get_settings(), "receipt_max_total_bytes", 150)
    r = await _upload(client, JPEG, JPEG, JPEG)
    assert r.status_code == 413 and error_code(r) == "receipt.file_too_large"
    # 有一张不是图片: 整批不收
    r = await _upload(client, JPEG, b"hello world, not an image")
    assert r.status_code == 415
    assert len(calls) == 1


@pytest.mark.parametrize("extra, quantity, ounces", [
    ({"quantity": 1, "unit_price": 3.46}, 2, 32),         # 单价 × 2 = 总价, 件数读成 1
    ({"unit_price": 3.46}, 2, 32),                        # 没给件数
    ({"quantity": 1, "unit_price": 6.92}, 1, 16),         # 就是 1 件
    ({"quantity": 1, "unit_price": 0}, 1, 16),            # 没印单价
    ({"quantity": 1, "unit_price": 5}, 1, 16),            # 除不尽: 不猜
    ({"quantity": 2, "unit_price": 3.46}, 2, 32),         # 本来就对
])
async def test_quantity_is_checked_against_unit_price(
    api_client, monkeypatch, extra, quantity, ounces,
):
    client, _, _ = api_client
    _model(monkeypatch, _food("思念 灌汤水饺 16 盎司", **extra))
    line = (await _upload(client, JPEG)).json()["lines"][0]
    assert Decimal(line["quantity"]) == quantity
    assert (Decimal(line["amount"]), line["unit"]) == (ounces, "oz")


async def test_unit_price_does_not_multiply_loose_or_inner_packs(api_client, monkeypatch):
    client, _, _ = api_client
    _model(
        monkeypatch,
        # 散装: 单价是每磅的, 除出来是磅数不是件数
        _food("GINGER", package_size="", quantity=1, unit_price=3.46, amount=2, unit="lb"),
        # 连包: 单价是每小瓶的, 除出来是包里的个数
        _food("BEER", package_size="4 x 12 oz", quantity=1, unit_price=1.73),
    )
    ginger, beer = (await _upload(client, JPEG)).json()["lines"]
    assert Decimal(ginger["quantity"]) == 1
    assert (Decimal(ginger["amount"]), ginger["unit"]) == (2, "lb")
    assert Decimal(beer["quantity"]) == 1


async def test_printed_size_wins_over_a_made_up_multipack(api_client, monkeypatch):
    """实测: 买 2 包 16 盎司水饺, 模型把规格写成「2 x 16 oz」、件数也写 2 → 成了 4 包。
    原文印的是一包的规格, 以原文为准; 原文没印的连包不动。"""
    client, _, _ = api_client
    two = {"package_size": "2 x 16 oz", "quantity": 2, "unit_price": 3.46}
    _model(monkeypatch, _food("思念 灌汤水饺 冷冻 16 盎司", **two), _food("DUMPLINGS", **two))
    printed, unprinted = (await _upload(client, JPEG)).json()["lines"]
    assert (Decimal(printed["amount"]), printed["unit"]) == (32, "oz")
    assert (Decimal(unprinted["amount"]), unprinted["unit"]) == (4, "包")


async def test_chinese_line_drops_a_brand_that_is_not_printed(api_client, monkeypatch):
    client, _, _ = api_client
    _model(
        monkeypatch,
        _food("思念 灌汤水饺 16 盎司", brand="湾仔码头 (Wanchai Ferry)"),
        _food("李锦记 纯酿米醋 16.9 液盎司", brand="李锦记 (Lee Kum Kee)"),
        _food("味全 虾馄饨 15.7 盎司", brand="Wei-Chuan"),
    )
    lines = (await _upload(client, JPEG)).json()["lines"]
    assert [ln["brand"] for ln in lines] == [None, "李锦记 (Lee Kum Kee)", "Wei-Chuan"]


@pytest.mark.parametrize("text, size", [
    ("水饺 16 盎司", (16, "oz")), ("米醋 16.9 液盎司", (Decimal("16.9"), "fl oz")),
    ("米醋 16.9 液盘司", (Decimal("16.9"), "fl oz")),
    ("嫩豆腐 454 克", (454, "g")), ("花生油 1800 毫升", (1800, "ml")),
    ("锦米 15 磅装", (15, "lb")), ("大米 5 公斤", (5, "kg")), ("大米 5 千克", (5, "kg")),
    ("可乐 2 升", (2, "l")), ("MILK 52 FL. OZ", (52, "fl oz")), ("数量 2", None),
])
async def test_package_size_reads_chinese_units(text, size):
    from app.receipts.services import _package_size
    assert _package_size(text) == size
