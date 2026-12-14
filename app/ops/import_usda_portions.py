"""把 USDA 份量导成内置单位(BACKLOG E6, 修订 10)。默认 dry-run: 只打印会导入什么, 不写库。

范围: 规范单位是 g、并且带 USDA 编号的食材 —— 内置种子(usda_fdc_id)和 AI 新建时用了 USDA 营养的
(nutrition_ref_fdc_id, E2)。新建的 AI 食材以后会在建好时自动导入(ai/services.py), 这个脚本补已有的。
可以重复跑: 已有同名单位的跳过。

由 .github/workflows/prod-usda-portions.yml 手动触发, 在 Fly 机器内运行(用机器自己的 DATABASE_URL 和
USDA_API_KEY, 都不经过 GitHub)。

运行: python -m app.ops.import_usda_portions          # dry-run
      python -m app.ops.import_usda_portions --apply  # 真写
"""
import argparse
import asyncio
import sys
from collections import defaultdict

from sqlalchemy import or_, select

from app.ai import usda
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.ingredients.models import Ingredient
from app.ingredients.usda_portions import import_builtin_units, parse_portions

# 单独跑脚本时没有 app.main 帮忙把所有模型注册进 metadata: ingredient_units 外键指向 users,
# 不注册 users 表, 写入时 SQLAlchemy 排不出表的先后顺序
# (线上第二次 dry-run 报 NoReferencedTableError)
from app.users import models as _users_models  # noqa: F401, E402

# 运维命令不在请求路径上, 不必守 AI 路径的 3 秒超时(第一次线上 dry-run 15 条一批读超时)
OPS_TIMEOUT_SECONDS = 60.0


def fdc_of(ing: Ingredient) -> str:
    return ing.usda_fdc_id or ing.nutrition_ref_fdc_id


async def run(apply: bool) -> int:
    if not get_settings().usda_api_key:
        print("USDA_API_KEY 没配, 退出")
        return 1
    async with SessionLocal() as db:
        ingredients = (await db.execute(
            select(Ingredient).where(
                or_(
                    Ingredient.usda_fdc_id.isnot(None),
                    Ingredient.nutrition_ref_fdc_id.isnot(None),
                ),
                Ingredient.nutrition_basis_unit == "g",
            ).order_by(Ingredient.usda_fdc_id.is_(None), Ingredient.id)
        )).scalars().all()
        by_fdc: dict[str, list[Ingredient]] = defaultdict(list)
        for ing in ingredients:
            by_fdc[fdc_of(ing)].append(ing)
        mode = "APPLY" if apply else "DRY-RUN"
        print(f"mode: {mode} · 食材 {len(ingredients)} 个 · USDA 记录 {len(by_fdc)} 条")
        if not ingredients:
            return 0

        foods = await usda.fetch_foods(sorted(by_fdc), timeout=OPS_TIMEOUT_SECONDS)
        parsed = {str(f.get("fdcId")): parse_portions(f) for f in foods}
        # 写入放在 savepoint 里: dry-run 只撤销这一段
        savepoint = await db.begin_nested()
        results = await import_builtin_units(
            db, ingredients, {fdc: p.units for fdc, p in parsed.items()},
        )

        total = 0
        for ing, res in zip(ingredients, results, strict=True):
            p = parsed.get(fdc_of(ing))
            kind = "seed" if ing.usda_fdc_id else "ai"
            print(f"\n[{kind}] #{ing.id} {ing.name} (fdc {fdc_of(ing)})")
            if p is None:
                print("  USDA 没返回这条记录")
                continue
            for unit, grams in res.added.items():
                print(f"  + {unit} = {grams.normalize():f} g")
            if res.existing:
                print(f"  = 已有同名, 跳过: {', '.join(res.existing)}")
            if p.skipped:
                print(f"  · 不在白名单: {' | '.join(p.skipped)}")
            total += len(res.added)

        print(f"\n共 {total} 个新单位")
        if apply:
            await savepoint.commit()
            await db.commit()
            print("已写入")
        else:
            await savepoint.rollback()
            print("dry-run: 没有写入。确认后加 --apply 再跑一次")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="真写入(默认 dry-run)")
    sys.exit(asyncio.run(run(parser.parse_args().apply)))


if __name__ == "__main__":
    main()
