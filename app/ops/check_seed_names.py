"""只读诊断: 生产库的迁移版本 + 内置(USDA)食材的 name_i18n 回填情况。

背景: I18N-3 迁移 c2d8f4a61b93 按 usda_fdc_id 回填中英名, 上线后界面仍显示英文 → 查线上数据。
由 .github/workflows/prod-readonly-check.yml 手动触发, 在 Fly 机器内运行(用机器自己的 DATABASE_URL,
不经过 GitHub、不打印连接串)。事务设为 READ ONLY, 结束回滚, 不写任何数据。

运行: python -m app.ops.check_seed_names
"""
import asyncio
import json

from sqlalchemy import text

from app.core.database import engine
from app.ingredients.access import normalize_name
from app.ingredients.seed_ingredients import load_manifest


async def main() -> None:
    manifest = load_manifest()
    manifest_names = sorted({normalize_name(m["name"]) for m in manifest.values()})

    async with engine.connect() as conn:
        await conn.execute(text("SET TRANSACTION READ ONLY"))

        versions = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalars()
        print("alembic_version:", list(versions))

        has_col = (await conn.execute(text(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'ingredients' AND column_name = 'name_i18n'"
        ))).scalar_one()
        print("name_i18n column exists:", bool(has_col))

        total = (await conn.execute(text("SELECT count(*) FROM ingredients"))).scalar_one()
        print("ingredients total:", total)

        i18n_col = "name_i18n" if has_col else "NULL AS name_i18n"
        rows = (await conn.execute(
            text(
                f"SELECT id, name, name_normalized, usda_fdc_id, source, visibility, {i18n_col} "
                "FROM ingredients "
                "WHERE source = 'usda' OR usda_fdc_id IS NOT NULL "
                "   OR name_normalized = ANY(:names) "
                "ORDER BY id"
            ),
            {"names": manifest_names},
        )).mappings().all()
        print(f"seed-like rows (source=usda / has fdc_id / name matches manifest): {len(rows)}")
        for r in rows:
            row = dict(r)
            row["in_manifest_by_fdc_id"] = row["usda_fdc_id"] in manifest
            print(json.dumps(row, ensure_ascii=False, default=str))

        await conn.rollback()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
