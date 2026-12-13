from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.health.router import router as health_router
from app.ingredients.router import router as ingredients_router
from app.inventory.router import router as inventory_router
from app.meal_plans.router import router as meal_plans_router
from app.nutrition.router import router as nutrition_router
from app.recipes.router import router as recipes_router
from app.shopping.router import router as shopping_router
from app.users.router import router as users_router

settings = get_settings()

app = FastAPI(title="MealForge API", version="0.1.0")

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


@app.get("/")
async def root() -> dict[str, str]:
    return {"name": "MealForge API", "env": settings.app_env}