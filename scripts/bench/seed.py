# scripts/bench/seed.py
"""测速用合成数据(D-P5)。只写独立的 bench 库, 绝不碰 dev / 生产。

用法(仓库根目录):
    DATABASE_URL=postgresql+asyncpg://.../mealforge_bench uv run alembic upgrade head
    DATABASE_URL=postgresql+asyncpg://.../mealforge_bench uv run python -m scripts.bench.seed

数据(固定随机种子, 每次生成结果一样, 前后对比才公平):
- 10 万个全局食材, 中英双语名, 仿 USDA 命名(「Chicken breast, skinless, raw (Brazil)」/
  「鸡胸肉（去皮，生，巴西）」), 数量可用 --ingredients 调
- 1 个测速用户 + 50 个他的私有食材
- 200 道菜谱(各 1 个做法、6 样配料, 营养已算好)
- 4 个周计划(从 14 天前到 13 天后), 每天 3 餐, 过去的已完成
- 300 批库存、1 张进行中的采购清单(30 项)
- 2000 条库存流水(90 天内的入库 / 餐次扣减, I20 最近使用排序用)
"""
from __future__ import annotations

import argparse
import asyncio
import itertools
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.ai import models as _ai  # noqa: F401  (import 全部 model, 外键才解析得到)
from app.core.config import get_settings
from app.ingredients.models import Ingredient
from app.inventory.models import InventoryItem, InventoryTransaction
from app.meal_plans.models import MealPlan, MealPlanEntry
from app.recipes.models import Recipe, RecipeIngredient, RecipeVariant
from app.shopping.models import ShoppingList, ShoppingListItem
from app.users.models import User

BENCH_CLERK_ID = "bench_user"
SEED = 20261213

# (英文, 中文) —— 主体 × 部位/修饰 × 做法 × 产地, 组合出足够多的不重复名字
BASES = [
    ("Chicken breast", "鸡胸肉"), ("Chicken thigh", "鸡腿肉"), ("Beef", "牛肉"),
    ("Pork", "猪肉"), ("Lamb", "羊肉"), ("Salmon", "三文鱼"), ("Cod", "鳕鱼"),
    ("Shrimp", "虾"), ("Tofu", "豆腐"), ("Egg", "鸡蛋"), ("Milk", "牛奶"),
    ("Yogurt", "酸奶"), ("Cheese", "奶酪"), ("Rice", "大米"), ("Brown rice", "糙米"),
    ("Oats", "燕麦"), ("Quinoa", "藜麦"), ("Pasta", "意面"), ("Bread", "面包"),
    ("Potato", "土豆"), ("Sweet potato", "红薯"), ("Broccoli", "西兰花"),
    ("Spinach", "菠菜"), ("Carrot", "胡萝卜"), ("Tomato", "番茄"), ("Cucumber", "黄瓜"),
    ("Onion", "洋葱"), ("Garlic", "大蒜"), ("Ginger", "生姜"), ("Mushroom", "蘑菇"),
    ("Cabbage", "卷心菜"), ("Lettuce", "生菜"), ("Bell pepper", "甜椒"),
    ("Eggplant", "茄子"), ("Corn", "玉米"), ("Peas", "豌豆"), ("Lentils", "小扁豆"),
    ("Chickpeas", "鹰嘴豆"), ("Black beans", "黑豆"), ("Soybeans", "黄豆"),
    ("Apple", "苹果"), ("Banana", "香蕉"), ("Orange", "橙子"), ("Strawberry", "草莓"),
    ("Blueberry", "蓝莓"), ("Avocado", "牛油果"), ("Almonds", "杏仁"),
    ("Peanuts", "花生"), ("Walnuts", "核桃"), ("Olive oil", "橄榄油"),
]
QUALIFIERS = [
    ("whole", "整"), ("skinless", "去皮"), ("boneless", "去骨"), ("lean", "瘦"),
    ("sliced", "切片"), ("diced", "切丁"), ("ground", "绞碎"), ("shredded", "切丝"),
    ("low fat", "低脂"), ("full fat", "全脂"), ("unsalted", "无盐"), ("salted", "加盐"),
    ("organic", "有机"), ("wild", "野生"), ("farmed", "养殖"), ("fresh", "新鲜"),
    ("baby", "嫩"), ("large", "大"), ("small", "小"), ("peeled", "去壳"),
    ("seasoned", "调味"), ("plain", "原味"), ("light", "淡味"), ("extra", "特级"),
    ("premium", "精选"),
]
FORMS = [
    ("raw", "生"), ("cooked", "熟"), ("boiled", "水煮"), ("steamed", "清蒸"),
    ("grilled", "烤"), ("roasted", "烘烤"), ("fried", "油炸"), ("stir-fried", "炒"),
    ("baked", "焗"), ("braised", "红烧"), ("smoked", "烟熏"), ("dried", "干"),
    ("frozen", "冷冻"), ("canned", "罐装"), ("pickled", "腌制"), ("marinated", "腌渍"),
    ("pureed", "泥状"), ("powdered", "粉状"), ("instant", "速食"), ("prepared", "预制"),
]
ORIGINS = [
    ("USA", "美国"), ("China", "中国"), ("Japan", "日本"), ("Brazil", "巴西"),
    ("Australia", "澳洲"), ("Canada", "加拿大"), ("France", "法国"), ("Thailand", "泰国"),
]
CATEGORIES = ["protein", "dairy", "grain", "vegetable", "fruit", "nut", "oil", "other"]


def ingredient_rows(n: int, rng: random.Random) -> list[dict]:
    combos = list(itertools.product(BASES, QUALIFIERS, FORMS, ORIGINS))
    if n > len(combos):
        raise SystemExit(f"--ingredients 最多 {len(combos)}")
    rows = []
    for (b, q, f, o) in rng.sample(combos, n):
        en = f"{b[0]}, {q[0]}, {f[0]} ({o[0]})"
        zh = f"{b[1]}（{q[1]}，{f[1]}，{o[1]}）"
        rows.append({
            "name": en, "name_normalized": en.lower(), "name_i18n": {"en": en, "zh": zh},
            "category": rng.choice(CATEGORIES),
            "per_100g_calories": Decimal(rng.randint(10, 900)),
            "per_100g_protein": Decimal(rng.randint(0, 40)),
            "per_100g_carbs": Decimal(rng.randint(0, 80)),
            "per_100g_fat": Decimal(rng.randint(0, 60)),
            "source": "system", "visibility": "global",
        })
    return rows


def _guard(url: str) -> None:
    """防呆: 库名必须带 bench, 否则拒绝(脚本会清空所有表)。"""
    db = make_url(url).database or ""
    if "bench" not in db:
        raise SystemExit(f"拒绝运行: 库名 {db!r} 不含 'bench'。请把 DATABASE_URL 指向独立测速库。")


async def _bulk(session: AsyncSession, model, rows: list[dict], chunk: int = 5000) -> list[int]:
    ids: list[int] = []
    for i in range(0, len(rows), chunk):
        res = await session.execute(insert(model).returning(model.id), rows[i:i + chunk])
        ids += list(res.scalars().all())
    return ids


async def seed(n_ingredients: int) -> None:
    url = get_settings().database_url
    _guard(url)
    rng = random.Random(SEED)
    today = datetime.now(UTC).date()
    engine = create_async_engine(url)

    async with engine.begin() as conn:   # 清空(保留 alembic_version)
        tables = (await conn.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' "
            "AND tablename <> 'alembic_version'"
        ))).scalars().all()
        await conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))

    async with AsyncSession(engine, expire_on_commit=False) as s:
        user = User(clerk_user_id=BENCH_CLERK_ID)
        s.add(user)
        await s.flush()

        ing_ids = await _bulk(s, Ingredient, ingredient_rows(n_ingredients, rng))
        private = [{
            "name": f"My homemade sauce {i}", "name_normalized": f"my homemade sauce {i}",
            "name_i18n": {"zh": f"自制酱料 {i}"}, "visibility": "private",
            "created_by_user_id": user.id, "source": "user",
        } for i in range(50)]
        await _bulk(s, Ingredient, private)

        # 菜谱 / 库存都从同一个 300 种的「常用池」取, 保证推荐、预留、缺口有交集可算
        pool = rng.sample(ing_ids, 300)
        recipe_ids = await _bulk(s, Recipe, [{
            "name": f"Bench recipe {i}", "source": "user", "visibility": "private",
            "created_by_user_id": user.id,
        } for i in range(200)])
        now = datetime.now(UTC)
        variant_ids = await _bulk(s, RecipeVariant, [{
            "recipe_id": rid, "name": "Standard", "instructions": "Cook it.", "servings": 2,
            "total_calories": Decimal(rng.randint(300, 900)),
            "total_protein_g": Decimal(rng.randint(10, 60)),
            "total_carbs_g": Decimal(rng.randint(20, 120)),
            "total_fat_g": Decimal(rng.randint(5, 50)),
            "total_grams": Decimal(600), "nutrition_computed_at": now,
        } for rid in recipe_ids])
        await _bulk(s, RecipeIngredient, [{
            "recipe_variant_id": vid, "ingredient_id": iid,
            "quantity_grams": Decimal(100), "input_amount": Decimal(100), "input_unit": "g",
        } for vid in variant_ids for iid in rng.sample(pool, 6)])

        start = today - timedelta(days=14)
        plan_ids = await _bulk(s, MealPlan, [{
            "user_id": user.id, "name": f"Week {w + 1}",
            "start_date": start + timedelta(days=7 * w),
            "end_date": start + timedelta(days=7 * w + 6),
        } for w in range(4)])
        entries = []
        for w, pid in enumerate(plan_ids):
            for d in range(7):
                day = start + timedelta(days=7 * w + d)
                for meal in ("breakfast", "lunch", "dinner"):
                    entries.append({
                        "meal_plan_id": pid, "scheduled_date": day, "meal_type": meal,
                        "recipe_variant_id": rng.choice(variant_ids),
                        "servings": Decimal(1), "is_completed": day < today,
                    })
        await _bulk(s, MealPlanEntry, entries)

        await _bulk(s, InventoryItem, [{
            "user_id": user.id, "ingredient_id": rng.choice(pool),
            "quantity_grams": Decimal(rng.randint(50, 1000)),
            "input_amount": Decimal(100), "input_unit": "g",
            "purchased_at": today - timedelta(days=rng.randint(0, 20)),
            "expires_at": today + timedelta(days=rng.randint(-3, 30)),
            "location": rng.choice(["fridge", "freezer", "pantry"]),
        } for _ in range(300)])

        sl = ShoppingList(user_id=user.id, forecast_start=today,
                          forecast_end=today + timedelta(days=6), status="active")
        s.add(sl)
        await s.flush()
        await _bulk(s, ShoppingListItem, [{
            "shopping_list_id": sl.id, "ingredient_id": iid, "source": "auto",
            "needed_grams": Decimal(rng.randint(50, 500)),
        } for iid in rng.sample(pool, 30)])

        # 库存流水(I20「最近使用」排序原来读它, I23 起读下面回填的汇总表)
        # 量按 90 天保留期内一个重度用户估,
        # 2000 条入库 / 餐次扣减。放在最后生成, 前面数据的随机序列与旧基线一致
        await _bulk(s, InventoryTransaction, [{
            "user_id": user.id, "ingredient_id": rng.choice(pool),
            "delta_grams": Decimal(100),
            "reason": rng.choice(["purchase", "meal_consumption"]),
            "occurred_at": now - timedelta(minutes=rng.randint(0, 90 * 24 * 60)),
        } for _ in range(2000)])
        # I23 起「最近使用」读 ingredient_last_used; 与迁移回填同一条 SQL
        await s.execute(text(
            "INSERT INTO ingredient_last_used (user_id, ingredient_id, last_used_at) "
            "SELECT user_id, ingredient_id, MAX(occurred_at) FROM inventory_transactions "
            "WHERE reason IN ('purchase', 'meal_consumption') GROUP BY user_id, ingredient_id"
        ))
        await s.commit()

    async with engine.connect() as conn:   # 更新统计信息, 让执行计划贴近长期运行的库
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.execute(text("VACUUM ANALYZE"))
        n = (await conn.execute(select(Ingredient.id).order_by(Ingredient.id.desc()).limit(1)))
        print(f"done: ingredients={n.scalar()} recipes=200 entries={len(entries)} "
              f"inventory=300 shopping_items=30 transactions=2000 (today={today.isoformat()})")
    await engine.dispose()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--ingredients", type=int, default=100_000)
    asyncio.run(seed(p.parse_args().ingredients))


if __name__ == "__main__":
    main()

