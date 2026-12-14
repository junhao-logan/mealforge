# tests/ingredients/test_usda_portions.py
"""E6(修订 10): USDA 份量 → 内置单位。外部 API 一律 mock(云端测试连不到 USDA)。

样例的字段结构照 FDC API /v1/foods(format=full)的 foodPortions:
SR Legacy 的单位词在 modifier 开头(measureUnit = undetermined), Foundation 的在 measureUnit.name。
"""
from contextlib import asynccontextmanager
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

import app.ai.usda as usda
import app.ops.import_usda_portions as ops
from app.ai.services import build_ai_recipe
from app.auth.dependencies import get_current_user
from app.core.config import get_settings
from app.ingredients.models import Ingredient, IngredientUnit
from app.ingredients.usda_portions import import_builtin_units, parse_portions
from app.main import app
from app.users.models import User

ASYNC = pytest.mark.asyncio(loop_scope="session")

UNDET = {"id": 9999, "name": "undetermined", "abbreviation": "undetermined"}

EGG_SR = {"fdcId": 171287, "dataType": "SR Legacy", "foodPortions": [
    {"amount": 1, "modifier": "cup (4.86 large eggs)", "gramWeight": 243, "sequenceNumber": 1,
     "measureUnit": UNDET},
    {"amount": 1, "modifier": "extra large", "gramWeight": 56, "sequenceNumber": 2,
     "measureUnit": UNDET},
    {"amount": 1, "modifier": "jumbo", "gramWeight": 63, "sequenceNumber": 3, "measureUnit": UNDET},
    {"amount": 1, "modifier": "large", "gramWeight": 50, "sequenceNumber": 4, "measureUnit": UNDET},
    {"amount": 1, "modifier": "medium", "gramWeight": 44, "sequenceNumber": 5,
     "measureUnit": UNDET},
    {"amount": 1, "modifier": "small", "gramWeight": 38, "sequenceNumber": 6,
     "measureUnit": UNDET},
]}

ONION_FOUNDATION = {"fdcId": 170000, "dataType": "Foundation", "foodPortions": [
    {"value": 1, "amount": 1, "measureUnit": {"id": 1000, "name": "cup"}, "modifier": "chopped",
     "gramWeight": 160, "sequenceNumber": 1},
    {"amount": 0.5, "measureUnit": {"id": 1000, "name": "cup"}, "modifier": "sliced",
     "gramWeight": 57.5, "sequenceNumber": 2},
    {"amount": 1, "measureUnit": {"id": 1001, "name": "tablespoon"}, "modifier": "chopped",
     "gramWeight": 10, "sequenceNumber": 3},
    {"amount": 1, "measureUnit": UNDET, "modifier": "slice, large (1/4\" thick)",
     "gramWeight": 38, "sequenceNumber": 4},
    {"amount": 1, "measureUnit": UNDET, "modifier": "slice", "gramWeight": 14,
     "sequenceNumber": 9},
    {"amount": 1, "measureUnit": UNDET, "modifier": "medium (2-1/2\" dia)", "gramWeight": 110,
     "sequenceNumber": 5},
    {"amount": 1, "measureUnit": UNDET, "modifier": "package (10 oz)", "gramWeight": 284,
     "sequenceNumber": 6},
    {"amount": 1, "measureUnit": UNDET, "modifier": "small", "gramWeight": 0, "sequenceNumber": 7},
    {"amount": 0, "measureUnit": UNDET, "modifier": "large", "gramWeight": 150,
     "sequenceNumber": 8},
]}


# ---------- 解析 ----------

def test_parse_sr_legacy_whitelist_only():
    p = parse_portions(EGG_SR)
    assert p.units == {
        "cup": Decimal("243"), "large": Decimal("50"),
        "medium": Decimal("44"), "small": Decimal("38"),
    }
    assert any("extra large" in s for s in p.skipped) and any("jumbo" in s for s in p.skipped)


def test_parse_foundation_per_one_unit_and_preference():
    """Foundation 单位在 measureUnit; 按每 1 个折算; 同名优先没修饰语的, 再按 USDA 顺序;
    克数 0 / 数量 0 / 不在白名单的跳过。"""
    p = parse_portions(ONION_FOUNDATION)
    assert p.units == {
        "cup": Decimal("160"),          # chopped(序号 1)胜过 0.5 cup sliced(= 115)
        "tbsp": Decimal("10"),
        "slice": Decimal("14"),         # 没修饰语的「slice」胜过排在前面的「slice, large」
        "medium": Decimal("110"),
    }
    assert any("package" in s for s in p.skipped)
    assert len(p.skipped) == 3          # package + 0 g 的 small + 数量 0 的 large


def test_parse_tolerates_missing_or_odd_fields():
    assert parse_portions({}).units == {}
    odd = [None, {"modifier": "large"}, {"gramWeight": "x"}]
    assert parse_portions({"foodPortions": odd}).units == {}


# ---------- 写成内置单位 ----------

async def _egg(db, **kw) -> Ingredient:
    ing = Ingredient(
        name=kw.pop("name", "egg p"), name_normalized="egg p", visibility="global",
        per_100g_calories=Decimal("143"), nutrition_basis_amount=Decimal("100"),
        nutrition_basis_unit="g", default_unit="piece", grams_per_unit=Decimal("50"),
        usda_fdc_id=kw.pop("usda_fdc_id", "171287"), **kw,
    )
    db.add(ing)
    await db.flush()
    return ing


async def _builtin(db, ing_id) -> dict[str, Decimal]:
    rows = (await db.execute(select(IngredientUnit).where(
        IngredientUnit.ingredient_id == ing_id, IngredientUnit.created_by_user_id.is_(None),
    ))).scalars().all()
    return {r.unit: r.amount_in_canonical for r in rows}


@ASYNC
async def test_import_writes_builtin_units_and_is_idempotent(db):
    egg = await _egg(db)
    portions = {"171287": parse_portions(EGG_SR).units}
    [res] = await import_builtin_units(db, [egg], portions)
    assert set(res.added) == {"cup", "large", "medium", "small"} and res.existing == []
    assert await _builtin(db, egg.id) == {
        "cup": Decimal("243"), "large": Decimal("50"),
        "medium": Decimal("44"), "small": Decimal("38"),
    }
    [again] = await import_builtin_units(db, [egg], portions)       # 再跑一次: 全部跳过
    assert again.added == {} and set(again.existing) == {"cup", "large", "medium", "small"}


@ASYNC
async def test_import_skips_existing_names_and_non_gram_foods(db):
    """展示单位同名(菠菜 cup = 30 g)不覆盖; ml 食材不导(gramWeight 是克)。"""
    spinach = await _egg(db, name="spinach p", usda_fdc_id="168462")
    spinach.default_unit, spinach.grams_per_unit = "cup", Decimal("30")
    milk = await _egg(db, name="milk p", usda_fdc_id="322892")
    milk.nutrition_basis_unit = "ml"
    await db.flush()
    results = await import_builtin_units(db, [spinach, milk], {
        "168462": {"cup": Decimal("30.5"), "tbsp": Decimal("2")},
        "322892": {"cup": Decimal("244")},
    })
    assert len(results) == 1 and results[0].existing == ["cup"]
    assert await _builtin(db, spinach.id) == {"tbsp": Decimal("2")}
    assert await _builtin(db, milk.id) == {}


@ASYNC
async def test_private_unit_wins_over_imported_builtin(api_client):
    """用户之前自己加了「large = 60 g」, 之后导入 USDA 的 large = 50 g: 本人仍看到自己的 60,
    别人看到 USDA 的 50; 本人删掉自己的之后回到 50。"""
    client, db, user = api_client
    egg = await _egg(db)
    r = await client.post(
        f"/ingredients/{egg.id}/units", json={"unit": "large", "amount_in_canonical": 60})
    mine_id = next(o["id"] for o in r.json()["unit_options"] if o["unit"] == "large")
    await import_builtin_units(db, [egg], {"171287": {"large": Decimal("50")}})

    def large(body):
        [opt] = [o for o in body["unit_options"] if o["unit"] == "large"]
        return Decimal(opt["amount_in_canonical"]), opt["kind"]

    r = await client.get("/ingredients", params={"name": "egg p"})
    assert large(r.json()[0]) == (60, "custom")

    other = User(clerk_user_id="other_portion_user")
    db.add(other)
    await db.flush()
    app.dependency_overrides[get_current_user] = lambda: other
    try:
        r = await client.get("/ingredients", params={"name": "egg p"})
        assert large(r.json()[0]) == (50, "builtin")
    finally:
        app.dependency_overrides[get_current_user] = lambda: user

    r = await client.delete(f"/ingredients/{egg.id}/units/{mine_id}")
    assert large(r.json()) == (50, "builtin")


# ---------- AI 新建食材时顺带导入 ----------

@pytest.fixture
def fake_usda(monkeypatch):
    monkeypatch.setattr(get_settings(), "usda_api_key", "test-key")
    store, state = {}, {"search": {}, "foods": {}, "food_calls": [], "error": None}

    async def get(_r, key):
        return store.get(key)

    async def set_(_r, key, value, ttl=0):
        store[key] = value

    async def search(query):
        return state["search"].get(query, {"foods": []})

    async def foods(fdc_ids, timeout=None):
        state["food_calls"].append(list(fdc_ids))
        state["timeout"] = timeout
        if state["error"]:
            raise state["error"]
        return [state["foods"][x] for x in fdc_ids if x in state["foods"]]
    monkeypatch.setattr(usda, "cache_get", get)
    monkeypatch.setattr(usda, "cache_set", set_)
    monkeypatch.setattr(usda, "_search", search)
    monkeypatch.setattr(usda, "fetch_foods", foods)
    return state


def _search_hit(fdc_id, kcal=143):
    return {"foods": [{"fdcId": fdc_id, "description": "Egg, whole, raw",
                       "foodNutrients": [{"nutrientId": 1008, "value": kcal}]}]}


def _recipe(name):
    return {"name": "蒸蛋", "instructions": "蒸", "ingredients": [
        {"new_name": name, "names": {"en": name}, "amount": 100}]}


@ASYNC
async def test_ai_new_food_gets_usda_portions(db, fake_usda):
    fake_usda["search"]["duck egg q"] = _search_hit(9101)
    fake_usda["foods"]["9101"] = {**EGG_SR, "fdcId": 9101}
    user = User(clerk_user_id="u_portion_ai")
    db.add(user)
    await db.flush()
    recipe = await build_ai_recipe(db, user, _recipe("Duck egg q"))
    ing_id = recipe.variants[0].ingredients[0].ingredient_id
    assert set(await _builtin(db, ing_id)) == {"cup", "large", "medium", "small"}
    assert recipe.variants[0].ingredients[0].quantity_grams == 100      # 新食材用量仍按克

    # 同一条 USDA 记录第二次: 走缓存, 不再调接口
    await usda.portions_for(["9101"])
    assert fake_usda["food_calls"] == [["9101"]]


@ASYNC
async def test_ai_portion_failure_does_not_block_recipe(db, fake_usda):
    fake_usda["search"]["goose egg q"] = _search_hit(9102)
    fake_usda["error"] = httpx.ConnectTimeout("timeout")
    user = User(clerk_user_id="u_portion_fail")
    db.add(user)
    await db.flush()
    recipe = await build_ai_recipe(db, user, _recipe("Goose egg q"))
    ing_id = recipe.variants[0].ingredients[0].ingredient_id
    assert await _builtin(db, ing_id) == {}
    fake_usda["error"] = None                       # 出错不缓存: 下次会重试
    fake_usda["foods"]["9102"] = {**EGG_SR, "fdcId": 9102}
    assert "large" in (await usda.portions_for(["9102"]))["9102"]


@ASYNC
async def test_ai_food_without_usda_skips_portions(db, fake_usda):
    user = User(clerk_user_id="u_portion_none")
    db.add(user)
    await db.flush()
    await build_ai_recipe(db, user, _recipe("Mystery sauce q"))
    assert fake_usda["food_calls"] == []


# ---------- 运维命令: 默认 dry-run ----------

@ASYNC
async def test_ops_dry_run_writes_nothing_then_apply(db, fake_usda, monkeypatch, capsys):
    egg = await _egg(db)
    fake_usda["foods"]["171287"] = EGG_SR

    @asynccontextmanager
    async def session():
        yield db
    monkeypatch.setattr(ops, "SessionLocal", session)

    assert await ops.run(apply=False) == 0
    out = capsys.readouterr().out
    assert fake_usda["timeout"] == ops.OPS_TIMEOUT_SECONDS       # 不用 AI 路径的 3 秒
    assert "DRY-RUN" in out and "+ large = 50 g" in out and "jumbo" in out
    assert await _builtin(db, egg.id) == {}

    assert await ops.run(apply=True) == 0
    assert set(await _builtin(db, egg.id)) == {"cup", "large", "medium", "small"}
    assert await ops.run(apply=True) == 0
    assert "已有同名, 跳过" in capsys.readouterr().out


@ASYNC
async def test_ops_needs_api_key(monkeypatch, capsys):
    monkeypatch.setattr(get_settings(), "usda_api_key", "")
    assert await ops.run(apply=False) == 1


def test_ops_script_registers_models_on_its_own():
    """线上是 `python -m app.ops.import_usda_portions` 单独跑, 不经过 app.main:
    脚本自己 import 的模型要够 SQLAlchemy 排出写入顺序(ingredient_units → users 外键)。
    测试进程里 conftest 已 import 全部模型, 所以开一个干净的子进程验证。"""
    import os
    import subprocess
    import sys
    code = (
        "import app.ops.import_usda_portions\n"
        "from app.core.database import Base\n"
        "from sqlalchemy.orm import configure_mappers\n"
        "configure_mappers()\n"
        "print([t.name for t in Base.metadata.sorted_tables])\n"
    )
    env = {**os.environ, "CLERK_ISSUER": os.environ.get("CLERK_ISSUER", "https://ci.placeholder.test")}
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, check=False,
    )
    assert out.returncode == 0, out.stderr
    assert "users" in out.stdout and "ingredient_units" in out.stdout
