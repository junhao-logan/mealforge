# tests/receipts/test_receipt_branded.py
"""小票里的品牌商品(I28): USDA 品牌库挑记录、识别时作为候选、确认时建成 usda_branded 食材。
USDA 和 AI 一律 mock; 缓存换成内存版(CI 没有 Redis)。"""
import copy
from decimal import Decimal

import pytest
from sqlalchemy import select

import app.ai.client as ai_client
from app.ai import usda
from app.ai.client import AiResult
from app.core.config import get_settings
from app.ingredients.models import Ingredient
from app.inventory.models import InventoryItem
from app.receipts import services
from tests.factories import make_ingredient

pytestmark = pytest.mark.asyncio(loop_scope="session")

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def _food(fdc, desc, brand, kcal=150, package=None, owner=None):
    food = {
        "fdcId": fdc, "description": desc, "dataType": "Branded",
        "brandOwner": owner or f"{brand} Foods Inc.", "brandName": brand.upper(),
        "foodNutrients": [
            {"nutrientId": 1008, "value": kcal}, {"nutrientId": 1003, "value": 2.5},
            {"nutrientId": 1005, "value": 21}, {"nutrientId": 1004, "value": 7},
        ],
    }
    if package:
        food["packageWeight"] = package
    return food


@pytest.fixture(autouse=True)
def fake_cache(monkeypatch):
    store = {}

    async def get(_redis, key):
        return store.get(key)

    async def set_(_redis, key, value, ttl=0):
        store[key] = value
    monkeypatch.setattr(usda, "cache_get", get)
    monkeypatch.setattr(usda, "cache_set", set_)
    return store


@pytest.fixture
def branded_api(monkeypatch):
    """开启 USDA + 替换品牌库搜索; calls 记录查询词, responses 按查询词给结果。"""
    monkeypatch.setattr(get_settings(), "usda_api_key", "test-key")
    state = {"calls": [], "responses": {}}

    async def fake_search(query):
        state["calls"].append(query)
        return state["responses"].get(query, {"foods": []})
    monkeypatch.setattr(usda, "_search_branded", fake_search)

    async def no_generic(query):       # 通用库(确认时给新食物查营养): 这里都查不到
        return {"foods": []}
    monkeypatch.setattr(usda, "_search", no_generic)
    monkeypatch.setattr(usda, "_search_strict", no_generic)

    async def no_portions(fdc_ids, **kw):
        return []
    monkeypatch.setattr(usda, "fetch_foods", no_portions)
    return state


def _receipt(*lines):
    async def fake(prompt, data, mime_type, model=None):
        return AiResult(tool_input={"is_receipt": True, "lines": copy.deepcopy(list(lines))},
                        input_tokens=1500, output_tokens=700)
    return fake


async def _upload(client):
    files = {"file": ("r.jpg", JPEG, "image/jpeg")}
    return await client.post("/receipts/parse?lang=zh", files=files)


# ── 挑记录 ──

async def test_parse_branded_needs_brand_and_picks_closest_product():
    payload = {"foods": [
        _food(1, "SWEET POTATO FRIES, SEASONED", "Alexia"),
        _food(2, "SWEET POTATO WAFFLE FRIES", "Alexia", package="20 oz/567 g"),
        _food(3, "SWEET POTATO WAFFLE FRIES WITH SEA SALT", "Ore-Ida"),  # 别的牌子
    ]}
    m = usda.parse_branded(payload, "Alexia", "sweet potato waffle fries")
    assert m.fdc_id == "2" and m.package_grams == 567.0 and m.brand == "Alexia"
    assert m.display_name() == "Alexia Sweet potato waffle fries"
    # 牌子对不上 → 没有; 商品名一个词都不重合 → 没有(宁可不给, 也不拿错口味)
    assert usda.parse_branded(payload, "Kirkland", "sweet potato waffle fries") is None
    assert usda.parse_branded(payload, "Alexia", "onion rings") is None


async def test_parse_branded_needs_most_product_words():
    """实测: Tastee Choice「jumbo breaded shrimp」只对上「SHRIMP FRIED RICE」1/3 → 不要;
    Alexia 薯条对上 Sweet Potato Bisque Soup 2/4 → 不要。"""
    rice = {"foods": [_food(5, "TASTEE CHOICE SHRIMP FRIED RICE, 24 OZ", "Tastee Choice")]}
    assert usda.parse_branded(rice, "Tastee Choice", "jumbo breaded shrimp") is None
    soup = {"foods": [_food(6, "ALEXIA Sweet Potato Bisque Soup, 17 OZ", "Alexia")]}
    assert usda.parse_branded(soup, "Alexia", "sweet potato waffle fries") is None
    tofu = {"foods": [_food(7, "MEDIUM FIRM TOFU", "House Foods", package="14 oz/396 g")]}
    assert usda.parse_branded(tofu, "House Foods", "tofu medium").fdc_id == "7"


async def test_parse_branded_rejects_other_food_made_from_it():
    """实测: First Street 鲜蘑菇配成了蘑菇意面酱。多出「sauce」→ 不要; 本来就买酱的照样对上。"""
    sauce = _food(11, "HEARTY MUSHROOM PASTA SAUCE, HEARTY MUSHROOM", "First Street")
    fresh = _food(12, "SLICED WHITE MUSHROOMS", "First Street")
    assert usda.parse_branded({"foods": [sauce]}, "First Street", "mushrooms") is None
    assert usda.parse_branded({"foods": [sauce, fresh]}, "First Street", "mushrooms").fdc_id == "12"
    pick = usda.parse_branded({"foods": [sauce]}, "First Street", "mushroom pasta sauce")
    assert pick.fdc_id == "11"
    canned = _food(15, "MUSHROOMS PIECES & STEMS", "First Street")
    assert usda.parse_branded({"foods": [canned]}, "First Street", "mushrooms") is None
    # 对上的词一样多 → 取多余词最少的; 「2%」要对上, 不能拿没写脂肪含量的
    milk = {"foods": [_food(16, "MILK, ULTRA-FILTERED", "Fairlife"),
                      _food(13, "DHA OMEGA-3 2% REDUCED FAT MILK", "Fairlife"),
                      _food(14, "FAIRLIFE 2% REDUCED FAT MILK, 52 OZ", "Fairlife")]}
    assert usda.parse_branded(milk, "Fairlife", "2% milk").fdc_id == "14"


async def test_display_name_and_query():
    chips = usda.BrandedMatch("1", "DORITOS, TORTILLA CHIPS, NACHO CHEESE, NACHO CHEESE",
                              "Doritos", 500, 7, 60, 26)
    assert chips.display_name() == "Doritos Tortilla chips, nacho cheese"
    rice = usda.BrandedMatch("2", "TASTEE CHOICE SHRIMP FRIED RICE, 24 OZ", "Tastee Choice",
                             91, 3, 15, 2)
    assert rice.display_name() == "Tastee Choice Shrimp fried rice"
    assert usda.branded_query("Tastee Choice", "Jumbo Breaded Shrimp") == \
        "+tastee +choice jumbo breaded shrimp"
    assert usda.branded_query("Trader Joe's", "dried mango") == "+trader +joes dried mango"
    assert usda.package_grams("17 ONZ") == 481.9


async def test_parse_branded_skips_records_without_calories():
    food = _food(9, "NACHO CHEESE TORTILLA CHIPS", "Doritos")
    food["foodNutrients"] = [{"nutrientId": 1003, "value": 6}]
    assert usda.parse_branded({"foods": [food]}, "Doritos", "tortilla chips") is None


async def test_package_grams():
    assert usda.package_grams("20 oz/567 g") == 567.0
    assert usda.package_grams("1.5 lbs") == 680.4
    assert usda.package_grams("12 fl oz/355 mL") is None    # 容量不是重量
    assert usda.package_grams(None) is None


async def test_branded_lookup_caches_hits_and_misses(branded_api):
    branded_api["responses"]["+alexia sweet potato waffle fries"] = {"foods": [
        _food(2, "SWEET POTATO WAFFLE FRIES", "Alexia", package="567 g")]}
    a = await usda.branded_lookup("Alexia", "sweet potato waffle fries")
    b = await usda.branded_lookup("Alexia", "sweet potato waffle fries")
    assert a == b and a.fdc_id == "2"
    assert await usda.branded_lookup("Nobody", "thing") is None
    assert await usda.branded_lookup("Nobody", "thing") is None
    assert branded_api["calls"] == [
        "+alexia sweet potato waffle fries", "+nobody thing", "+nobody +thing"]
    assert await usda.branded_lookup(None, "thing") is None         # 没牌子不查


# ── 识别 → 确认 ──

async def test_parse_offers_branded_product_and_confirm_creates_it(
    api_client, monkeypatch, branded_api,
):
    client, db, user = api_client
    potato = await make_ingredient(
        db, "sweet potato", name_i18n={"en": "sweet potato", "zh": "红薯"})
    branded_api["responses"]["+alexia sweet potato waffle fries"] = {"foods": [
        _food(2, "SWEET POTATO WAFFLE FRIES", "Alexia", kcal=150, package="20 oz/567 g")]}
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _receipt(
        # 有牌子: 品牌库对上 → 预选品牌商品(ingredient_id 空 + new_ingredient 带 fdc_id), 量 = 2 包
        {
            "raw_text": "ALEXIA SWT POT WAF", "kind": "food", "quantity": 2, "total_price": 11.98,
            "brand": "Alexia", "names": {"en": "sweet potato waffle fries", "zh": "红薯华夫薯条"},
            "ingredient_id": potato.id, "amount": 1, "unit": "lb",
        },
        {   # 有牌子但品牌库没有(店铺自有牌子)→ 照旧
            "raw_text": "FIRST ST OVEN ROAST", "kind": "food", "total_price": 7.99,
            "brand": "First Street", "names": {"en": "roast beef", "zh": "烤牛肉"},
        },
    ))
    resp = await _upload(client)
    assert resp.status_code == 200, resp.text
    alexia, roast = resp.json()["lines"]

    assert alexia["ingredient_id"] is None and alexia["confidence"] == "medium"
    ni = alexia["new_ingredient"]
    assert ni["fdc_id"] == "2" and ni["brand"] == "Alexia" and Decimal(ni["package_grams"]) == 567
    assert ni["names"] == {"en": "Alexia Sweet potato waffle fries", "zh": "Alexia 红薯华夫薯条"}
    assert Decimal(ni["per100g"]["calories"]) == 150
    # 知道整包净重 → 按「盒」: 小票 2 件 = 2 盒(1 盒 = 567 g)
    assert Decimal(alexia["amount"]) == 2 and alexia["unit"] == "盒"
    assert alexia["amount_estimated"] is False
    assert [c["id"] for c in alexia["candidates"]] == [potato.id]      # 通用的留作备选
    assert alexia["prediction"]["source"] == "branded" and alexia["prediction"]["fdc_id"] == "2"
    assert roast["new_ingredient"]["fdc_id"] is None and roast["prediction"]["fdc_id"] is None

    body = {"lines": [{
        "raw_text": alexia["raw_text"], "kind": "food", "total_price": "11.98",
        "prediction": alexia["prediction"],
        "stock_in": {"new_ingredient": ni, "input_amount": "2", "input_unit": "盒",
                     "location": "freezer"},
    }]}
    resp = await client.post("/receipts", json=body)
    assert resp.status_code == 201, resp.text
    by_fdc = select(Ingredient).where(Ingredient.nutrition_ref_fdc_id == "2")
    ing = (await db.execute(by_fdc)).scalar_one()
    assert ing.nutrition_source == "usda_branded" and ing.visibility == "private"
    assert ing.name == "Alexia Sweet potato waffle fries" and ing.per_100g_calories == 150
    assert ing.id != potato.id                                          # 没按名字复用通用食材
    item = (await db.execute(
        select(InventoryItem).where(InventoryItem.ingredient_id == ing.id))).scalar_one()
    assert item.quantity_grams == Decimal("1134")
    assert ing.default_unit == "盒" and ing.grams_per_unit == Decimal("567")
    assert item.input_unit == "盒"

    # 同一商品再买一次: 识别时直接对上之前建的(high), 确认时也按 fdc_id 复用, 不重复建
    resp = await _upload(client)
    again = resp.json()["lines"][0]
    assert again["ingredient_id"] == ing.id and again["confidence"] == "high"
    assert again["new_ingredient"] is None and again["prediction"]["source"] == "branded"
    assert Decimal(again["amount"]) == 2 and again["unit"] == "盒"   # 之前建的也按盒
    resp = await client.post("/receipts", json=body)
    assert resp.status_code == 201
    assert len((await db.execute(by_fdc)).all()) == 1


async def test_exact_library_match_stays_preselected(api_client, monkeypatch, branded_api):
    """库里完全对上的(用户常用的通用食材)照旧预选, 品牌商品只作为「新食物」备选, 量不动。"""
    client, db, user = api_client
    tofu = await make_ingredient(db, "tofu", name_i18n={"en": "tofu", "zh": "豆腐"})
    branded_api["responses"]["+house +foods tofu"] = {"foods": [
        _food(7, "TOFU, MEDIUM FIRM", "House Foods", kcal=70, package="14 oz/396 g")]}
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _receipt({
        "raw_text": "HOUSE FOODS TOFU MED", "kind": "food", "total_price": 2.79,
        "brand": "House Foods", "names": {"en": "tofu", "zh": "豆腐"}, "amount": 400, "unit": "g",
    }))
    line = (await _upload(client)).json()["lines"][0]
    assert line["ingredient_id"] == tofu.id and line["confidence"] == "high"
    assert line["new_ingredient"]["fdc_id"] == "7"
    assert Decimal(line["amount"]) == 400 and line["prediction"]["source"] == "search"


async def test_usda_key_goes_in_header_not_url(monkeypatch):
    """key 不能出现在 URL 里: httpx 报错信息带完整 URL, 会把 key 打进日志。"""
    import httpx

    monkeypatch.setattr(get_settings(), "usda_api_key", "secret-key")
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(503, request=request)
    real = httpx.AsyncClient
    monkeypatch.setattr(usda.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    with pytest.raises(httpx.HTTPStatusError) as err:
        await usda._search_branded("+alexia fries")
    assert seen[0].headers["X-Api-Key"] == "secret-key"
    assert "secret-key" not in str(seen[0].url) and "secret-key" not in str(err.value)


async def test_no_package_weight_uses_ai_estimate_as_bottle(api_client, monkeypatch, branded_api):
    """品牌库没写整包净重(Fairlife 牛奶): 用模型估的量折成一瓶多少克, 按「瓶」预填、标估算;
    确认后新食物的展示单位是瓶。估不出的照旧让用户填克。"""
    client, db, user = api_client
    branded_api["responses"]["+fairlife 2% milk"] = {"foods": [
        _food(9, "FAIRLIFE 2% REDUCED FAT MILK", "Fairlife", kcal=50)]}
    branded_api["responses"]["+first +street heavy whipping cream"] = {"foods": [
        _food(10, "FIRST STREET HEAVY WHIPPING CREAM", "First Street", kcal=340)]}
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _receipt(
        {"raw_text": "Fairlife 2% Milk", "kind": "food", "total_price": 5.49, "quantity": 1,
         "brand": "Fairlife", "names": {"en": "2% milk"}, "amount": 52, "unit": "fl oz",
         "amount_is_estimate": True},
        {"raw_text": "First Street Heavy Whip", "kind": "food", "total_price": 4.99,
         "brand": "First Street", "names": {"en": "heavy whipping cream"}},
        {"raw_text": "First Street Heavy Whip", "kind": "food", "total_price": 4.99,
         "brand": "First Street", "names": {"en": "heavy whipping cream"},
         "package_size": "16 FL OZ"},
    ))
    milk, cream, cream2 = (await _upload(client)).json()["lines"]
    ni = milk["new_ingredient"]
    assert ni["package_unit"] == "瓶" and ni["package_estimated"] is True
    assert Decimal(ni["package_grams"]) == Decimal("1537.8")          # 52 fl oz ≈ 1538 ml ≈ g
    assert Decimal(milk["amount"]) == 1 and milk["unit"] == "瓶" and milk["amount_estimated"]
    assert cream["new_ingredient"]["package_grams"] is None and cream["amount"] is None
    assert cream["unit"] == "g"
    # 模型给了一包规格(package_size): 16 fl oz ≈ 473 g, 按瓶
    assert cream2["new_ingredient"]["package_unit"] == "瓶" and cream2["unit"] == "瓶"
    assert Decimal(cream2["new_ingredient"]["package_grams"]) == Decimal("473.2")

    body = {"lines": [{
        "raw_text": milk["raw_text"], "kind": "food", "total_price": "5.49",
        "stock_in": {"new_ingredient": ni, "input_amount": "1", "input_unit": "瓶",
                     "location": "fridge"},
    }]}
    resp = await client.post("/receipts", json=body)
    assert resp.status_code == 201, resp.text
    ing = (await db.execute(
        select(Ingredient).where(Ingredient.nutrition_ref_fdc_id == "9"))).scalar_one()
    assert ing.default_unit == "瓶" and ing.grams_per_unit == Decimal("1537.8")


async def test_unbranded_package_size_fills_amount(api_client, monkeypatch, branded_api):
    """没对上品牌库、模型也没给量的包装商品: 用一包规格 × 件数预填并标估算, 不留空。"""
    client, db, user = api_client
    await make_ingredient(db, "milk", name_i18n={"en": "milk", "zh": "牛奶"})
    base = {"kind": "food", "total_price": 3.99, "brand": ""}
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _receipt(
        {**base, "raw_text": "Mushrooms", "names": {"en": "mushrooms"}, "quantity": 2,
         "package_size": "8 oz"},
        {**base, "raw_text": "Milk", "names": {"en": "milk"}, "amount": 1,
         "package_size": "10 fl oz"},
        {**base, "raw_text": "Onion", "names": {"en": "onion"}, "amount": 1.37, "unit": "lb",
         "package_size": ""},
        {**base, "raw_text": "Red Onions 0.66 lb @ 1.29 USD/lb", "names": {"en": "red onion"},
         "package_size": "1 lb"},
    ))
    mushrooms, milk, onion, weighed = (await _upload(client)).json()["lines"]
    assert Decimal(mushrooms["amount"]) == 16 and mushrooms["unit"] == "oz"
    assert mushrooms["amount_estimated"] is True
    assert Decimal(milk["amount"]) == Decimal("295.7") and milk["unit"] == "g"
    assert Decimal(onion["amount"]) == Decimal("1.37") and onion["amount_estimated"] is False
    # 原文写着称重 → 用原文的重量, 不用一包规格
    assert Decimal(weighed["amount"]) == Decimal("0.66") and weighed["unit"] == "lb"
    assert weighed["amount_estimated"] is False


async def test_ramen_spellings_and_noodle_soup():
    """辛拉面: 模型写 ramyun 或 ramen 都要对上; 方便面叫「noodle soup」不算别的食物。"""
    shin = {"foods": [_food(20, "SHIN RAMYUN, GOURMET SPICY NOODLE SOUP", "Nongshim")]}
    for name in ("shin ramyun", "shin ramen"):
        assert usda.parse_branded(shin, "NongShim", name).fdc_id == "20"
    soup = {"foods": [_food(21, "MUSHROOM NOODLE SOUP", "Nongshim")]}
    assert usda.parse_branded(soup, "NongShim", "mushrooms") is None


async def test_package_far_from_receipt_uses_estimate(api_client, monkeypatch, branded_api):
    """品牌库那条是多盒装(1190 g), 小票商品常见规格是 14 oz → 用估的, 标估算。"""
    client, _, _ = api_client
    branded_api["responses"]["+house +foods medium tofu"] = {"foods": [
        _food(22, "MEDIUM FIRM TOFU", "House Foods", kcal=70, package="42 oz/1190 g")]}
    line = {"raw_text": "House Foods Tofu", "kind": "food", "total_price": 2.79,
            "brand": "House Foods", "names": {"en": "medium tofu"}}
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _receipt(
        {**line, "package_size": "14 oz"}, {**line, "package_size": "36 oz"}))
    single, multi = (await _upload(client)).json()["lines"]
    assert Decimal(single["new_ingredient"]["package_grams"]) == Decimal("396.9")
    assert single["amount_estimated"] is True and single["unit"] == "盒"
    assert Decimal(multi["new_ingredient"]["package_grams"]) == 1190
    assert multi["amount_estimated"] is False


async def test_branded_variant_must_match():
    """口味 / 品种对不上就不要(Logan「要准确」); 只说包装大小的词不影响。"""
    shin = {"foods": [_food(30, "SHIN BIG BOWL NOODLE SOUP", "Nongshim")]}
    assert usda.parse_branded(shin, "NongShim", "shin ramyun toomba") is None
    coconut = {"foods": [_food(31, "OVEN CRISPY JUMBO COCONUT SHRIMP", "Tastee Choice")]}
    assert usda.parse_branded(coconut, "Tastee Choice", "jumbo breaded shrimp") is None
    chips = {"foods": [_food(32, "TORTILLA CHIPS, NACHO CHEESE", "Doritos")]}
    assert usda.parse_branded(chips, "Doritos", "party size nacho cheese chips").fdc_id == "32"
    assert usda.parse_branded(chips, "Doritos", None) is None       # 只有牌子: 不猜


async def test_parse_strict_picks_the_plain_raw_food():
    def pick(name, *descriptions):
        foods = [_food(i, d, "") for i, d in enumerate(descriptions, 1)]
        m = usda.parse_strict({"foods": foods}, name)
        return m and m.description
    assert pick("mushrooms", "Soup, cream of mushroom, canned", "Mushrooms, shiitake, dried",
                "Mushrooms, enoki, raw", "Mushrooms, white, cooked, boiled",
                "Mushrooms, white, raw") == "Mushrooms, white, raw"
    assert pick("mung bean", "Noodles, mung bean", "Mung beans, mature seeds, sprouted, raw",
                "Mung beans, mature seeds, raw") == "Mung beans, mature seeds, raw"
    sprouts = "Mung beans, mature seeds, sprouted, raw"
    assert pick("mung bean sprouts", "Mung beans, mature seeds, raw", sprouts,
                "Mung beans, mature seeds, sprouted, cooked, boiled") == sprouts
    assert pick("almonds", "Nuts, almonds") == "Nuts, almonds"
    assert pick("potatoes", "Potato flour", "Potatoes, white, raw") == "Potatoes, white, raw"
    milk = "Milk, reduced fat, fluid, 2% milkfat, with added vitamin A and vitamin D"
    assert pick("2% milk", "Milk, evaporated, 2% fat, with added vitamin A", milk) == milk
    assert pick("beer", "Beverages, carbonated, root beer", "Alcoholic beverage, beer, light",
                "Alcoholic beverage, beer, regular, all").endswith("regular, all")
    # 名字里有一个词对不上就不要
    assert pick("shin ramyun toomba", "Soup, ramen noodle, dry", "Noodles, egg, dry") is None


async def test_scan_shows_generic_usda_match(api_client, monkeypatch, branded_api):
    """库里没有的蘑菇: 扫描时就查 USDA, 草稿带记录名和营养; 确认时建成同一条。
    没对上的(Toomba)用 AI 估的营养; 四项全 0 = 没估。"""
    client, db, _ = api_client

    async def strict(query):
        return {"foods": [_food(40, "Mushrooms, white, raw", "", kcal=22)]}
    monkeypatch.setattr(usda, "_search_strict", strict)
    zero = {"calories": 0, "protein": 0, "carbs": 0, "fat": 0}
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _receipt(
        {"raw_text": "Mushrooms", "kind": "food", "brand": "", "names": {"en": "mushrooms"},
         "package_size": "8 oz", "per100g": {**zero, "calories": 99}},
        {"raw_text": "Shin Toomba", "kind": "food", "brand": "NongShim",
         "names": {"en": "shin ramyun toomba"}, "per100g": {**zero, "calories": 430}},
        {"raw_text": "Mystery", "kind": "food", "brand": "", "names": {"en": "mystery"},
         "per100g": zero},
    ))
    mushrooms, shin, mystery = (await _upload(client)).json()["lines"]
    ni = mushrooms["new_ingredient"]
    assert ni["usda_description"] == "Mushrooms, white, raw"
    assert Decimal(ni["per100g"]["calories"]) == 22
    assert shin["new_ingredient"]["usda_description"] is None
    assert Decimal(shin["new_ingredient"]["per100g"]["calories"]) == 430
    assert mystery["new_ingredient"]["per100g"] is None

    stock = {"input_amount": "8", "input_unit": "oz", "location": "fridge"}
    resp = await client.post("/receipts", json={"lines": [
        {"raw_text": ln["raw_text"], "kind": "food",
         "stock_in": {**stock, "new_ingredient": ln["new_ingredient"]}}
        for ln in (mushrooms, shin)]})
    assert resp.status_code == 201, resp.text
    ing = (await db.execute(
        select(Ingredient).where(Ingredient.nutrition_ref_fdc_id == "40"))).scalar_one()
    assert ing.nutrition_source == "usda" and ing.per_100g_calories == 22
    est = (await db.execute(
        select(Ingredient).where(Ingredient.name.ilike("shin ramyun toomba")))).scalar_one()
    assert est.nutrition_source == "ai_estimate" and est.per_100g_calories == 430


async def test_manual_nutrition_and_rename(api_client, monkeypatch, branded_api):
    """I29: 手填营养以用户为准(不查 USDA, 来源留空, 整包仍是 1 盒); 只改名字则营养不变。"""
    client, db, _ = api_client
    queries = []

    async def strict(query):
        queries.append(query)
        return {"foods": [_food(41, "Mushrooms, white, raw", "", kcal=22)]}
    monkeypatch.setattr(usda, "_search_strict", strict)

    def line(ni, amount="1", unit="盒"):
        return {"raw_text": ni["name"], "kind": "food", "stock_in": {
            "input_amount": amount, "input_unit": unit, "location": "pantry",
            "new_ingredient": ni}}
    label = {"name": "辛拉面 Toomba", "names": {"zh": "辛拉面 Toomba"}, "manual_nutrition": True,
             "fdc_id": "999", "package_grams": "137", "package_unit": "盒",
             "per100g": {"calories": 437.96, "protein": 8.03, "carbs": None, "fat": 17.52}}
    resp = await client.post("/receipts", json={"lines": [line(label), line(label)]})
    assert resp.status_code == 201, resp.text
    ing = (await db.execute(
        select(Ingredient).where(Ingredient.name == "辛拉面 Toomba"))).scalar_one()   # 两行同一个
    assert ing.per_100g_calories == Decimal("438.0") and ing.per_100g_carbs is None
    assert ing.nutrition_source is None and ing.nutrition_ref_fdc_id is None
    assert ing.default_unit == "盒" and ing.grams_per_unit == 137
    assert queries == []

    # 同名但营养不同: 新建, 不改旧的
    other = {**label, "per100g": {"calories": 300}}
    assert (await client.post("/receipts", json={"lines": [line(other)]})).status_code == 201
    kcals = (await db.execute(select(Ingredient.per_100g_calories).where(
        Ingredient.name == "辛拉面 Toomba"))).scalars().all()
    assert sorted(kcals) == [300, 438]

    # 只改名字: 仍按改名前的英文名查 USDA
    renamed = {"name": "口蘑", "names": {"zh": "口蘑"}, "usda_name": "mushrooms",
               "per100g": {"calories": 22}}
    assert (await client.post("/receipts", json={"lines": [line(renamed, "100", "g")]})
            ).status_code == 201
    ing = (await db.execute(select(Ingredient).where(Ingredient.name == "口蘑"))).scalar_one()
    assert ing.nutrition_source == "usda" and ing.per_100g_calories == 22
    assert queries == ["mushrooms"]

    # 手填但没热量: 拒绝
    bad = {**label, "per100g": {"protein": 5}}
    assert (await client.post("/receipts", json={"lines": [line(bad)]})).status_code == 422


async def test_multi_pack_counts_inner_packs(api_client, monkeypatch, branded_api):
    """连包按小包入库: 泡面 4 连包 = 4 包; 再扫一次对上已有的, 还是 4 包。"""
    client, db, _ = api_client
    assert services._package_size("4 x 4.83 oz") == (Decimal("19.32"), "oz")
    assert services._multi_pack("6 x 12 fl oz")[::2] == (6, "瓶")
    assert services._multi_pack("14 oz") is None

    noodles = {"raw_text": "NongShim Shin Toomba Ra", "kind": "food", "brand": "NongShim",
               "names": {"en": "shin ramyun toomba"}, "package_size": "4 x 4.83 oz",
               "quantity": 4, "total_price": 6.49,          # 件数 4 其实是 4 连包
               "per100g": {"calories": 430, "protein": 9, "carbs": 60, "fat": 15}}
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _receipt(noodles))
    ln = (await _upload(client)).json()["lines"][0]
    ni = ln["new_ingredient"]
    assert (Decimal(ln["amount"]), ln["unit"], ln["amount_estimated"]) == (4, "包", True)
    assert Decimal(ni["package_grams"]) == Decimal("136.9") and ni["package_estimated"]

    def stock(draft):
        return {"lines": [{"raw_text": "x", "kind": "food", "stock_in": {
            "new_ingredient": draft, "input_amount": 4, "input_unit": "包",
            "location": "pantry"}}]}
    resp = await client.post("/receipts", json=stock(ni))
    assert resp.status_code == 201, resp.text
    ing = (await db.execute(
        select(Ingredient).where(Ingredient.name.ilike("shin ramyun toomba")))).scalar_one()
    assert ing.default_unit == "包" and ing.grams_per_unit == Decimal("136.90")

    ln = (await _upload(client)).json()["lines"][0]
    assert ln["ingredient_id"] == ing.id
    assert (Decimal(ln["amount"]), ln["unit"]) == (4, "包")

    # 查重复用了没有「包」的食材: 按克入库, 不报错
    ing.default_unit, ing.grams_per_unit = "g", 1
    ing.created_by_user_id, ing.visibility = None, "global"
    await db.commit()
    resp = await client.post("/receipts", json=stock(ni))
    assert resp.status_code == 201, resp.text
    items = (await client.get("/inventory")).json()
    assert "547.6" in str(items)


async def test_known_pack_size_beats_model_guess():
    """用户改过「1 瓶 = 739 克」: 再扫时模型估 6 x 12 fl oz(总量差不多)也是 3 瓶。"""
    beer = Ingredient(name="beer", default_unit="瓶", grams_per_unit=Decimal("739"))
    assert services._packs_of(beer, services._multi_pack("6 x 12 fl oz"), Decimal(1)) == 3
    assert services._packs_of(beer, services._multi_pack("3 x 25 fl oz"), Decimal(2)) == 6
    box = Ingredient(name="ramen", default_unit="盒", grams_per_unit=Decimal("548"))
    assert services._packs_of(box, services._multi_pack("4 x 4.83 oz"), Decimal(1)) == 1
    grams = Ingredient(name="rice", default_unit="g", grams_per_unit=Decimal(1))
    assert services._packs_of(grams, services._multi_pack("4 x 4.83 oz"), Decimal(1)) is None


async def test_unprinted_size_is_picked_by_price(api_client, monkeypatch, branded_api):
    """没印规格的按价格挑包装: 啤酒 $8.99 = 3 大罐, 不是 12 罐; 印了规格的、称重的不问。"""
    client, db, _ = api_client
    asked = []

    async def options(message):
        asked.append(message)
        return AiResult({"items": [
            {"index": 0, "options": [{"size": "3 x 25 fl oz", "price": 8.99},
                                     {"size": "12 x 12 fl oz", "price": 15.49}]},
            {"index": 1, "options": [{"size": "14 oz", "price": 2.29},
                                     {"size": "16 oz", "price": 2.69}]},
            {"index": 7, "options": []}, "junk",
        ]}, 300, 200)
    monkeypatch.setattr(ai_client, "generate_package_options_raw", options)
    food = {"kind": "food", "brand": ""}
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _receipt(
        {**food, "raw_text": "Budweiser Cans", "names": {"en": "lager"}, "quantity": 12,
         "package_size": "12 x 12 fl oz", "total_price": 8.99},
        {**food, "raw_text": "Tofu Medium", "names": {"en": "tofu medium"},
         "package_size": "14 oz", "total_price": 2.79},
        {**food, "raw_text": "Chips 9 OZ", "names": {"en": "chips"},
         "package_size": "9 oz", "total_price": 5},
        {**food, "raw_text": "Red Onions 0.66 lb @ 1.29", "names": {"en": "red onions"},
         "package_size": "", "total_price": 0.85},
    ))
    beer, tofu, chips, onions = (await _upload(client)).json()["lines"]
    assert (Decimal(beer["amount"]), beer["unit"]) == (3, "瓶")
    assert (Decimal(tofu["amount"]), tofu["unit"]) == (14, "oz")     # 差不多就不跳到 16 oz
    assert (Decimal(chips["amount"]), Decimal(onions["amount"])) == (9, Decimal("0.66"))
    assert len(asked) == 1 and "Chips" not in asked[0] and "Onions" not in asked[0]

    # 问不到: 保留识别时估的
    async def busy(message):
        raise ai_client.AiError("503", retryable=True)
    monkeypatch.setattr(ai_client, "generate_package_options_raw", busy)
    resp = await _upload(client)
    assert resp.status_code == 200 and Decimal(resp.json()["lines"][0]["amount"]) == 12


async def test_package_in_text_is_shown_in_chinese_name(api_client, monkeypatch, branded_api):
    """原文写 Package 的: 中文名带「（包装）」, 但仍能对上库里的「豆芽」。"""
    client, db, _ = api_client
    line = {"raw_text": "Mung Bean Package", "kind": "food", "brand": "",
            "names": {"en": "mung bean sprouts", "zh": "豆芽"}, "package_size": "12 oz"}
    monkeypatch.setattr(ai_client, "generate_receipt_raw", _receipt(line))
    ln = (await _upload(client)).json()["lines"][0]
    assert ln["new_ingredient"]["name"] == "豆芽（包装）"
    assert ln["new_ingredient"]["names"]["en"] == "mung bean sprouts"

    await make_ingredient(db, "豆芽")
    await db.commit()
    ln = (await _upload(client)).json()["lines"][0]
    assert ln["confidence"] == "high" and ln["new_ingredient"] is None
