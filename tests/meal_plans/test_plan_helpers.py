# tests/meal_plans/test_plan_helpers.py
"""meal_plans/services.py 辅助函数: 餐次排序 / 默认计划 / 动态撑大范围。

注意: 本文件混了同步纯函数测试和异步 DB 测试。
- 同步测试(纯函数): 不加 asyncio 标记
- 异步测试(需 db): 单独加 @pytest.mark.asyncio(loop_scope="session"),
  必须与 db fixture 同一事件循环, 否则 asyncpg 报 "attached to a different loop"
"""
import asyncio
from datetime import date

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.meal_plans.models import MealPlan
from app.meal_plans.services import (
    expand_plan_range,
    get_or_create_default_plan,
    meal_type_sort_key,
)
from app.users.models import User
from tests.factories import make_plan, make_user

# 只给异步 DB 测试用的标记(同步纯函数测试不加)
_db_test = pytest.mark.asyncio(loop_scope="session")


# ---- meal_type_sort_key(纯函数, 同步) ----

def test_meal_type_order_is_chronological():
    """早<午<晚<加餐(字母序会让 dinner<lunch, 故需自定义)。"""
    order = ["breakfast", "lunch", "dinner", "snack"]
    keys = [meal_type_sort_key(m) for m in order]
    assert keys == sorted(keys)                 # 顺序单调递增
    assert meal_type_sort_key("dinner") > meal_type_sort_key("lunch")


def test_unknown_meal_type_sorts_last():
    """未知餐段排最后(99)。"""
    assert meal_type_sort_key("brunch") == 99


# ---- get_or_create_default_plan(async, 需 DB) ----

@_db_test
async def test_creates_default_plan_when_none(db):
    """用户无 default plan → 建一个(plan_type=default)。"""
    u = await make_user(db)
    plan = await get_or_create_default_plan(db, u.id)

    assert plan.plan_type == "default"
    assert plan.user_id == u.id
    n = (await db.execute(
        select(func.count()).select_from(MealPlan).where(
            MealPlan.user_id == u.id, MealPlan.plan_type == "default")
    )).scalar()
    assert n == 1


@_db_test
async def test_returns_existing_default_plan(db):
    """已有 default plan → 返回同一个, 不重复建。"""
    u = await make_user(db)
    first = await get_or_create_default_plan(db, u.id)
    second = await get_or_create_default_plan(db, u.id)

    assert first.id == second.id
    n = (await db.execute(
        select(func.count()).select_from(MealPlan).where(
            MealPlan.user_id == u.id, MealPlan.plan_type == "default")
    )).scalar()
    assert n == 1


@_db_test
async def test_db_rejects_second_default_plan(db):
    """部分唯一索引兜底: 同一用户第二条 default plan 直接被 DB 拒绝(技术债 #19)。"""
    u = await make_user(db)
    await get_or_create_default_plan(db, u.id)
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            db.add(MealPlan(
                user_id=u.id, name="dup", plan_type="default",
                start_date=date(2026, 1, 1), end_date=date(2026, 1, 1),
            ))
            await db.flush()


@_db_test
async def test_regular_plans_not_limited_by_default_index(db):
    """索引只管 plan_type='default': 普通计划可以有很多条。"""
    u = await make_user(db)
    await get_or_create_default_plan(db, u.id)
    await make_plan(db, u)
    await make_plan(db, u)
    n = (await db.execute(
        select(func.count()).select_from(MealPlan).where(MealPlan.user_id == u.id)
    )).scalar()
    assert n == 3


@_db_test
async def test_concurrent_first_requests_create_one_default_plan(_engine):
    """真并发: 两个事务同时「先查后建」→ 只有一条, 后到的拿到先到那条, 不报错。

    用两条真实连接(不走回滚 fixture), 让 A 插入未提交时 B 也插入:
    B 撞唯一索引会等 A 提交, 然后 DO NOTHING 再查到 A 的那条。测试结束删掉数据。
    """
    async with AsyncSession(_engine, expire_on_commit=False) as setup:
        user = User(clerk_user_id="race_default_plan")
        setup.add(user)
        await setup.commit()
    try:
        async with (
            AsyncSession(_engine, expire_on_commit=False) as a,
            AsyncSession(_engine, expire_on_commit=False) as b,
        ):
            plan_a = await get_or_create_default_plan(a, user.id)   # A 插入, 未提交

            async def run_b():
                plan = await get_or_create_default_plan(b, user.id)
                await b.commit()
                return plan

            task_b = asyncio.create_task(run_b())
            await asyncio.sleep(0.3)
            assert not task_b.done()        # B 被 A 未提交的同键行挡住
            await a.commit()
            plan_b = await asyncio.wait_for(task_b, timeout=5)

        assert plan_a.id == plan_b.id
        async with AsyncSession(_engine) as check:
            n = (await check.execute(
                select(func.count()).select_from(MealPlan).where(
                    MealPlan.user_id == user.id, MealPlan.plan_type == "default")
            )).scalar()
        assert n == 1
    finally:
        async with AsyncSession(_engine) as cleanup:
            await cleanup.execute(delete(MealPlan).where(MealPlan.user_id == user.id))
            await cleanup.execute(delete(User).where(User.id == user.id))
            await cleanup.commit()


# ---- expand_plan_range(改对象; 因需 make_plan 落库故走 db) ----

@_db_test
async def test_expand_grows_end_for_future_date(db):
    """日期晚于 end → 撑大 end。"""
    u = await make_user(db)
    plan = await make_plan(db, u, start=date(2026, 1, 10), end=date(2026, 1, 15))
    expand_plan_range(plan, date(2026, 1, 20))
    assert plan.end_date == date(2026, 1, 20)
    assert plan.start_date == date(2026, 1, 10)


@_db_test
async def test_expand_grows_start_for_past_date(db):
    """日期早于 start → 撑大 start。"""
    u = await make_user(db)
    plan = await make_plan(db, u, start=date(2026, 1, 10), end=date(2026, 1, 15))
    expand_plan_range(plan, date(2026, 1, 5))
    assert plan.start_date == date(2026, 1, 5)
    assert plan.end_date == date(2026, 1, 15)


@_db_test
async def test_expand_noop_when_inside_range(db):
    """日期在范围内 → 不变。"""
    u = await make_user(db)
    plan = await make_plan(db, u, start=date(2026, 1, 10), end=date(2026, 1, 15))
    expand_plan_range(plan, date(2026, 1, 12))
    assert plan.start_date == date(2026, 1, 10)
    assert plan.end_date == date(2026, 1, 15)