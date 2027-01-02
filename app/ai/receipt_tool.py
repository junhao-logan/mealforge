# app/ai/receipt_tool.py
"""save_receipt 工具 schema + 小票识别的 prompt(I25)。

模型看一张小票(照片 / 截图 / PDF), 按这个结构返回: 店名、日期、金额, 和逐行商品。
每行除了小票上的原文和价格, 还要:
  · 判断是食物 / 非食物 / 折扣 / 费用(只有食物行会进库存, 其余只记账)
  · 给出通用食材名(en + zh), 能对上【可用食材】清单的就给 ingredient_id
  · 估算实际买了多少(数量 + 单位): 「EGGS 18CT」x2 = 36 个, 称重商品 = 1.37 lb
  · 建议存放位置 + 大概能放几天(前端预填过期日, 标「估算」)
  · 对不上清单的食物行, 顺手估每 100 g 营养(确认时走 AI 新食材那条路建, D-AI6 / D-AI11)
服务端只把这些当建议: 清单外的 id、食材不支持的单位都会被纠正或清空, 由用户在确认页改。
"""
from __future__ import annotations

from datetime import date

# 美国超市小票的常见缩写(冷启动用, 见 DECISIONS I25): 第一次扫小票时没有任何个人记忆,
# 靠这份词典 + 模型常识把「KS ORG EGG 24CT」读成「有机鸡蛋 24 个」。零成本, 随时可加。
RECEIPT_ABBREVIATIONS: dict[str, str] = {
    "GV": "Great Value (Walmart store brand)",
    "KS": "Kirkland Signature (Costco store brand)",
    "TJ": "Trader Joe's store brand",
    "365": "365 by Whole Foods Market store brand",
    "ORG / ORGNC": "organic",
    "CT": "count (number of pieces in the pack)",
    "DZ": "dozen (12)",
    "EA": "each",
    "LB / #": "pound (weight)",
    "OZ": "ounce (weight; FL OZ = fluid ounce, volume)",
    "GAL / HG": "gallon / half gallon",
    "QT / PT": "quart / pint",
    "BNLS / BNLESS": "boneless",
    "SKLS": "skinless",
    "BRST": "breast",
    "THGH": "thigh",
    "GRD / GRND": "ground (minced)",
    "CHKN / CKN": "chicken",
    "BF": "beef",
    "PRK": "pork",
    "VEG / VEGG": "vegetable",
    "BNNA / BAN": "banana",
    "TOM": "tomato",
    "POT": "potato",
    "ONI / ONIN": "onion",
    "MLK": "milk",
    "WHL": "whole",
    "2% / 1%": "reduced-fat / low-fat (milk)",
    "YGRT / YOG": "yogurt",
    "CHS": "cheese",
    "BRD": "bread",
    "FRZ / FZN": "frozen",
    "CRV / DEP / BTL DEP": "bottle deposit (fee, not food)",
    "BAG FEE / BAG": "bag fee (fee, not food)",
    "TPD / INST SV / SAVINGS / CPN": "discount or coupon (negative amount)",
    "Regular Price $x": "original-price note for the item above, NOT a line and NOT a discount",
    "Basket Verify": "store control line, usually $0.00 (non_food, still list it)",
}

# 店牌缩写只在自己店里有意义(I32): Target 小票上的 GG = Good & Gather。
# 模型读完后由代码按店名套用, 不靠模型记。键 = 店名里的词(只留字母数字小写)
STORE_BRANDS: dict[str, dict[str, str]] = {
    "target": {"GG": "Good & Gather", "G&G": "Good & Gather", "MP": "Market Pantry"},
    "walmart": {"GV": "Great Value"},
    "costco": {"KS": "Kirkland Signature"},
    "traderjoe": {"TJ": "Trader Joe's"},
    "wholefoods": {"365": "365"},
}

RECEIPT_SYSTEM_PROMPT = (
    "你是一个购物小票识别助手。用户会给你一张超市 / 杂货店小票的照片、截图或 PDF。\n"
    "严格约束:\n"
    "1. 逐行列出小票上的商品, 不要合并或省略, 金额是 0.00 的行也要列; "
    "raw_text 照抄商品名那一行的原文。"
    "印了「数量: 2」「Qty 2」「2 @ 3.46」的, quantity 和 unit_price 照抄。"
    "部门 / 分类标题(如 GROCERY、Produce/Bulk/Floral、PATIO & OUTDOOR DECOR、Dairy/Deli/Cheese)"
    "不是商品, 不要列成行; 有的小票把价格印在商品名的上一行或同一行右侧, 按商品对齐价格。\n"
    "「Regular Price $x」「原价」这类是对上一个商品原价的说明, 不是单独的行, 也不是折扣"
    "(商品行上的价格已经是实付价); "
    "只有明确写着折扣 / 优惠券 / savings 且金额为负的才是 discount。\n"
    "2. kind: 能吃能喝的 = food; 日用品等 = non_food; 折扣 / 优惠券 / 会员价 = discount"
    "(total_price 写负数); 押金、袋子费等 = fee。税、小计、合计、找零、支付方式不算行, "
    "写进顶层的 tax / subtotal / total。\n"
    "3. 食物行: names 给食材名(en 和 zh 都给, 不带牌子和规格, 如 KS ORG EGG 24CT → "
    "eggs / 鸡蛋); 与【可用食材】清单里是同一种食物时给它的 ingredient_id。"
    "每个食物行都要填 brand: 小票上印了牌子就写牌子的正式写法(DORITOS → Doritos, "
    "ALEXIA → Alexia, TASTEE CHOICE → Tastee Choice, FIRST STREET → First Street, "
    "KS → Kirkland Signature); 散装蔬果肉类、看不出牌子的写空字符串 \"\"。"
    "有牌子时 names.en 写具体商品(如 sweet potato waffle fries、breaded shrimp、"
    "shin ramyun toomba), 印了产品名就写全, 不要写成 ramen 这种统称。"
    "是什么食物要结合所在的部门标题和价格判断, 不要逐字翻译: 蔬果区(Produce)$1-2 的 "
    "Mung Bean Package 是鲜豆芽(mung bean sprouts / 豆芽), 不是干绿豆; 鲜货放冰箱, 保质期按鲜货估。"
    "zh 用中文超市里的常用叫法: heavy whipping cream → 淡奶油, tofu medium firm → 中硬豆腐, "
    "breaded shrimp → 裹粉虾, Budweiser Cans → beer / 啤酒(cans 是容器, 不进名字)。"
    "中文小票 / 订单也一样, 名字里不带牌子、规格、冷冻这类字: 海天 金标生抽 500 毫升 → "
    "brand 海天, en light soy sauce, zh 生抽; brand 照抄原文里的牌子, 不要换成别的牌子。"
    "zh 和 en 要说同一种东西: 罐头写 canned tomatoes / 西红柿罐头。"
    "小票只写了大类、看不出是哪一种的(GG SPICE), en 就写 spice, 不要猜具体品种。"
    "口味名没有通用中文就保留英文, 不要编(Shin Toomba → 辛拉面 Toomba味)。"
    "每个食物行都要填 package_size: 包装商品一包 / 一盒 / 一瓶的净重或容量, 小票上印了就照抄, "
    "没印就按这个商品最常见的规格估(如 Fairlife 2% Milk → \"52 fl oz\", "
    "heavy whipping cream → \"16 fl oz\", 一盒豆腐 → \"14 oz\"), "
    "里面有多个独立小包 / 小瓶的(泡面连包、多瓶饮料、连杯酸奶)写「个数 x 每个的规格」, "
    "小票没印个数就按这个价格最常见的连包估(如一袋 Shin Ramyun Toomba → \"4 x 4.83 oz\", "
    "$9 左右的 Budweiser Cans → \"3 x 25 fl oz\"), 不要只写一小包的重量; "
    "其他的格式「数字 单位」, 单位用 g / kg / oz / lb / ml / l / fl oz / pt / qt / gal; "
    "散装称重的蔬果肉类、非食物写空字符串 \"\"。\n"
    "4. amount + unit = 这一行实际买到的食物总量: 「EGGS 18CT」买了 2 件 → 36 个; "
    "称重商品(1.37 lb @ 2.99/lb)→ 1.37 lb; 「MILK 1 GAL」→ 1 gal。"
    "包装商品小票上没写规格时, 如果是常见包装(如 Doritos Party Size ≈ 15.5 oz、"
    "一盒豆腐 ≈ 14 oz), 估一个净重 / 容量并把 amount_is_estimate 写 true; 完全猜不到就不填。"
    "给了 ingredient_id 时 unit 必须是清单里该食材的单位之一; 否则用 g / kg / lb / oz / "
    "ml / l / gal / qt / fl oz / 个 之一。看不出量就不填 amount。\n"
    "5. per100g: 清单里没有的食物行都要估每 100 g 的营养(按这个具体商品估, 如泡面按干面饼 + "
    "调料包); 给了 ingredient_id 的和非食物, 四项都写 0。\n"
    "6. location: 买回来通常放哪(fridge / freezer / pantry); shelf_life_days: 按这个位置"
    "大概能放几天(整数, 每个食物行都估一个; 非食物写 0)。\n"
    "7. purchased_at: 两位数年份(12/24/26)按【今天】所在的年代理解(= 2026), "
    "购买日期不会晚于今天; 小票上没印日期就不填, 不要用今天代替; "
    "截图最上面状态栏(时间、电量那一行)的日期不是购买日期。"
    "小票上印了商品件数(如 Total # Items Sold 7)时写进 items_sold。\n"
    "store_name: 抬头的店名; 没有印字、只有标志时按标志认(红色靶心 = Target, "
    "黄色火花 = Walmart), 图上看不到店名或标志(如只截了订单的商品部分)就写空字符串 \"\", "
    "不要按商品或页面样式猜。\n"
    "8. 图片不是购物小票、或者完全看不清时, is_receipt 写 false, lines 给空数组。\n"
    "9. 必须调用 save_receipt 工具返回结果, 不要用自然语言回复。"
)

_NUM = {"type": "number"}

RECEIPT_LINE_SCHEMA = {
    "type": "object",
    "properties": {
        "raw_text": {"type": "string", "description": "小票上这一行的原文(照抄)"},
        "kind": {"type": "string", "enum": ["food", "non_food", "discount", "fee"]},
        "quantity": {
            "type": "number",
            "description": "小票上的件数(称重商品写重量数值); 看不出写 1",
        },
        "unit_price": {"type": "number", "description": "印出来的单价; 没印写 0"},
        "total_price": {"type": "number", "description": "这一行的金额(折扣为负)"},
        "names": {
            "type": "object",
            "description": "食物行的食材名, en 和 zh 都给; 非食物两个都写空字符串",
            "properties": {"en": {"type": "string"}, "zh": {"type": "string"}},
            "required": ["en", "zh"],
        },
        "brand": {
            "type": "string",
            "description": (
                "商品牌子的正式写法(如 Alexia、Tastee Choice); 没有牌子或不是食物写空字符串"
            ),
        },
        "package_size": {
            "type": "string",
            "description": (
                "包装商品一包的净重 / 容量(如 \"52 fl oz\"、\"14 oz\"), 没印就按常见规格估; "
                "连包 / 多瓶装写"
                "「个数 x 每个的规格」(如 \"4 x 4.83 oz\"); "
                "散装称重的、非食物写空字符串"
            ),
        },
        "ingredient_id": {
            "type": "integer",
            "description": "仅食物行: 与【可用食材】清单里同一种食物时给它的 id",
        },
        "amount": {"type": "number", "description": "仅食物行: 实际买到的食物总量"},
        "amount_is_estimate": {
            "type": "boolean", "description": "amount 是按常见包装规格估的(小票上没写)",
        },
        "unit": {"type": "string", "description": "amount 的单位(见规则 4)"},
        "per100g": {
            "type": "object",
            "description": "清单外的食物: 估算每 100 g 营养; 其他行四项写 0",
            "properties": {
                "calories": _NUM, "protein": _NUM, "carbs": _NUM, "fat": _NUM,
            },
            "required": ["calories", "protein", "carbs", "fat"],
        },
        "location": {"type": "string", "enum": ["fridge", "freezer", "pantry"]},
        "shelf_life_days": {
            "type": "integer",
            "description": "按 location 大概能放几天; 非食物写 0",
        },
    },
    "required": [
        "raw_text", "kind", "quantity", "unit_price", "total_price", "names", "brand",
        "package_size", "location", "shelf_life_days",
        "per100g",
    ],
}

SAVE_RECEIPT_TOOL = {
    "name": "save_receipt",
    "description": "保存识别出的购物小票: 店名、日期、金额和逐行商品",
    "input_schema": {
        "type": "object",
        "properties": {
            "is_receipt": {"type": "boolean", "description": "是不是一张能看清的购物小票"},
            "store_name": {
                "type": "string", "description": "店名(印的字或标志); 认不出写空字符串",
            },
            "purchased_at": {"type": "string", "description": "购买日期 YYYY-MM-DD; 看不出就不填"},
            "currency": {"type": "string", "description": "ISO 4217 货币代码, 如 USD / CNY"},
            "subtotal": _NUM,
            "tax": _NUM,
            "total": _NUM,
            "items_sold": {
                "type": "integer", "description": "小票上印的商品件数(如 Items Sold 7); 没印就不填",
            },
            "lines": {"type": "array", "items": RECEIPT_LINE_SCHEMA},
        },
        "required": ["is_receipt", "store_name", "lines"],
    },
}


def build_receipt_message(
    palette_text: str, language: str | None = None, *, today: date | None = None,
    images: int = 1,
) -> str:
    """小票识别的文字部分(图片另外附上)。palette_text = build_ingredient_palette 的输出。
    today: 用户的「今天」—— 两位数年份(12/24/26)靠它判断年代(I26: 实测曾读成 2024 / 2020)。"""
    abbreviations = "\n".join(f"- {k}: {v}" for k, v in RECEIPT_ABBREVIATIONS.items())
    parts = ["请识别附上的购物小票。"]
    if images > 1:
        # 长订单截屏时相邻两张会有重叠(I35)
        parts.append(
            f"一共 {images} 张图, 是同一张小票 / 订单的不同部分, 顺序可能是乱的。"
            "相邻的图会重叠: 同一个商品在一张图的底部和另一张图的顶部都出现, 是买了一次, 只列一次; "
            "在边缘被截断的商品, 按另一张图里完整的那个读。"
        )
    if today is not None:
        parts.append(f"【今天】: {today.isoformat()}")
    parts += [
        "【可用食材】(用户自己的和内置的食材, 同一种食物请用这里的 ingredient_id):\n"
        + (palette_text or "(暂无)"),
        "【常见小票缩写】:\n" + abbreviations,
    ]
    if language:
        parts.append(f"【界面语言】: {language}(names 仍然 en 和 zh 都给)")
    return "\n\n".join(parts)


# ── 没印规格的商品: 按价格反推(I29 修订 2) ──
# 识别时一次问完, 小模型不看价格(实测: 提示词写了 $9 的啤酒是 3 大罐, 仍答 12 罐)。
# 所以单独问一次「有哪几种包装、各卖多少钱」(只发文字), 由代码挑价格最接近的。
PACKAGE_OPTIONS_PROMPT = (
    "You know US supermarket packaging and shelf prices. For each packaged grocery item, list "
    "every package size that exact product is commonly sold in at US supermarkets (2-5 options, "
    "including multi-packs and packs of large cans), each with its typical current shelf price "
    "in USD. Give the real price of each size; do not adjust prices to match the paid price.\n"
    "size format: \"14 oz\" for a single package, or \"N x size\" for packs of individually "
    "wrapped pieces, cans or bottles, e.g. \"4 x 4.83 oz\", \"12 x 12 fl oz\". "
    "Units: g, kg, oz, lb, ml, l, fl oz, pt, qt, gal.\n"
    "Facts: domestic lager sold as \"Cans\" (Budweiser, Bud Light, Coors) comes in "
    "3 x 25 fl oz at about $9; a 12-pack of 12 fl oz cans is about $15. "
    "Shin Ramyun Toomba comes in 4 x 4.83 oz at about $6.50.\n"
    "Always answer by calling save_package_options."
)

PACKAGE_OPTIONS_TOOL = {
    "name": "save_package_options",
    "description": "Save the package sizes and typical prices of each item",
    "input_schema": {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "index": {"type": "integer", "description": "the item number in the list"},
                "options": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"size": {"type": "string"}, "price": _NUM},
                    "required": ["size", "price"],
                }},
            },
            "required": ["index", "options"],
        }}},
        "required": ["items"],
    },
}


# ── 中文搜商品(I32): USDA 只有英文 ──
FOOD_ENGLISH_PROMPT = (
    "Translate a grocery search query into the plain English product name printed on US packages, "
    "e.g. 大蒜粉 → garlic powder, 孜然粉 → ground cumin, 老干妈 → lao gan ma chili crisp. "
    "Keep brand names. No extra words. Answer by calling save_english."
)
FOOD_ENGLISH_TOOL = {
    "name": "save_english",
    "description": "Save the English search words",
    "input_schema": {
        "type": "object", "properties": {"english": {"type": "string"}}, "required": ["english"],
    },
}
