# tests/receipts/test_receipt_import.py
"""小票导入(I25): 识别草稿(匹配 / 单位 / 过期日 / 对账 / 限流)+ 确认入库。AI 一律 mock。"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

import app.ai.client as ai_client
from app.ai.client import AiError, AiResult
from app.ai.models import AiGenerationLog
from app.core.config import get_settings
from app.ingredients.models import Ingredient
from app.inventory.models import InventoryItem, InventoryTransaction
from app.receipts.models import Receipt
from app.receipts.router import sniff_mime
from tests.factories import error_code, make_ingredient, utc_today

pytestmark = pytest.mark.asyncio(loop_scope="session")

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"\x00" * 64


def _fake(tool_input, calls=None):
    async def fake(prompt, data, mime_type, model=None):
        if calls is not None:
            calls.append((prompt, data, mime_type, model))
        return AiResult(tool_input=tool_input, input_tokens=1500, output_tokens=700)
    return fake


async def _upload(client, data=JPEG, name="r.jpg", ctype="image/jpeg", lang="en"):
    return await client.post(
        f"/receipts/parse?lang={lang}", files={"file": (name, data, ctype)},
    )


async def _seed(db, user):
    chicken = await make_ingredient(
        db, "chicken breast", name_i18n={"en": "chicken breast", "zh": "鸡胸肉"})
    egg = await make_ingredient(db, "egg", name_i18n={"en": "egg", "zh": "鸡蛋"})
    egg.nutrition_basis_unit, egg.nutrition_basis_amount = "个", Decimal("1")
    await db.flush()
    return chicken, egg


async def test_parse_matches_lines_and_fills_draft(api_client, monkeypatch):
    client, db, user = api_client
    chicken, egg = await _seed(db, user)
    today = utc_today()
    calls = []
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _fake({
        "is_receipt": True, "store_name": "Walmart", "purchased_at": str(today),
        "currency": "usd", "subtotal": 13.47, "tax": 0.5, "total": 13.97,
        "lines": [
            {   # 模型从清单里挑了 id, 单位 lb 是鸡胸(克本位)支持的
                "raw_text": "BNLS SKLS CHKN BRST", "kind": "food", "quantity": 2.1,
                "unit_price": 3.99, "total_price": 8.38,
                "names": {"en": "chicken breast", "zh": "鸡胸肉"}, "ingredient_id": chicken.id,
                "amount": 2.1, "unit": "LB", "location": "fridge", "shelf_life_days": 2,
            },
            {   # 没给 id, 靠名字搜: eggs → egg(复数去尾)完全相同 → high; 单位 个 对得上
                "raw_text": "GV LG EGGS 18CT", "kind": "food", "quantity": 1,
                "total_price": 3.29, "names": {"en": "eggs", "zh": "鸡蛋"},
                "amount": 18, "unit": "个", "location": "fridge", "shelf_life_days": 21,
            },
            {   # 库里没有 → none + 新食物草稿, 单位 oz 是按重量的可以预填
                "raw_text": "TJ DRIED MANGO", "kind": "food", "total_price": 2.80,
                "names": {"en": "dried mango", "zh": "芒果干"}, "amount": 6, "unit": "oz",
                "per100g": {"calories": 320, "protein": 2, "carbs": 78, "fat": 1},
                "location": "pantry", "shelf_life_days": 9999,       # 不合理 → 不预填
            },
            {"raw_text": "PAPER TOWEL", "kind": "non_food", "total_price": 1.50},
            {"raw_text": "INST SV", "kind": "discount", "total_price": -2.50},
            {"raw_text": "   ", "kind": "food"},                        # 空行丢掉
        ],
    }, calls))

    resp = await _upload(client)
    assert resp.status_code == 200, resp.text
    d = resp.json()
    assert d["store_name"] == "Walmart" and d["currency"] == "USD"
    assert d["purchased_at"] == str(today)
    assert [ln["raw_text"] for ln in d["lines"]] == [
        "BNLS SKLS CHKN BRST", "GV LG EGGS 18CT", "TJ DRIED MANGO", "PAPER TOWEL", "INST SV",
    ]
    ch, eg, mango, towel, disc = d["lines"]

    assert ch["confidence"] == "high" and ch["ingredient_id"] == chicken.id
    assert ch["unit"] == "lb" and Decimal(ch["amount"]) == Decimal("2.1")
    assert ch["expires_at"] == str(today + timedelta(days=2)) and ch["expires_estimated"]
    assert ch["new_ingredient"] is None
    assert "lb" in ch["candidates"][0]["allowed_units"]

    assert ch["prediction"] == {
        "ingredient_id": chicken.id, "candidate_ids": [chicken.id], "confidence": "high",
        "source": "ai", "amount": "2.1", "unit": "lb", "fdc_id": None,
    }
    assert towel["prediction"] is None

    assert eg["confidence"] == "high" and eg["ingredient_id"] == egg.id
    assert eg["prediction"]["source"] == "search"
    assert eg["unit"] == "个" and Decimal(eg["amount"]) == 18

    assert mango["confidence"] == "none" and mango["candidates"] == []
    assert mango["new_ingredient"]["name"] == "dried mango"
    assert mango["new_ingredient"]["names"] == {"en": "dried mango", "zh": "芒果干"}
    assert mango["unit"] == "oz" and Decimal(mango["amount"]) == 6
    assert mango["expires_at"] is None and mango["location"] == "pantry"
    assert mango["prediction"]["ingredient_id"] is None
    assert mango["prediction"]["confidence"] == "none" and mango["prediction"]["source"] is None

    assert towel["candidates"] == [] and towel["ingredient_id"] is None
    assert Decimal(disc["total_price"]) == Decimal("-2.50")
    # 8.38 + 3.29 + 2.80 + 1.50 - 2.50 = 13.47, + 税 0.5 = 13.97 → 对得上
    assert Decimal(d["lines_total"]) == Decimal("13.47") and d["reconciled"] is True

    # 原图发给了模型, prompt 里有清单(带 id)和缩写词典; 日志只记文字
    prompt, data, mime, model = calls[0]
    assert len(calls) == 1 and model == get_settings().gemini_model   # 对得上账, 不兜底
    assert f"【今天】: {today}" in prompt
    assert data == JPEG and mime == "image/jpeg"
    assert f"ingredient_id={chicken.id}" in prompt and "Kirkland" in prompt
    log = await db.get(AiGenerationLog, d["ai_log_id"])
    assert log.kind == "receipt" and log.status == "success"
    assert "not stored" in log.prompt and log.input_tokens == 1500


async def test_parse_drops_unknown_id_and_bad_unit(api_client, monkeypatch):
    """清单外的 id 不认(改用名字搜); 食材不支持的单位 → 量清空让用户填, 单位给默认第一项。"""
    client, db, user = api_client
    chicken, egg = await _seed(db, user)
    other = await make_ingredient(db, "secret", visibility="private")   # 别人的私有食材
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _fake({
        "is_receipt": True, "total": 99,
        "lines": [
            {"raw_text": "EGGS", "kind": "food", "names": {"en": "egg"},
             "ingredient_id": other.id, "amount": 500, "unit": "g", "total_price": 4},
        ],
    }))
    d = (await _upload(client)).json()
    ln = d["lines"][0]
    assert ln["ingredient_id"] == egg.id and ln["confidence"] == "high"
    assert ln["amount"] is None and ln["unit"] == "个"      # 鸡蛋按个记, 500 g 没法换
    assert d["reconciled"] is False                         # 4 ≠ 99


async def test_parse_no_fuzzy_match(api_client, monkeypatch):
    """模型给的名字不做拼写容错(I26): 实测 beer 被配成 beef。没对上 → none + 新食物草稿。"""
    client, db, user = api_client
    await make_ingredient(db, "beef", name_i18n={"en": "beef", "zh": "牛肉"})
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _fake({
        "is_receipt": True,
        "lines": [{"raw_text": "BUDWEISER CANS", "kind": "food", "names": {"en": "beer"}}],
    }))
    ln = (await _upload(client)).json()["lines"][0]
    assert ln["confidence"] == "none" and ln["candidates"] == []
    assert ln["new_ingredient"]["name"] == "beer"


async def test_parse_not_a_receipt_422_and_logged(api_client, monkeypatch):
    client, db, user = api_client
    not_receipt = _fake({"is_receipt": False, "lines": []})
    monkeypatch.setattr(ai_client, "generate_receipt_raw", not_receipt)
    resp = await _upload(client)
    assert resp.status_code == 422 and error_code(resp) == "receipt.unreadable"
    log = (await db.execute(select(AiGenerationLog).where(
        AiGenerationLog.user_id == user.id, AiGenerationLog.kind == "receipt"))).scalar_one()
    assert log.status == "failed"


async def test_parse_ai_failure_502(api_client, monkeypatch):
    client, db, user = api_client

    async def boom(prompt, data, mime_type, model=None):
        raise AiError("bad key")                 # 不可重试的错误: 只调一次
    monkeypatch.setattr(ai_client, "generate_receipt_raw", boom)
    resp = await _upload(client, data=PDF, name="r.pdf", ctype="application/pdf")
    assert resp.status_code == 502 and error_code(resp) == "ai.unavailable"
    n = (await db.execute(select(func.count()).select_from(AiGenerationLog).where(
        AiGenerationLog.user_id == user.id, AiGenerationLog.status == "failed"))).scalar_one()
    assert n == 1


async def test_parse_daily_limit_429(api_client, monkeypatch):
    client, db, user = api_client
    monkeypatch.setattr(get_settings(), "receipt_daily_limit", 2)
    for _ in range(2):
        db.add(AiGenerationLog(user_id=user.id, kind="receipt", status="success",
                               model="m", prompt="p"))
    await db.flush()

    async def never(*a):
        raise AssertionError("超限不该调 AI")
    monkeypatch.setattr(ai_client, "generate_receipt_raw", never)
    resp = await _upload(client)
    assert resp.status_code == 429 and error_code(resp) == "receipt.daily_limit"
    assert resp.json()["detail"]["params"] == {"max": 2}


async def test_parse_rejects_bad_files(api_client, monkeypatch):
    client, db, user = api_client
    monkeypatch.setattr(get_settings(), "receipt_max_upload_bytes", 100)
    resp = await _upload(client, data=b"GIF89a" + b"\x00" * 10, name="x.gif", ctype="image/gif")
    assert resp.status_code == 415 and error_code(resp) == "receipt.unsupported_file"
    resp = await _upload(client, data=JPEG + b"\x00" * 200)
    assert resp.status_code == 413 and error_code(resp) == "receipt.file_too_large"


async def test_sniff_mime_ignores_client_type():
    assert sniff_mime(JPEG[:16]) == "image/jpeg"
    assert sniff_mime(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert sniff_mime(b"\x00\x00\x00\x18ftypheic\x00\x00") == "image/heic"
    assert sniff_mime(b"hello world 1234") is None


async def test_confirm_saves_receipt_and_stocks_lines(api_client):
    client, db, user = api_client
    chicken, egg = await _seed(db, user)
    day = date(2026, 12, 20)
    resp = await client.post("/receipts", json={
        "store_name": "Walmart", "purchased_at": str(day), "currency": "usd",
        "tax": "0.50", "total": "13.97", "source": "photo",
        "lines": [
            {"raw_text": "BNLS SKLS CHKN BRST", "kind": "food", "quantity": "2",
             "total_price": "8.38",
             "prediction": {"ingredient_id": egg.id, "candidate_ids": [egg.id, chicken.id],
                            "confidence": "medium", "source": "ai", "amount": "2.1",
                            "unit": "lb"},
             "stock_in": {
                 "ingredient_id": chicken.id, "input_amount": "2", "input_unit": "lb",
                 "expires_at": "2026-12-22", "location": "fridge"}},
            {"raw_text": "TJ DRIED MANGO", "kind": "food", "total_price": "2.80",
             "stock_in": {
                 "new_ingredient": {"name": "dried mango", "names": {"en": "dried mango",
                                    "zh": "芒果干"}, "per100g": {"calories": 320}},
                 "input_amount": "6", "input_unit": "oz", "location": "pantry"}},
            {"raw_text": "GV EGGS", "kind": "food", "total_price": "3.29"},   # 没勾入库
            {"raw_text": "PAPER TOWEL", "kind": "non_food", "total_price": "1.50",
             "prediction": {"confidence": "none"}},             # 非食物行的预测不存
        ],
    })
    assert resp.status_code == 201, resp.text
    r = resp.json()
    assert r["currency"] == "USD" and [ln["position"] for ln in r["lines"]] == [0, 1, 2, 3]
    ch, mango, eggs, towel = r["lines"]
    assert ch["ingredient_id"] == chicken.id and ch["inventory_item_id"] is not None
    assert eggs["inventory_item_id"] is None and towel["inventory_item_id"] is None
    # 预测快照原样存下: 当时猜的是鸡蛋, 用户改成了鸡胸 → 以后算「第一候选没中、前 3 中了」
    assert ch["prediction"]["ingredient_id"] == egg.id
    assert ch["prediction"]["candidate_ids"] == [egg.id, chicken.id]
    assert mango["prediction"] is None and towel["prediction"] is None

    item = await db.get(InventoryItem, ch["inventory_item_id"])
    assert item.quantity_grams == Decimal("907.18")        # 2 lb
    assert item.input_unit == "lb" and item.purchased_at == day and item.location == "fridge"

    new_ing = await db.get(Ingredient, mango["ingredient_id"])
    assert new_ing.visibility == "private" and new_ing.created_by_user_id == user.id
    assert new_ing.name_i18n == {"en": "dried mango", "zh": "芒果干"}
    assert new_ing.nutrition_source == "ai_estimate"
    mango_item = await db.get(InventoryItem, mango["inventory_item_id"])
    assert mango_item.quantity_grams == Decimal("170.10")  # 6 oz

    n_txn = (await db.execute(select(func.count()).select_from(InventoryTransaction).where(
        InventoryTransaction.user_id == user.id, InventoryTransaction.reason == "purchase",
    ))).scalar_one()
    assert n_txn == 2

    listed = (await client.get("/receipts")).json()
    assert [x["id"] for x in listed] == [r["id"]]
    assert (await client.get(f"/receipts/{r['id']}")).json()["store_name"] == "Walmart"


async def test_confirm_reuses_existing_food_for_new_ingredient(api_client):
    """「建成新食物」时名字其实库里有 → 复用(查重), 不重复建。"""
    client, db, user = api_client
    chicken, _ = await _seed(db, user)
    resp = await client.post("/receipts", json={"lines": [
        {"raw_text": "CHKN", "kind": "food", "stock_in": {
            "new_ingredient": {"name": "鸡胸肉", "names": {"zh": "鸡胸肉"}},
            "input_amount": "300", "input_unit": "g"}},
    ]})
    assert resp.status_code == 201, resp.text
    assert resp.json()["lines"][0]["ingredient_id"] == chicken.id


async def test_confirm_validation(api_client):
    client, db, user = api_client
    chicken, egg = await _seed(db, user)
    # 非食物行不能入库
    resp = await client.post("/receipts", json={"lines": [
        {"raw_text": "SOAP", "kind": "non_food",
         "stock_in": {"ingredient_id": chicken.id, "input_amount": 1, "input_unit": "g"}}]})
    assert resp.status_code == 422
    # ingredient_id / new_ingredient 二选一
    resp = await client.post("/receipts", json={"lines": [
        {"raw_text": "X", "kind": "food", "stock_in": {"input_amount": 1, "input_unit": "g"}}]})
    assert resp.status_code == 422
    # 食材不支持的单位 → 422 ingredient.unit_not_allowed(鸡蛋按个记)
    resp = await client.post("/receipts", json={"lines": [
        {"raw_text": "EGGS", "kind": "food",
         "stock_in": {"ingredient_id": egg.id, "input_amount": 1, "input_unit": "lb"}}]})
    assert resp.status_code == 422 and error_code(resp) == "ingredient.unit_not_allowed"


async def test_receipts_are_private_and_delete_keeps_stock(api_client):
    client, db, user = api_client
    chicken, _ = await _seed(db, user)
    r = (await client.post("/receipts", json={"ai_log_id": 999999, "lines": [
        {"raw_text": "CHKN", "kind": "food", "stock_in": {
            "ingredient_id": chicken.id, "input_amount": "500", "input_unit": "g"}}]})).json()
    item_id = r["lines"][0]["inventory_item_id"]
    receipt = await db.get(Receipt, r["id"])
    assert receipt.ai_log_id is None                       # 不是自己的日志 → 不关联

    from app.users.models import User
    stranger = User(clerk_user_id="someone_else")
    db.add(stranger)
    await db.flush()
    receipt.user_id = stranger.id
    await db.flush()
    resp = await client.get(f"/receipts/{r['id']}")
    assert resp.status_code == 404 and error_code(resp) == "receipt.not_found"
    receipt.user_id = user.id
    await db.flush()

    assert (await client.delete(f"/receipts/{r['id']}")).status_code == 204
    assert await db.get(Receipt, r["id"]) is None
    assert (await db.get(InventoryItem, item_id)) is not None   # 东西还在冰箱里


# ── I26: 实测后的修正(日期、件数核对、包装估算、重试、兜底模型) ──

async def test_parse_date_sanity_estimate_and_items_count(api_client, monkeypatch):
    client, db, user = api_client
    today = utc_today()
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _fake({
        "is_receipt": True, "purchased_at": str(today.replace(year=today.year - 2)),
        "total": 10.98, "items_sold": 3,
        "lines": [
            {"raw_text": "DORITOS PARTY SIZE", "kind": "food", "quantity": 2, "total_price": 9.98,
             "names": {"en": "tortilla chips"}, "amount": 31, "unit": "oz",
             "amount_is_estimate": True},
            {"raw_text": "BASKET VERIFY", "kind": "non_food", "total_price": 0},
            {"raw_text": "CRV", "kind": "fee", "total_price": 1.00},
        ],
    }))
    d = (await _upload(client)).json()
    assert d["purchased_at"] is None                     # 两年前: 多半是两位数年份读错了
    chips = d["lines"][0]
    assert chips["amount_estimated"] is True and chips["unit"] == "oz"
    # 2 件 + 1 行 basket verify = 3, 押金不算件数
    assert d["items_sold"] == 3 and d["items_match"] is True and d["reconciled"] is True


async def test_parse_falls_back_when_numbers_dont_add_up(api_client, monkeypatch):
    """主模型读出来件数对不上(价格错位一行, 对账却碰巧平了)→ 换兜底模型再读, 用它的结果。
    兜底那次记 receipt_fallback, 不占用户每天的次数。"""
    client, db, user = api_client
    calls = []
    shifted = {   # 把分类标题当成了商品: 4 行, 小票印的是 3 件
        "is_receipt": True, "total": 14.32, "tax": 1.13, "items_sold": 3,
        "lines": [
            {"raw_text": "KRUSTEAZ", "kind": "food", "total_price": 3.19},
            {"raw_text": "PATIO & OUTDOOR DECOR", "kind": "non_food", "total_price": 5},
            {"raw_text": "FRSHFLRL GLG", "kind": "non_food", "total_price": 5},
            {"raw_text": "GLG Stock", "kind": "non_food", "total_price": 0},
        ],
    }
    right = {**shifted, "lines": [shifted["lines"][0],
             {"raw_text": "FRSHFLRL GLG", "kind": "non_food", "total_price": 5},
             {"raw_text": "GLG Stock", "kind": "non_food", "total_price": 5}]}

    async def fake(prompt, data, mime_type, model=None):
        calls.append(model)
        ti = right if model == "fallback-model" else shifted
        return AiResult(tool_input=ti, input_tokens=10, output_tokens=10)
    monkeypatch.setattr(ai_client, "generate_receipt_raw", fake)
    monkeypatch.setattr(get_settings(), "receipt_fallback_model", "fallback-model")

    d = (await _upload(client)).json()
    assert calls == [get_settings().gemini_model, "fallback-model"]
    assert d["model"] == "fallback-model" and d["items_match"] is True
    assert [ln["raw_text"] for ln in d["lines"]] == ["KRUSTEAZ", "FRSHFLRL GLG", "GLG Stock"]
    kinds = (await db.execute(select(AiGenerationLog.kind).where(
        AiGenerationLog.user_id == user.id).order_by(AiGenerationLog.id))).scalars().all()
    assert kinds == ["receipt", "receipt_fallback"]
    log = await db.get(AiGenerationLog, d["ai_log_id"])
    assert log.kind == "receipt_fallback" and log.model == "fallback-model"


async def test_parse_keeps_primary_when_fallback_fails(api_client, monkeypatch):
    client, db, user = api_client
    bad = {"is_receipt": True, "total": 99, "lines": [
        {"raw_text": "X", "kind": "non_food", "total_price": 1}]}

    async def fake(prompt, data, mime_type, model=None):
        if model == "fallback-model":
            raise AiError("bad request")
        return AiResult(tool_input=bad, input_tokens=1, output_tokens=1)
    monkeypatch.setattr(ai_client, "generate_receipt_raw", fake)
    monkeypatch.setattr(get_settings(), "receipt_fallback_model", "fallback-model")
    resp = await _upload(client)
    assert resp.status_code == 200
    d = resp.json()
    assert d["reconciled"] is False and d["model"] == get_settings().gemini_model


async def test_parse_retries_once_on_provider_overload(api_client, monkeypatch):
    """503「模型繁忙」这类可重试错误: 稍等重试一次, 第二次成功就正常返回。"""
    client, db, user = api_client
    import app.receipts.services as svc
    monkeypatch.setattr(svc, "RETRY_DELAY_SECONDS", 0)
    attempts = []

    async def flaky(prompt, data, mime_type, model=None):
        attempts.append(model)
        if len(attempts) == 1:
            raise AiError("503 UNAVAILABLE", retryable=True)
        return AiResult(tool_input={"is_receipt": True, "lines": [
            {"raw_text": "X", "kind": "non_food", "total_price": 1}]},
            input_tokens=1, output_tokens=1)
    monkeypatch.setattr(ai_client, "generate_receipt_raw", flaky)
    resp = await _upload(client)
    assert resp.status_code == 200 and len(attempts) == 2


async def test_items_count_accepts_line_count_or_quantity_sum():
    """实测: Smart & Final 印 10 件 = 10 行, 但模型把啤酒「6 罐」写成件数 6 → 不能因此判错。"""
    from app.receipts.schemas import DraftLine
    from app.receipts.services import _items_match

    def ln(kind, q=None):
        return DraftLine(raw_text="x", kind=kind, quantity=None if q is None else Decimal(q))
    beer_case = [ln("food", "6"), ln("food", "0.66"), ln("fee")]
    assert _items_match(beer_case, 2) is True           # 按行数
    assert _items_match([ln("food", "2"), ln("non_food")], 3) is True   # 按件数
    assert _items_match([ln("food"), ln("food"), ln("non_food")], 2) is False
    assert _items_match(beer_case, None) is None


async def test_parse_drops_placeholder_package_estimates(api_client, monkeypatch):
    """实测: 猜不出规格时模型会填「1 g」凑数, 这种估算不预填。"""
    client, db, user = api_client
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _fake({"is_receipt": True, "lines": [
        {"raw_text": "SEAPAK CALAMARI", "kind": "food", "names": {"en": "calamari"},
         "amount": 1, "unit": "g", "amount_is_estimate": True},
        {"raw_text": "DORITOS", "kind": "food", "names": {"en": "tortilla chips"},
         "amount": 439, "unit": "g", "amount_is_estimate": True},
    ]}))
    calamari, chips = (await _upload(client)).json()["lines"]
    assert calamari["amount"] is None and calamari["amount_estimated"] is False
    assert Decimal(chips["amount"]) == 439 and chips["amount_estimated"] is True
