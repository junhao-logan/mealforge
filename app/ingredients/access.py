# app/ingredients/access.py
"""食材的共享小工具: 名字规范化、可见性(I11)、按 id 批量取名字与单位。

之前这三件事在 ingredients / recipes / ai / inventory / shopping 各写一份,
其中几处创建端点**漏了可见性校验** —— 能引用别人的私有食材(名字随后出现在自己的库存 / 采购里)。
统一到这里, 所有「用户传 ingredient_id 进来」的写入口都走 `ensure_visible_ingredients`。
"""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.ingredients.models import Ingredient


def normalize_name(name: str) -> str:
    """lower + 去首尾空白 + 折叠连续空格。搜索、入库、种子、AI 去重共用。"""
    return " ".join(name.lower().split())


def escape_like(term: str) -> str:
    """LIKE 通配符转义(配合 escape='\\'): 搜「2%」不再匹配一切。"""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def translated_name_equals(norm: str):
    """任一译名(I18N-3)规范化后等于 norm。AI 新食材去重用。"""
    names = func.jsonb_each_text(Ingredient.name_i18n).table_valued("key", "value")
    return exists(select(1).select_from(names).where(func.lower(func.btrim(names.c.value)) == norm))


def name_prefix_match(term: str):
    """搜索条件: 规范名或任一译名前缀匹配(中文界面搜「鸡胸」也能找到英文规范名的种子)。

    规范名分支走 name_normalized 索引; 译名分支是 EXISTS(jsonb_each_text) 逐行展开,
    走不了索引(技术债 #21, 第 3 批 pg_trgm 时解决)。
    """
    pattern = escape_like(normalize_name(term)) + "%"
    names = func.jsonb_each_text(Ingredient.name_i18n).table_valued("key", "value")
    in_translations = exists(
        select(1).select_from(names).where(func.lower(names.c.value).like(pattern, escape="\\"))
    )
    return or_(Ingredient.name_normalized.like(pattern, escape="\\"), in_translations)


def localized_sort_key(lang: str | None):
    """按某语言的名字排序: 精确语言码 → 基础语言码(zh-CN → zh)→ 规范名。
    与前端 localName 同一顺序。"""
    if not lang:
        return Ingredient.name_normalized
    candidates = [func.lower(Ingredient.name_i18n[lang].astext)]
    base = lang.split("-")[0]
    if base != lang:
        candidates.append(func.lower(Ingredient.name_i18n[base].astext))
    return func.coalesce(*candidates, Ingredient.name_normalized)


def local_name(name: str, name_i18n: dict | None, lang: str | None) -> str:
    """按语言挑名字: 精确语言码 → 基础语言码 → 规范名(与前端 lib/localName.js 同一规则)。"""
    names = name_i18n or {}
    if lang:
        for key in (lang, lang.split("-")[0]):
            if names.get(key):
                return names[key]
    return name


def visible_to(user_id):
    """可见性条件(I11): global 的 + 自己建的私有。"""
    return or_(Ingredient.visibility == "global", Ingredient.created_by_user_id == user_id)


async def ensure_visible_ingredients(
    db: AsyncSession, user_id, ids: Iterable[int]
) -> dict[int, Ingredient]:
    """按 id 批量取「当前用户看得见」的食材; 有任何一个不存在或不可见 → 404(不泄漏存在性)。"""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    found = {
        ing.id: ing for ing in (await db.execute(
            select(Ingredient).where(Ingredient.id.in_(wanted), visible_to(user_id))
        )).scalars().all()
    }
    missing = sorted(wanted - found.keys())
    if missing:
        raise AppError(
            404, "ingredient.not_found", f"Ingredient {missing[0]} not found", id=missing[0]
        )
    return found


async def ingredient_briefs(db: AsyncSession, ids: Iterable[int]) -> dict[int, dict]:
    """食材名 + 规范单位(前端不必再分页拉 /ingredients, 也不会把「块」写成 g)。

    调用方传入的 id 都来自用户自己的数据(库存 / 清单 / 餐次), 可见性已在写入时保证。
    """
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {
        ing.id: {
            "name": ing.name,
            "name_i18n": ing.name_i18n or {},
            "unit": ing.nutrition_basis_unit or "g",
        }
        for ing in (await db.execute(
            select(Ingredient).where(Ingredient.id.in_(wanted))
        )).scalars().all()
    }
