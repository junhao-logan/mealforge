# tests/test_gc_freeze.py
"""D-P7: 应用启动(lifespan)后冻结启动时的堆, GC 全量回收不再遍历它们。"""
import gc

import pytest

from app.main import app, freeze_startup_heap


def test_freeze_startup_heap_freezes_objects():
    try:
        assert freeze_startup_heap() > 0
        assert gc.get_freeze_count() > 0
    finally:
        gc.unfreeze()   # 不影响其他测试


@pytest.mark.asyncio(loop_scope="session")
async def test_lifespan_runs_freeze():
    try:
        gc.unfreeze()
        async with app.router.lifespan_context(app):
            assert gc.get_freeze_count() > 0
    finally:
        gc.unfreeze()
