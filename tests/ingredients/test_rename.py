# tests/ingredients/test_rename.py
"""I34: 自己的食材入库后也能改名; 改的是当前语言看到的那个名字, 其他语言的名字留着。"""
import pytest

from tests.factories import error_code, make_ingredient, make_stock, make_user

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _mine(db, user, name, i18n=None):
    ing = await make_ingredient(
        db, name, visibility="private", created_by=user.id, name_i18n=i18n)
    await db.commit()
    return ing


async def _search_ids(client, q):
    return [i["id"] for i in (await client.get("/ingredients", params={"name": q})).json()]


async def test_rename_changes_shown_language_only(api_client):
    client, db, user = api_client
    ing = await _mine(db, user, "beef reduced sodium broth",
                      {"en": "beef reduced sodium broth", "zh": "低钠牛肉汤"})
    await make_stock(db, user, ing, 907)
    await db.commit()

    r = await client.patch(f"/ingredients/{ing.id}", json={"name": "  牛肉高汤 ", "lang": "zh-CN"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "beef reduced sodium broth"
    assert r.json()["name_i18n"] == {"en": "beef reduced sodium broth", "zh": "牛肉高汤"}

    brief = (await client.get("/inventory/reservations")).json()["ingredients"][str(ing.id)]
    assert brief["name_i18n"]["zh"] == "牛肉高汤"
    # 新名字、英文名都搜得到, 旧中文名搜不到
    assert await _search_ids(client, "牛肉高汤") == [ing.id]
    assert await _search_ids(client, "reduced sodium") == [ing.id]
    assert await _search_ids(client, "低钠牛肉汤") == []


async def test_rename_updates_canonical_name_when_it_is_the_one_shown(api_client):
    client, db, user = api_client
    # 规范名就是中文名: 两处一起改, 不留旧名字
    both = await _mine(db, user, "低钠牛肉汤乙", {"zh": "低钠牛肉汤乙", "en": "beef broth i34"})
    r = await client.patch(f"/ingredients/{both.id}", json={"name": "高汤乙", "lang": "zh"})
    assert r.json()["name"] == "高汤乙"
    assert r.json()["name_i18n"] == {"zh": "高汤乙", "en": "beef broth i34"}
    assert await _search_ids(client, "低钠牛肉汤乙") == []

    # 没有当前语言的译名: 看到的是规范名, 改规范名
    plain = await _mine(db, user, "good gather i34 broth")
    r = await client.patch(
        f"/ingredients/{plain.id}", json={"name": "Beef  Stock I34", "lang": "zh"})
    assert (r.json()["name"], r.json()["name_i18n"]) == ("Beef Stock I34", {})
    assert await _search_ids(client, "beef stock i34") == [plain.id]


async def test_rename_rejects_others_builtin_and_blank(api_client):
    client, db, user = api_client
    other_user = await make_user(db, "u_other_i34")
    builtin = await make_ingredient(db, "builtin i34")
    theirs = await make_ingredient(
        db, "theirs i34", visibility="private", created_by=other_user.id)
    mine = await _mine(db, user, "mine i34")

    r = await client.patch(f"/ingredients/{builtin.id}", json={"name": "x", "lang": "zh"})
    assert r.status_code == 403 and error_code(r) == "ingredient.not_editable"
    r = await client.patch(f"/ingredients/{theirs.id}", json={"name": "x", "lang": "zh"})
    assert r.status_code == 404
    for bad in ("", "   ", "x" * 201):
        r = await client.patch(f"/ingredients/{mine.id}", json={"name": bad, "lang": "zh"})
        assert r.status_code == 422
    await db.refresh(mine)
    assert mine.name == "mine i34"
