from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.core.database import get_db
from app.ingredients.access import (
    FUZZY_THRESHOLD,
    fuzzy_eligible,
    localized_sort_key,
    name_contains,
    name_match_rank,
    name_similar,
    normalize_name,
    similarity_distance,
    visible_to,
)
from app.ingredients.models import Ingredient
from app.ingredients.schemas import IngredientCreate, IngredientRead
from app.users.models import User

router = APIRouter(prefix="/ingredients", tags=["ingredients"])


@router.get("", response_model=list[IngredientRead])
async def list_ingredients(
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    # 分页: offset/limit 风格。limit 设上限 100 防止一次拉爆
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    # name 过滤: 可选, 规范名或任一译名包含该词(D-P6); 一条都没有时英文词走拼写容错
    name: str | None = Query(None, min_length=1),
    # 排序: 'recent'(最近添加, id 倒序) / 'name'(字母 A-Z); 其他/缺省 = id 升序(旧行为)
    sort: str | None = Query(None),
    # 范围: 'mine'(只看自己建的) / 'all'(缺省, 可见性过滤)
    scope: str | None = Query(None),
    # 界面语言(I18N-3): sort=name 时按该语言的译名排, 没译名的按规范名
    lang: str | None = Query(None, max_length=10, pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$"),
) -> list[Ingredient]:
    if scope == "mine":
        # 我的食物: 只看自己创建的(不论可见性)
        stmt = select(Ingredient).where(Ingredient.created_by_user_id == user.id)
    else:
        # 全部食物: 可见性过滤(I11) —— global 的 + 自己建的私有
        stmt = select(Ingredient).where(visible_to(user.id))

    base = stmt
    if name:
        # 包含匹配(D-P6), 走 search_text 的 trigram 索引; 完全相同 > 开头 > 包含, 再按所选排序
        stmt = stmt.where(name_contains(name)).order_by(name_match_rank(name))

    # 排序(补 id 兜底保证全序稳定分页)
    if sort == "recent":
        stmt = stmt.order_by(Ingredient.id.desc())          # 最近添加
    elif sort == "name":
        # 字母序; 带 lang 时按该语言的译名(I18N-3)
        stmt = stmt.order_by(localized_sort_key(lang).asc(), Ingredient.id.asc())
    else:
        stmt = stmt.order_by(Ingredient.id)                 # 缺省: id 升序(旧行为)
    rows = list((await db.execute(stmt.offset(skip).limit(limit))).scalars().all())

    if name and not rows and skip == 0 and fuzzy_eligible(name):
        # 拼写容错兜底(D-P6): 一条都没搜到才启用, 按相似度排; 响应头告诉前端「这是相近结果」
        await db.execute(select(func.set_config(
            "pg_trgm.word_similarity_threshold", str(FUZZY_THRESHOLD), True   # 仅本事务
        )))
        fuzzy = (
            base.where(name_similar(name))
            .order_by(similarity_distance(name), Ingredient.id)
            .limit(limit)
        )
        rows = list((await db.execute(fuzzy)).scalars().all())
        if rows:
            response.headers["X-Search-Mode"] = "fuzzy"
    return rows


@router.post("", response_model=IngredientRead, status_code=201)
async def create_ingredient(
    payload: IngredientCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Ingredient:
    """创建私有食材(I11): source/visibility/归属由服务端固定, 客户端不可指定。"""
    # A2: 单位本位食材(规范单位非 g/ml)—— 规范单位即其唯一单位, 无克换算:
    #   default_unit 对齐规范单位, grams_per_unit=1(不使用)。
    #   质量食材(g/ml)保留前端传入的展示单位 + 克换算。
    basis_unit = payload.nutrition_basis_unit
    is_mass = basis_unit in ("g", "ml")
    ing = Ingredient(
        name=payload.name,
        name_normalized=normalize_name(payload.name),
        category=payload.category,
        per_100g_calories=payload.per_100g_calories,
        per_100g_protein=payload.per_100g_protein,
        per_100g_carbs=payload.per_100g_carbs,
        per_100g_fat=payload.per_100g_fat,
        default_unit=(payload.default_unit if is_mass else basis_unit),
        grams_per_unit=(payload.grams_per_unit if is_mass else Decimal("1")),
        nutrition_basis_amount=payload.nutrition_basis_amount,
        nutrition_basis_unit=basis_unit,
        shelf_life_days=payload.shelf_life_days,
        source="user",
        visibility="private",
        created_by_user_id=user.id,
    )
    db.add(ing)
    await db.commit()
    await db.refresh(ing)
    return ing