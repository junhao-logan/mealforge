import gc
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.assistant.mcp_server import install_mcp
from app.core.config import get_settings
from app.core.error_handlers import install_error_handlers
from app.health.router import router as health_router
from app.ingredients.router import router as ingredients_router
from app.inventory.router import router as inventory_router
from app.meal_plans.router import router as meal_plans_router
from app.nutrition.router import router as nutrition_router
from app.receipts.router import router as receipts_router
from app.recipes.router import router as recipes_router
from app.shopping.router import router as shopping_router
from app.users.router import router as users_router

settings = get_settings()


def freeze_startup_heap() -> int:
    """把启动时已加载的对象移出 GC 的追踪范围(D-P7), 返回被冻结的对象数。

    启动后堆里有几十万个长期存活的对象(FastAPI 路由、Pydantic / SQLAlchemy 元数据、模块),
    Python 分代 GC 每次全量回收都要把它们全遍历一遍, 正好撞上的请求就慢几十毫秒 ——
    基准里库存预留 p50 17 ms、p95 却 75–97 ms。这些对象永远不会成为垃圾,
    gc.freeze() 让以后的回收跳过它们: p95 降到约 20 ms。先 collect 一次, 免得把启动垃圾也冻住。
    """
    gc.collect()
    gc.freeze()
    return gc.get_freeze_count()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    freeze_startup_heap()   # 所有模块和路由都已加载完, 冻结一次即可
    async with mcp_lifespan():
        yield


app = FastAPI(title="MealForge API", version="0.1.0", lifespan=lifespan)
install_error_handlers(app)   # 框架报错 / 未捕获 500 也带错误码(F12, F13); 必须在 CORS 之前

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # 前端要读的自定义响应头(跨域默认读不到): 食材搜索是否为拼写容错结果(D-P6)
    expose_headers=["X-Search-Mode"],
)

app.include_router(health_router)
app.include_router(users_router)
app.include_router(ingredients_router)
app.include_router(recipes_router)
app.include_router(nutrition_router)
app.include_router(meal_plans_router)
app.include_router(inventory_router)
app.include_router(shopping_router)
app.include_router(receipts_router)
mcp_lifespan = install_mcp(app, settings.mcp_resource_url, settings.clerk_issuer)   # D-AI13


@app.get("/")
async def root() -> dict[str, str]:
    return {"name": "MealForge API", "env": settings.app_env}