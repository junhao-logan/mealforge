# tests/receipts/test_receipt_products.py
"""I32: 按店认牌子、笼统名字不乱配、核对页搜商品。USDA 和 AI 一律 mock。"""
from decimal import Decimal

import pytest
from sqlalchemy import select

import app.ai.client as ai_client
from app.ai import usda
from app.ai.client import AiResult
from app.ingredients.models import Ingredient
from app.receipts import services
from tests.receipts.test_receipt_branded import (  # noqa: F401 —— 共用 fixture
    _food,
    _receipt,
    _upload,
    branded_api,
    fake_cache,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture(autouse=True)
def english_cache(monkeypatch):
    store = {}

    async def get(_r, key):
        return store.get(key)

    async def set_(_r, key, value, ttl=0):
        store[key] = value
    monkeypatch.setattr(services, "cache_get", get)
    monkeypatch.setattr(services, "cache_set", set_)


def _spice(fdc, desc, kcal=0, brand="Good & Gather", serving=0.8, package="3 oz/85 g"):
    return {**_food(fdc, desc, brand, kcal=kcal, package=package, owner="Target Stores"),
            "foodCategory": "Herbs & Spices", "servingSize": serving}


GENERIC_GARLIC = {
    "fdcId": 171325, "description": "Spices, garlic powder",
    "foodNutrients": [{"nutrientId": 1008, "value": 331}, {"nutrientId": 1003, "value": 16.6}],
}


def _generic(monkeypatch, *foods):
    calls = []

    async def search(query):
        calls.append(query)
        return {"foods": list(foods)}
    monkeypatch.setattr(usda, "_search_strict", search)
    return calls


async def test_store_brand():
    assert services._store_brand("Target", "261021286 GG SPICE $1.19") == "Good & Gather"
    assert services._store_brand(None, "261021286 GG SPICE") == "Good & Gather"   # 9 位编号
    assert services._store_brand("Walmart", "GG SPICE") is None                   # 别的店的 GG
    assert services._store_brand("Walmart Supercenter", "GV MILK") == "Great Value"
    assert services._store_brand(None, "GG SPICE") is None
    assert services._store_brand("Target", "212220430 EGGS") is None


async def test_vague_and_strict_names():
    white = {**GENERIC_GARLIC, "description": "Spices, pepper, white"}
    assert usda.is_vague("Spice") and usda.is_vague("mixed seasoning blend") is False
    assert not usda.is_vague("garlic powder") and not usda.is_vague("")
    assert usda.parse_strict({"foods": [white]}, "spice") is None
    assert usda.parse_strict({"foods": [white]}, "white pepper") is not None
    tomatoes = {"foods": [{**GENERIC_GARLIC, "fdcId": i, "description": d} for i, d in enumerate([
        "Tomatoes, green, raw", "Tomatoes, red, ripe, raw, year round average",
        "Tomato, puree, canned", "Tomatoes, crushed, canned"], 1)]}
    assert usda.parse_strict(tomatoes, "tomatoes").fdc_id == "2"
    assert usda.parse_strict(tomatoes, "canned tomatoes").fdc_id == "4"
    spices = {"foods": [{**GENERIC_GARLIC, "fdcId": i, "description": d} for i, d in enumerate([
        "Spices, cumin seed", "Spices, oregano, dried", "Spices, bay leaf",
        "Spices, celery seed", "Mushrooms, shiitake, dried"], 1)]}
    for name, fdc in (("cumin", "1"), ("oregano", "2"), ("bay leaves", "3")):
        assert usda.parse_strict(spices, name).fdc_id == fdc, name
    assert usda.parse_strict(spices, "shiitake mushrooms") is None      # 鲜的 ≠ 干的
    assert services._names({"en": "tomatoes", "zh": "西红柿罐头"})["en"] == "canned tomatoes"


async def test_parse_products_filters_and_dedupes():
    payload = {"foods": [
        _spice(1, "GARLIC POWDER"), _spice(5, "GARLIC POWDER"),
        _spice(2, "GARLIC POWDER", brand="Big Win"),
        {**_spice(3, "Garlic Powder - 5oz - Good &#38; Gather &#8482;", package=None), },
        _spice(4, "ONION POWDER"),
    ]}
    found = usda.parse_products(payload, "Good & Gather", "garlic powder")
    assert [m.fdc_id for m in found] == ["5", "3"]              # 同名留最新; 别的牌子 / 品种不要
    assert found[1].display_name() == "Good & Gather Garlic Powder"
    assert found[1].package_grams == 141.7
    assert all(m.label_rounded for m in found)
    # 搜 spices 按分类列出所有调料, 不要名字里带 spice 的别的东西
    payload["foods"].append(_food(6, "PUMPKIN SPICE GRANOLA", "Good & Gather"))
    assert len(usda.parse_products(payload, "Good & Gather", "spices")) == 3
    # 没给牌子: 输入里要有牌子名, 不列一堆不相干的牌子
    assert usda.parse_products(payload, "", "garlic powder") == []
    assert [m.fdc_id for m in usda.parse_products(payload, "", "big win garlic powder")] == ["2"]
    far = {"foods": [_spice(
        7, "GARLIC POWDER SEASONED CHICKPEAS WITH TOMATO, ONION, SPINACH, RICE")]}
    assert usda.parse_products(far, "Good & Gather", "garlic powder") == []
    assert usda.strict_query("Good & Gather", "Garlic powder jumbo") == \
        "+good +gather +garlic +powder"


async def test_vague_line_waits_for_the_user(api_client, branded_api, monkeypatch):  # noqa: F811
    client, _, _ = api_client
    calls = _generic(monkeypatch, {**GENERIC_GARLIC, "description": "Spices, pepper, white"})
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _receipt({
        "raw_text": "261021286 GG SPICE", "kind": "food", "total_price": 1.19,
        "names": {"en": "spice", "zh": "调味料"}, "brand": "", "package_size": "2 oz",
        "per100g": {"calories": 296, "protein": 10, "carbs": 60, "fat": 2},
        "location": "pantry", "shelf_life_days": 365,
    }))
    line = (await _upload(client)).json()["lines"][0]
    assert line["vague"] is True and line["brand"] == "Good & Gather"
    assert line["confidence"] in ("low", "none")
    assert line["new_ingredient"]["per100g"] is None and calls == []


async def test_search_products_and_stock(api_client, branded_api, monkeypatch):  # noqa: F811
    client, db, user = api_client
    _generic(monkeypatch, GENERIC_GARLIC)
    branded_api["responses"]["+good +gather +garlic +powder"] = {"foods": [
        _spice(1, "GARLIC POWDER")]}
    asked = []

    async def english(q):
        asked.append(q)
        return AiResult(tool_input={"english": "garlic powder"}, input_tokens=1, output_tokens=1)
    monkeypatch.setattr(ai_client, "generate_food_english_raw", english)

    params = {"q": "大蒜粉", "brand": "Good & Gather"}
    for _ in range(2):
        r = await client.get("/receipts/products", params=params)
        assert r.status_code == 200, r.text
    assert asked == ["大蒜粉"]                                   # 翻译有缓存
    product, generic = r.json()["items"]
    assert product["names"] == {"en": "Good & Gather Garlic powder", "zh": "Good & Gather 大蒜粉"}
    # 包装写 0 千卡(半克一份四舍五入)→ 用通用库的营养
    assert Decimal(product["per100g"]["calories"]) == 331 and product["fdc_id"] is None
    assert product["usda_description"] == "Spices, garlic powder"
    assert Decimal(product["package_grams"]) == 85 and product["package_unit"] == "盒"
    assert generic["names"]["zh"] == "Good & Gather 大蒜粉" and generic["package_grams"] is None

    r = await client.post("/receipts", json={"lines": [{
        "raw_text": "GG SPICE", "kind": "food", "stock_in": {
            "new_ingredient": product, "input_amount": 1, "input_unit": "盒"}}]})
    assert r.status_code == 201, r.text
    ing = (await db.execute(select(Ingredient).where(
        Ingredient.created_by_user_id == user.id))).scalars().one()
    assert ing.per_100g_calories == 331 and ing.nutrition_source == "usda"


async def test_search_products_falls_back(api_client, branded_api, monkeypatch):  # noqa: F811
    """这个牌子没有 → 搜所有牌子; 翻译失败 → 空列表而不是报错。"""
    client, _, _ = api_client
    _generic(monkeypatch)
    branded_api["responses"]["+mccormick +paprika"] = {"foods": [
        _spice(9, "PAPRIKA", kcal=280, brand="McCormick")]}
    # 这个牌子没收录 → 只给「牌子 + 名字」一条, 用通用营养; 搜索词里重复写了牌子也一样
    _generic(monkeypatch, GENERIC_GARLIC)
    r = await client.get("/receipts/products", params={
        "q": "good & gather garlic powder", "brand": "Good & Gather"})
    only, = r.json()["items"]
    assert only["name"] == "Good & Gather garlic powder" and only["fdc_id"] is None
    assert Decimal(only["per100g"]["calories"]) == 331
    _generic(monkeypatch)
    r = await client.get("/receipts/products",
                         params={"q": "mccormick paprika", "brand": "Good & Gather"})
    assert [i["fdc_id"] for i in r.json()["items"]] == ["9"]

    async def broken(q):
        raise ai_client.AiError("down")
    monkeypatch.setattr(ai_client, "generate_food_english_raw", broken)
    r = await client.get("/receipts/products", params={"q": "孜然"})
    assert r.status_code == 200 and r.json()["items"] == []


async def test_ground_is_only_optional_for_spices(branded_api, monkeypatch):  # noqa: F811
    async def search(query):
        names = {"cumin": "Spices, cumin seed", "beef": "Beef, chuck, raw"}
        found = [{**GENERIC_GARLIC, "description": names[query]}] if query in names else []
        return {"foods": found}
    monkeypatch.setattr(usda, "_search_strict", search)
    assert (await services._generic_nutrition("ground cumin"))[0] == "cumin"
    assert await services._generic_nutrition("ground beef") is None
