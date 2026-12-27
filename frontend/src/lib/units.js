// src/lib/units.js
// 食物单位清单(A2 单位本位)。value = 存进后端 nutrition_basis_unit 的值; label = 显示。
import i18n from '@/i18n'

// 质量/容量: 克/毫升 用英文 value 'g'/'ml'(与食材库/USDA 一致, 后端据此识别可换算克);
// 其余为"单位本位"原子单位, value == label(中文), 后端视为该食材唯一单位、不换算克。
export const FOOD_UNITS = [
    { value: 'g', label: '克' },
    { value: 'ml', label: '毫升' },
    { value: '个', label: '个' },
    { value: '只', label: '只' },
    { value: '根', label: '根' },
    { value: '片', label: '片' },
    { value: '块', label: '块' },
    { value: '瓣', label: '瓣' },
    { value: '颗', label: '颗' },
    { value: '粒', label: '粒' },
    { value: '条', label: '条' },
    { value: '张', label: '张' },
    { value: '份', label: '份' },
    { value: '袋', label: '袋' },
    { value: '包', label: '包' },
    { value: '盒', label: '盒' },
    { value: '罐', label: '罐' },
    { value: '瓶', label: '瓶' },
    { value: '桶', label: '桶' },
    { value: '杯', label: '杯' },
    { value: '碗', label: '碗' },
    { value: '勺', label: '勺' },
    { value: '汤匙', label: '汤匙' },
    { value: '茶匙', label: '茶匙' },
    { value: '把', label: '把' },
    { value: '束', label: '束' },
    { value: '枝', label: '枝' },
    { value: '朵', label: '朵' },
    { value: '头', label: '头' },
    { value: '枚', label: '枚' },
    { value: '段', label: '段' },
    { value: '斤', label: '斤' },
    { value: '两', label: '两' },
    { value: '滴', label: '滴' },
    { value: '撮', label: '撮' },
]

// 已知单位 → 中文显示(含食材库英文单位)。未知回退原值。
const ZH_LABELS = {
    g: '克', ml: '毫升', kg: '千克', l: '升',
    piece: '个', cup: '杯', block: '块', slice: '片', clove: '瓣',
    tbsp: '汤匙', tsp: '茶匙',
    // USDA 份量导入的内置单位(E6): 鸡蛋 1 large = 50 g
    large: '大个', medium: '中个', small: '小个',
    // 英美制固定换算(小票导入, I25)
    lb: '磅', oz: '盎司', gal: '加仑', qt: '夸脱', 'fl oz': '液量盎司',
}
for (const u of FOOD_UNITS) ZH_LABELS[u.value] = u.label

// 英文显示。value 不变(仍存中文进后端), 仅改显示。多个中文量词在英文里合并(个/只/颗/枚→piece)。
const EN_LABELS = {
    g: 'g', ml: 'ml', kg: 'kg', l: 'L',
    piece: 'piece', cup: 'cup', block: 'chunk', slice: 'slice', clove: 'clove',
    tbsp: 'tbsp', tsp: 'tsp',
    large: 'large', medium: 'medium', small: 'small',
    lb: 'lb', oz: 'oz', gal: 'gal', qt: 'qt', 'fl oz': 'fl oz',
    个: 'piece', 只: 'whole', 根: 'stick', 片: 'slice', 块: 'chunk', 瓣: 'clove',
    颗: 'piece', 粒: 'grain', 条: 'strip', 张: 'sheet', 份: 'portion', 袋: 'bag',
    包: 'pack', 盒: 'box', 罐: 'can', 瓶: 'bottle', 桶: 'tub', 杯: 'cup', 碗: 'bowl',
    勺: 'spoon', 汤匙: 'tbsp', 茶匙: 'tsp', 把: 'handful', 束: 'bunch', 枝: 'sprig',
    朵: 'floret', 头: 'head', 枚: 'piece', 段: 'segment', 斤: 'jin', 两: 'liang',
    滴: 'drop', 撮: 'pinch',
}

// 按当前界面语言返回单位显示名。传入 lng 可显式指定(如 'zh'/'en'), 缺省用 i18n 当前语言。
// 组件调用时因 useTranslation 会在切换语言时重渲染, 从而拿到新语言的 label。
export function unitLabel(u, lng) {
    const lang = lng || i18n.language || 'en'
    const isZh = lang.startsWith('zh')
    if (isZh) return ZH_LABELS[u] || u
    return EN_LABELS[u] || ZH_LABELS[u] || u
}

// 质量/容量单位默认按"每 100"填营养; 其余原子单位按"每 1"。
export function defaultBasisFor(unitValue) {
    return unitValue === 'g' || unitValue === 'ml' ? 100 : 1
}

// ── 食材多单位(E1, D-E1): 读后端 ingredient.allowed_units / unit_options ──

export function unitsOf(ingredient) {
    return ingredient?.allowed_units?.length ? ingredient.allowed_units : ['g']
}

export function canonicalOf(ingredient) {
    return ingredient?.nutrition_basis_unit || 'g'
}

export function optionOf(ingredient, unit) {
    return (ingredient?.unit_options || []).find((o) => o.unit === unit)
}

// 换成规范单位后的量(显示「≈ 300 g」用); 规范单位本身或不认识的单位返回 null
export function canonicalAmount(ingredient, amount, unit) {
    const opt = optionOf(ingredient, unit)
    const n = Number(amount)
    if (!opt || opt.kind === 'canonical' || !(n > 0)) return null
    return n * Number(opt.amount_in_canonical)
}

// ── 采购结算选单位(E5): 清单条目只带 unit + unit_options + allowed_units, 包成 UnitSelect 认得的样子 ──

export function unitSourceOf(item) {
    const canonical = item?.unit || 'g'
    return {
        nutrition_basis_unit: canonical,
        unit_options: item?.unit_options || [],
        allowed_units: item?.allowed_units?.length ? item.allowed_units : [canonical],
    }
}

// 同一个量换个单位表示(450 g → 0.9 斤), 保留两位小数; 换算不了(单位不认识 / 没填量)返回 null
export function convertAmount(ingredient, amount, from, to) {
    const n = Number(amount)
    const f = optionOf(ingredient, from)
    const t = optionOf(ingredient, to)
    if (!(n > 0) || !f || !t) return null
    return String(Number((n * Number(f.amount_in_canonical) / Number(t.amount_in_canonical)).toFixed(2)))
}
