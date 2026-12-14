# app/ai/recipe_tool.py
"""save_recipe 工具 schema —— AI 必须按此结构返回菜谱(结构化输出)。

grounding 关键: 配料优先用 prompt 给的【可用食材】清单里的 ingredient_id(用量按该食材的单位);
清单外的食材只有在允许新建时(食材来源 = 不限)才能用 new_name 新建, 由服务端校验。

配料行格式与周计划现编(new_recipe)共用 INGREDIENT_LINE_SCHEMA, 落库也共用同一个函数。
"""

# 一条配料: 引用已有食材(ingredient_id + 该食材单位下的用量)
# 或 新建(new_name + names + per100g, 用量按克)
INGREDIENT_LINE_SCHEMA = {
    "type": "object",
    "properties": {
        "ingredient_id": {
            "type": "integer",
            "description": "引用可用食材清单里的 id(优先)",
        },
        "new_name": {
            "type": "string",
            "description": "清单没有才用: 新食材名(按语言)",
        },
        "names": {
            "type": "object",
            "description": (
                "仅新食材: 它在各语言里的名字(F10), "
                "en 和 zh 都给; 与 new_name 指同一种食材"
            ),
            "properties": {
                "en": {"type": "string"},
                "zh": {"type": "string"},
            },
        },
        "unit": {
            "type": "string",
            "description": (
                "可选, 仅已有食材: 清单里该食材「也可用」的单位之一(如 碗); "
                "不给 = 清单标的单位。新食材不填(按克)"
            ),
        },
        "amount": {
            "type": "number",
            "description": "用量: 已有食材按 unit(不给则按其单位); 新食材按克",
        },
        "per100g": {
            "type": "object",
            "description": "仅新食材: 每 100g 营养估算",
            "properties": {
                "calories": {"type": "number"},
                "protein": {"type": "number"},
                "carbs": {"type": "number"},
                "fat": {"type": "number"},
            },
        },
    },
    "required": ["amount"],
}

SAVE_RECIPE_TOOL = {
    "name": "save_recipe",
    "description": (
        "保存生成的菜谱。配料优先用【可用食材】清单里的 ingredient_id(用量按该食材的单位); "
        "只有用户允许新建食材时, 清单里没有的才用 new_name 新建并给 names 和 per100g。"
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "菜谱名称"},
            "description": {"type": "string", "description": "一句话简介"},
            "cuisine": {
                "type": "string",
                "description": "菜系, 如 chinese/western/japanese",
            },
            "cooking_time_minutes": {"type": "integer"},
            "difficulty": {
                "type": "string",
                "enum": ["easy", "medium", "hard"],
            },
            "servings": {"type": "integer", "minimum": 1},
            "instructions": {
                "type": "string",
                "description": "分步做法, 纯文本(可用换行分步)",
            },
            "ingredients": {
                "type": "array",
                "items": INGREDIENT_LINE_SCHEMA,
                "minItems": 1,
            },
        },
        "required": ["name", "servings", "instructions", "ingredients"],
    },
}
