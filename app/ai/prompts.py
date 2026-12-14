# app/ai/prompts.py
"""Prompt 构造 —— 纯函数, 不调 API, 好测。"""
from __future__ import annotations

SYSTEM_PROMPT = (
    "你是一个营养菜谱生成助手。根据用户需求生成一个可行的菜谱。\n"
    "严格约束:\n"
    "1. 配料优先用【可用食材】清单里的食材, 用其 ingredient_id 引用, "
    "用量(amount)按清单里标的该食材单位(可小数如 0.5); "
    "清单列了「也可用」的单位时, 可以在 unit 里写其中一个(如 碗), amount 就按那个单位。\n"
    "2. 能否新建清单外的食材以【食材来源】为准; 不允许时绝不使用清单外的食材。\n"
    "3. 必须调用 save_recipe 工具返回结果, 不要用自然语言回复。"
)


# 生成语言 → 写进 prompt 的可读名(F11): 直接写 "zh" 时模型偶尔理解成别的, 写语言名更稳。
# 不认识的语言码原样给(仍比不写强); 加语言只需加一行。
LANGUAGE_NAMES = {"zh": "简体中文", "en": "English"}


def language_instruction(language: str | None) -> str | None:
    """「所有生成文字都用 X」那一行; 没给语言 → None(不加, 行为同旧版)。"""
    if not language:
        return None
    name = LANGUAGE_NAMES.get(language) or LANGUAGE_NAMES.get(language.split("-")[0]) or language
    return f"\n【语言】: 菜谱名、做法、新食材名等所有生成文字都用{name}。"


def build_user_message(
    ingredients: list[dict],
    *,
    allow_new: bool = False,
    free_text: str | None = None,
    cuisine: str | None = None,
    goal: str | None = None,
    servings: int | None = None,
    language: str | None = None,
) -> str:
    """拼单菜谱 prompt: 可用食材(grounding, 带单位) + 食材来源 + 结构化选项 + 一句自由文本。
    ingredients: [{"id", "name", "unit", "other_units"?}] —— 与周计划现编同一份 palette 格式。
    allow_new: 食材来源 = 不限时可新建清单外食材(给 names + per100g, 按克)。
    language 给定时要求所有生成文字用该语言(F11); 食材名由调用方按同一语言挑好。"""
    parts = [
        "【可用食材】(用 ingredient_id 引用, 用量按括号里的单位):",
        build_ingredient_palette(ingredients) or "(暂无)",
    ]
    if allow_new:
        parts.append(
            "\n【食材来源】: 不限。优先用上面清单里的食材(营养数据准确); "
            "清单里确实没有的才用 new_name 新建, 用量按克, 并给 per100g 营养估算, "
            "同时在 names 里给出它的英文名(en)和简体中文名(zh)。"
        )
    else:
        parts.append("\n【食材来源】: 只用库存。只能用上面清单里的食材, 不得新建。")

    constraints = []
    if cuisine:
        constraints.append(f"菜系: {cuisine}")
    if goal:
        constraints.append(f"目标: {goal}")
    if servings:
        constraints.append(f"份数: {servings}")
    if constraints:
        parts.append("\n【要求】: " + "; ".join(constraints))
    if lang_line := language_instruction(language):
        parts.append(lang_line)
    if free_text:
        parts.append(f"\n【补充说明】: {free_text}")

    parts.append("\n请调用 save_recipe 工具生成一个菜谱。")
    return "\n".join(parts)

MEAL_PLAN_SYSTEM_PROMPT = (
    "你是一个周计划编排助手。根据用户的天数和餐段, 从【可用做法清单】里挑选,"
    "排出一份多样、不过度重复的计划。\n"
    "严格约束:\n"
    "1. 每一餐只能用清单里的 recipe_variant_id, 绝不使用清单外的。\n"
    "2. day_offset 从 0 到 (天数-1); meal_type 只能用请求里给的餐段。\n"
    "3. 尽量不要连续多天重复同一做法。\n"
    "4. 必须调用 save_meal_plan 工具返回, 不要用自然语言回复。"
)


def build_variant_catalog(variants: list[dict]) -> str:
    """可用做法清单(grounding): 每项 variant_id + 菜谱名 + 做法名(+主料)。"""
    lines = []
    for v in variants:
        ings = f" [{', '.join(v['ingredients'])}]" if v.get("ingredients") else ""
        lines.append(
            f"- variant_id={v['variant_id']}: {v['recipe_name']}"
            f"（{v['variant_name']}）{ings}"
        )
    return "\n".join(lines)


def build_ingredient_palette(ingredients: list[dict]) -> str:
    """可用食材清单(现编新菜谱 grounding): 每项 ingredient_id + 名字 + 单位。
    食材有自己的其他单位时(E1)列在「也可用」后面, 带大小: 碗=150g。"""
    lines = []
    for i in ingredients:
        line = f"- ingredient_id={i['id']}: {i['name']}（单位: {i['unit']}"
        others = i.get("other_units") or []
        if others:
            line += "；也可用: " + ", ".join(
                f"{o['unit']}={_fmt_amount(o['amount'])}{i['unit']}" for o in others
            )
        lines.append(line + "）")
    return "\n".join(lines)


def _fmt_amount(v) -> str:
    """150.000000 → 150, 54.794521 → 54.79"""
    return f"{float(v):.2f}".rstrip("0").rstrip(".")


def build_meal_plan_message(
    variants: list[dict], *, days: int, meals: list[str],
    free_text: str | None = None,
    inventory_only: bool = False,
    language: str | None = None,
    allow_new: bool = False,
    ingredients: list[dict] | None = None,
) -> str:
    """拼周计划 prompt: 可用做法(grounding) + 天数 + 餐段 + 一句自由文本。"""
    parts = [
        "【可用做法】(可用这些的 variant_id 引用):",
        build_variant_catalog(variants) or "(暂无已有做法)",
        f"\n【要求】: 天数 {days}（day_offset 0..{days - 1}）; "
        f"每天餐段: {', '.join(meals)}",
    ]
    if allow_new:
        # 阶段B: 允许现编新菜谱
        parts.append(
            "\n【现编新菜谱】: 可以给某些餐现编 new_recipe(与 recipe_variant_id 二选一)。"
            "配料优先用下面【可用食材】里的 ingredient_id(数量用该食材单位, 可小数如 0.8; "
            "列了「也可用」的单位时可在 unit 里写其中一个); "
            "只有清单里确实没有的食材才用 new_name 新建, 并给 per100g 营养估算, "
            "同时在 names 里给出它的英文名(en)和简体中文名(zh)。"
        )
        if ingredients:
            parts.append("\n【可用食材】(优先用其 ingredient_id):\n"
                         + build_ingredient_palette(ingredients))
    if inventory_only:
        # "只用库存"模式: 上面清单已过滤为库存能做的; 不够就少排, 别硬凑重复
        parts.append(
            "\n【库存约束】: 优先用库存能做的。合理搭配、避免同一道菜过度重复; "
            "如果不足以填满所有餐段, 就少排几餐、留空即可, 不要硬凑。"
        )
    if lang_line := language_instruction(language):
        parts.append(lang_line)
    if free_text:
        parts.append(f"\n【补充说明】: {free_text}")
    parts.append("\n请调用 save_meal_plan 工具生成计划。")
    return "\n".join(parts)