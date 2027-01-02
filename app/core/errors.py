"""结构化错误码(I18N-2)。

后端不再返回写死语言的错误文案, 而是返回
    {"detail": {"code": "meal_plan.not_found",
                "message": "Meal plan 12 not found", "params": {"id": 12}}}
前端按 code 查 `errors.<code>` 翻译(参数插值), 缺翻译时退回英文 message。

- 所有错误码登记在 ERROR_CODES(唯一登记处); 未登记的码构造时直接报错。
- 契约测试(tests/test_error_codes.py)核对: 每个码在 en / zh 都有翻译、源码里写的码都已登记。
- 框架自己抛的字符串报错(没带 token 的 401、未知路由 404、方法不对的 405)由
  app/core/error_handlers.py 按状态码套上错误码(F12, I18N-4), 响应格式与 AppError 一致。
- Pydantic 校验的 422 不走这里, 保持 FastAPI 原格式(数组)。
"""

from typing import Any

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder

# code → 说明(给人看的; 翻译在前端 locale 的 errors.<code>)
ERROR_CODES: dict[str, str] = {
    # ---- 认证 ----
    "auth.invalid_token": "JWT 验签失败或已过期(WSL 时钟漂移时常见)",
    "auth.untrusted_party": "token 的 azp 不在白名单",
    "auth.not_authenticated": "没带 Authorization: Bearer 头(框架 401)",
    # ---- 框架 HTTP 错误(F12) ----
    "http.not_found": "路由不存在(框架 404)",
    "http.method_not_allowed": "该路由不支持此 HTTP 方法(框架 405)",
    "http.error": "其他框架 HTTP 错误(兜底); params: status",
    # ---- 服务端(F13) ----
    "server.internal_error": "未捕获异常(500), 堆栈只进日志; params: request_id",
    # ---- 通用校验 ----
    "validation.date_range_inverted": "结束日期早于开始日期",
    "validation.date_range_too_large": "日期范围超过上限; params: max_days",
    # ---- 食材 ----
    "ingredient.not_found": "食材不存在或不可见; params: id",
    "ingredient.unit_not_allowed": "该食材不支持此单位; params: name, name_i18n, unit, allowed",
    "ingredient.quantity_too_large": "换算后数量超过上限; params: name, name_i18n",
    "ingredient.unit_exists": "该食材已有这个单位(E1); params: name, name_i18n, unit",
    "ingredient.unit_limit": "一个食材的自定义单位数已达上限(E1); params: max",
    "ingredient.unit_not_found": "自定义单位不存在或不是自己加的(E1); params: id",
    "ingredient.unit_needs_amount": (
        "热量未知, 没法按营养反推单位大小, 请直接填换算量(E1); params: name, name_i18n"
    ),
    "ingredient.unit_nutrition_mismatch": (
        "填的营养与食材比例对不上(E1); params: name, name_i18n, amount, unit, mismatched"
    ),
    "ingredient.not_editable": "内置食材不能改营养 / 名字(I30, I34); params: name, name_i18n",
    "ingredient.nutrition_too_high": (
        "按每 100 g 算超过了可能的上限, 多半是每份克数填错(I30); params: name, name_i18n"
    ),
    # ---- 菜谱 ----
    "recipe.not_found": "菜谱不存在或不可见; params: id",
    "recipe_variant.not_found": "菜谱做法不存在或不可见; params: id",
    # ---- 库存 ----
    "inventory.item_not_found": "库存批次不存在; params: id",
    # ---- 餐计划 ----
    "meal_plan.not_found": "计划不存在; params: id",
    "meal_plan.entry_not_found": "餐次不存在; params: id",
    "meal_plan.default_undeletable": "默认计划(Quick Log)不可删除",
    "meal_plan.entry_source_required": "草稿餐次需给 recipe_variant_id 或 new_recipe",
    "meal_plan.variants_not_visible": "引用了不可见的菜谱做法; params: ids",
    # ---- 手选批次(I14) ----
    "picks.entry_completed": "餐次已完成, 不能再改批次",
    "picks.duplicate_batch": "选择里有重复批次",
    "picks.ingredient_not_in_meal": "该食材不在这顿饭的配料里",
    "picks.batch_unavailable": "批次不属于该食材或不可用; params: id",
    "picks.batch_fully_reserved": "批次已被其他餐全部预留; params: id",
    # ---- 采购 ----
    "shopping_list.not_found": "采购清单不存在; params: id",
    "shopping_item.not_found": "采购项不存在; params: id",
    "shopping_item.already_purchased": "采购项已购买",
    "shopping_item.amount_required": "入库项需填实际购买量",
    # ---- 小票(I25) ----
    "receipt.not_found": "小票不存在或不是自己的; params: id",
    "receipt.daily_limit": "24 小时内识别小票次数已达上限(429); params: max",
    "receipt.file_too_large": "小票文件太大(413); params: max_mb",
    "receipt.too_many_files": "一张小票最多传几张图(422); params: max",
    "receipt.unsupported_file": "不是 JPEG / PNG / WebP / HEIC 图片或 PDF(415)",
    "receipt.unreadable": "图片不是小票或看不清, 一行都没读出来(422)",
    # ---- 营养 ----
    "nutrition.body_metrics_incomplete": "身体数据不全, 无法计算目标; params: fields",
    "nutrition.goal_not_set": "尚未设置营养目标",
    # ---- AI ----
    "ai.unavailable": "AI 调用失败或返回无效结果(502)",
    "ai.empty_inventory": "库存为空, 无法从库存生成菜谱",
    "ai.no_recipes": "没有可用菜谱, 且不允许现编",
    "ai.no_stock_ingredients": "允许现编但库存里没有可用食材(只用库存模式)",
    "ai.draft_unknown_ingredient": "确认草稿时配料引用了不存在 / 不可见的食材; params: id",
    "ai.draft_invalid": "确认草稿时校验失败(兜底)",
}


class AppError(HTTPException):
    """带错误码的 HTTPException。

    raise AppError(404, "meal_plan.not_found", f"Meal plan {plan_id} not found", id=plan_id)

    message 写英文: 它是前端缺翻译时的兜底, 也是日志 / curl 里看到的文案。
    params 经 jsonable_encoder: FastAPI 的 HTTPException 处理器直接 json 序列化 detail,
    Decimal / date 之类不转会让错误响应本身变成 500。
    """

    def __init__(self, status_code: int, code: str, message: str, **params: Any) -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"Unregistered error code: {code!r} (add it to ERROR_CODES)")
        self.code = code
        self.params = jsonable_encoder(params)
        super().__init__(
            status_code=status_code,
            detail={"code": code, "message": message, "params": self.params},
        )

