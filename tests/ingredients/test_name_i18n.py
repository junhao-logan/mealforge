# tests/ingredients/test_name_i18n.py
"""内置食材多语言名(I18N-3): 迁移数据 / 种子 / 接口 / 搜索 / 排序 / AI 去重与 grounding。"""
import importlib.util
from datetime import timedelta
from pathlib import Path

import pytest

from app.ai.services import _dedupe_or_create_ingredient, _ingredient_palette, _variant_catalog
from app.ingredients.access import escape_like, local_name
from app.ingredients.seed_ingredients import build_rows, load_manifest, manifest_name_i18n
from tests.factories import make_ingredient, make_stock, make_user, make_variant, utc_today

ASYNC = pytest.mark.asyncio(loop_scope="session")
ROOT = Path(__file__).resolve().parents[2]
CHICKEN = {"en": "Chicken breast (raw)", "zh": "鸡胸肉（生）"}


def _migration_seed_names() -> dict:
    path = ROOT / "alembic" / "versions" / "c2d8f4a61b93_ingredient_name_i18n.py"
    spec = importlib.util.spec_from_file_location("mig_name_i18n", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.SEED_NAMES


# ---------- 种子 / 迁移 ----------

def test_migration_data_matches_manifest():
    """迁移里写死的回填数据(已发布迁移必须可重放)与 manifest 一致: 改了一边忘了另一边就红。"""
    manifest = load_manifest()
    assert _migration_seed_names() == {fdc: m["name_i18n"] for fdc, m in manifest.items()}
    assert len(manifest) == 15
    assert all({"en", "zh"} <= set(m["name_i18n"]) for m in manifest.values())


def test_manifest_name_columns_feed_name_i18n():
    row = {"fdc_id": "1", "name": " Egg ", "name_zh": "鸡蛋", "name_ja": "", "category": "x"}
    assert manifest_name_i18n(row) == {"en": "Egg", "zh": "鸡蛋"}     # 空列不进


def test_seed_rows_carry_name_i18n():
    manifest = load_manifest()
    rows = build_rows(manifest, {fdc: {"calories": None, "protein": None, "fat": None,
                                       "carbs": None} for fdc in manifest})
    chicken = next(r for r in rows if r["usda_fdc_id"] == "2646170")
    assert chicken["name_i18n"] == CHICKEN
    assert chicken["name"] == "Chicken breast (raw)"      # 规范名不变


# ---------- 挑名字 ----------

@pytest.mark.parametrize("lang,expected", [
    ("zh", "鸡胸肉（生）"), ("zh-CN", "鸡胸肉（生）"), ("en", "Chicken breast (raw)"),
    ("fr", "canon"), (None, "canon"),
])
def test_local_name_fallback_order(lang, expected):
    assert local_name("canon", CHICKEN, lang) == expected


def test_escape_like():
    assert escape_like("2%_\\") == "2\\%\\_\\\\"


# ---------- 接口 ----------

@ASYNC
async def test_ingredient_list_returns_name_i18n(api_client):
    client, session, _ = api_client
    ing = await make_ingredient(session, "chicken i18n", name_i18n=CHICKEN)
    body = (await client.get("/ingredients", params={"name": "chicken i18n"})).json()
    assert [(x["id"], x["name_i18n"]) for x in body] == [(ing.id, CHICKEN)]


@ASYNC
async def test_search_matches_translation_prefix(api_client):
    """中文界面搜「鸡胸」能找到英文规范名的种子。"""
    client, session, _ = api_client
    ing = await make_ingredient(session, "zz chicken", name_i18n={"zh": "鸡胸肉测试"})
    body = (await client.get("/ingredients", params={"name": "鸡胸肉测"})).json()
    assert [x["id"] for x in body] == [ing.id]


@ASYNC
async def test_search_escapes_like_wildcards(api_client):
    """搜「2%」以前会把 % 当通配符匹配一切。"""
    client, session, _ = api_client
    milk = await make_ingredient(session, "2% milk test")
    await make_ingredient(session, "2x beef test")
    body = (await client.get("/ingredients", params={"name": "2%", "limit": 100})).json()
    assert [x["id"] for x in body] == [milk.id]
    body = (await client.get("/ingredients", params={"name": "2_", "limit": 100})).json()
    assert body == []


@ASYNC
async def test_sort_by_name_follows_language(api_client):
    """sort=name&lang=zh 按译名排; 不带 lang 按规范名。
    用码位序与拼音序一致的字(八 ba < 鸡 ji), 结果不依赖库的排序规则。"""
    client, session, _ = api_client
    a = await make_ingredient(session, "qq aa", name_i18n={"zh": "鸡"})
    b = await make_ingredient(session, "qq zz", name_i18n={"zh": "八"})

    async def order(**params):
        body = (await client.get("/ingredients", params={
            "name": "qq", "sort": "name", "limit": 100, **params})).json()
        return [x["id"] for x in body]

    assert await order() == [a.id, b.id]
    assert await order(lang="zh") == [b.id, a.id]
    assert await order(lang="zh-CN") == [b.id, a.id]       # 基础语言码兜底
    assert await order(lang="en") == [a.id, b.id]          # 没 en 译名 → 规范名


@ASYNC
async def test_sort_zh_is_pinyin_order(api_client):
    """中文按拼音排(I18N-5): 选码位序与拼音序相反的词, 码位序下会排成 牛肉 < 豆腐 < 鸡蛋。
    没有中文名的按英文规范名排在中文后面(ICU 中文规则里拉丁字母在汉字之后)。"""
    client, session, _ = api_client
    egg = await make_ingredient(session, "py egg", name_i18n={"zh": "鸡蛋"})       # ji
    beef = await make_ingredient(session, "py beef", name_i18n={"zh": "牛肉"})      # niu
    tofu = await make_ingredient(session, "py tofu", name_i18n={"zh": "豆腐"})      # dou
    apple = await make_ingredient(session, "py apple", name_i18n={"zh": "苹果"})    # ping
    plain = await make_ingredient(session, "py plain")                              # 无中文名

    async def order(lang):
        body = (await client.get("/ingredients", params={
            "name": "py", "sort": "name", "lang": lang, "limit": 100})).json()
        return [x["id"] for x in body]

    pinyin = [tofu.id, egg.id, beef.id, apple.id, plain.id]
    assert await order("zh") == pinyin
    assert await order("zh-CN") == pinyin                  # 基础语言码同样走拼音序
    assert await order("en") == [apple.id, beef.id, egg.id, plain.id, tofu.id]   # 英文不受影响


@ASYNC
async def test_sort_lang_validated(api_client):
    client, _, _ = api_client
    r = await client.get("/ingredients", params={"sort": "name", "lang": "zh'; drop"})
    assert r.status_code == 422


@ASYNC
async def test_inventory_and_recipe_carry_name_i18n(api_client):
    client, session, user = api_client
    ing = await make_ingredient(session, "egg i18n", name_i18n={"zh": "鸡蛋"})
    await make_stock(session, user, ing, 100, expires_at=utc_today() + timedelta(days=3))
    variant = await make_variant(session, (ing, 50))

    inv = (await client.get("/inventory")).json()
    assert next(x for x in inv if x["ingredient_id"] == ing.id)["ingredient_name_i18n"] == {
        "zh": "鸡蛋"}

    res = (await client.get("/inventory/reservations")).json()
    assert res["ingredients"][str(ing.id)]["name_i18n"] == {"zh": "鸡蛋"}

    recipe = (await client.get(f"/recipes/{variant.recipe_id}")).json()
    line = recipe["variants"][0]["ingredients"][0]
    assert (line["ingredient_name"], line["ingredient_name_i18n"]) == ("egg i18n", {"zh": "鸡蛋"})


# ---------- AI ----------

@ASYNC
async def test_ai_dedupe_matches_translated_name(db):
    """中文生成的新食材名命中英文规范名的种子 → 复用库里的准确营养, 不新建。"""
    user = await make_user(db, clerk="u_i18n_dedupe")
    seed = await make_ingredient(db, "chicken breast (raw) t", name_i18n={"zh": "鸡胸肉（生）t"})
    got = await _dedupe_or_create_ingredient(db, user, " 鸡胸肉（生）T ", {"calories": 1})
    assert got.id == seed.id


@ASYNC
async def test_ai_dedupe_prefers_canonical_match(db):
    user = await make_user(db, clerk="u_i18n_dedupe2")
    await make_ingredient(db, "other", name_i18n={"en": "tofu t"})
    canonical = await make_ingredient(db, "tofu t")
    got = await _dedupe_or_create_ingredient(db, user, "Tofu T", None)
    assert got.id == canonical.id


@ASYNC
async def test_ai_grounding_names_follow_language(db):
    user = await make_user(db, clerk="u_i18n_palette")
    ing = await make_ingredient(db, "spinach t", name_i18n={"zh": "菠菜t"})
    await make_variant(db, (ing, 30))

    zh = {p["id"]: p["name"] for p in await _ingredient_palette(db, user.id, language="zh")}
    en = {p["id"]: p["name"] for p in await _ingredient_palette(db, user.id, language="en")}
    assert (zh[ing.id], en[ing.id]) == ("菠菜t", "spinach t")

    catalog = await _variant_catalog(db, user.id, "zh")
    assert any(c["ingredients"] == ["菠菜t"] for c in catalog)
