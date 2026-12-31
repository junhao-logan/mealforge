// src/lib/inventoryView.js
// 库存页(A4)的纯函数: 数量格式化 / FEFO 排序 / 按「食材 + 储存区」合并。
import i18n from '@/i18n'
import { unitLabel } from '@/lib/units'

export const ZONED_KEYS = ['pantry', 'fridge', 'freezer']

// 批次所在区: 三区之外(含 null)一律归「未指定」
export function zoneOf(location) {
    return ZONED_KEYS.includes(location) ? location : 'unzoned'
}

export const ZONE_LABEL_KEYS = {
    pantry: 'inventory.zonePantry',
    fridge: 'inventory.zoneFridge',
    freezer: 'inventory.zoneFreezer',
    unzoned: 'inventory.zoneUnzoned',
}

// 储存区下拉选项(F6: 原先 3 个弹窗各写一份)。'' = 「未指定」(表单里的空选项, 存后端为 null)
// 顺序由调用方给: 添加弹窗沿用 ZONED_KEYS(常温在前); 编辑 / 入库弹窗是冷藏在前 + 未指定(现状, 未改)
export const PICKER_ZONE_KEYS = ['fridge', 'pantry', 'freezer', '']

export function zoneOptions(keys) {
    return keys.map((k) => ({
        value: k,
        labelKey: k === '' ? 'inventory.zoneUnspecified' : ZONE_LABEL_KEYS[k],
    }))
}

// 数量 + 单位: 最多两位小数、去掉多余的 0。单位按界面语言显示(块 → chunk)
export function fmtAmount(value, unit) {
    const n = Number(value) || 0
    const s = String(Number(n.toFixed(2)))
    return unit ? `${s} ${unitLabel(unit)}` : s
}

// ── E3(I22): 库存页按「常用单位」显示 ──
// brief = GET /inventory/reservations 的 ingredients[id]: unit(规范) + display_unit(最近一次入库用的单位)
// + unit_options(换算)。存储 / 计算仍是规范单位, 这里只在显示那一刻换算。
// 返回 { unit, amt(v), canonical(v) }: amt 按显示单位格式化; canonical 给「≈ 450 g」用,
// 显示单位就是规范单位(或换算不了)时为 null —— 界面与 E3 之前完全一样。
export function makeAmountFmt(brief) {
    const canonicalUnit = brief?.unit || 'g'
    const unit = brief?.display_unit || canonicalUnit
    const opt = unit !== canonicalUnit
        ? (brief?.unit_options || []).find((o) => o.unit === unit)
        : null
    const factor = opt ? Number(opt.amount_in_canonical) : 0
    const inCanonical = (v) => fmtAmount(v, canonicalUnit)
    if (!(factor > 0)) return { unit: canonicalUnit, amt: inCanonical, canonical: () => null }
    return {
        unit,
        amt: (v) => {
            const n = Number(v) || 0
            const shown = Number((n / factor).toFixed(2))
            // 量太小、换算后四舍五入成 0(3 g 米 = 0 斤)时, 这一个数退回规范单位, 免得显示「0 斤」
            return shown === 0 && n > 0 ? inCanonical(n) : fmtAmount(shown, unit)
        },
        canonical: inCanonical,
    }
}

// ── I33: 营养按食品单位显示 ──
// 按包 / 盒 / 瓶 / 个入库的显示每 1 个单位的营养; 按重量 / 容量入库的仍按基准量(多数是每 100 g)。
const MEASURE_UNITS = new Set(['g', 'kg', 'mg', 'oz', 'lb', '斤', '两', 'ml', 'l', 'L', 'fl oz', 'pt', 'qt', 'gal'])

// brief: { unit(规范), display_unit, unit_options }。amount = 这份营养对应多少规范单位;
// perUnit = 正好 1 个食品单位(unit)
export function nutritionPerUnit(nutrition, brief) {
    const canonical = brief?.unit || 'g'
    const shown = brief?.display_unit || canonical
    const basis = Number(nutrition.basis_amount)
    const opt = shown !== canonical && (brief?.unit_options || []).find((o) => o.unit === shown)
    const size = shown === canonical ? 1 : Number(opt?.amount_in_canonical)
    const perUnit = !MEASURE_UNITS.has(shown) && size > 0
    const amount = perUnit ? size : basis
    const scale = (v) => (v == null || !(basis > 0) ? null : Number(v) * amount / basis)
    return {
        perUnit, amount, canonical, unit: perUnit ? shown : canonical,
        calories: scale(nutrition.calories), protein: scale(nutrition.protein),
        carbs: scale(nutrition.carbs), fat: scale(nutrition.fat),
    }
}

// 「589 千卡/包」「30 千卡/100 克」
export function kcalText(view) {
    if (view.calories == null) return null
    return i18n.t('inventory.kcalPer', {
        cal: Math.round(view.calories),
        basis: view.perUnit ? unitLabel(view.unit) : fmtAmount(view.amount, view.unit),
    })
}

// 小票里的新食物(每 100 g 营养 + 整包净重): 按包装单位算, unit 不是包装单位就按 100 g
export function draftKcalText(per100g, packageUnit, packageGrams, unit = packageUnit) {
    if (per100g?.calories == null) return null
    const usePack = packageUnit && Number(packageGrams) > 0 && unit === packageUnit
    return kcalText(nutritionPerUnit({ ...per100g, basis_amount: 100 }, {
        unit: 'g', display_unit: usePack ? packageUnit : 'g',
        unit_options: usePack ? [{ unit: packageUnit, amount_in_canonical: packageGrams }] : [],
    }))
}

// 手上这些一共多少千卡(I30); 热量未知 → null。I33 修订 1 起页面不再显示, 留着以后用
export function totalKcal(nutrition, total) {
    const basis = Number(nutrition?.basis_amount)
    if (nutrition?.calories == null || !(basis > 0)) return null
    return Math.round(Number(nutrition.calories) * Number(total) / basis)
}

// 'YYYY-MM-DD' → 本地日期(避免 UTC 解析差一天)
export function parseDate(s) {
    return s ? new Date(s + 'T00:00:00') : null
}

// FEFO 全序: 过期日 → 购买日 → id, 空值排最后(与后端扣减顺序一致)
export function fefoCompare(a, b) {
    const k = (v) => (v ? v : '9999-12-31')
    return (
        k(a.expires_at).localeCompare(k(b.expires_at)) ||
        k(a.purchased_at).localeCompare(k(b.purchased_at)) ||
        a.id - b.id
    )
}

// 批次 + 预留 → 按「食材 + 储存区」合并的卡片数据
export function groupInventory(items, reservations) {
    const resByBatch = {}
    for (const b of reservations?.batches || []) resByBatch[b.batch_id] = b

    const groups = {}
    for (const it of items) {
        const zone = zoneOf(it.location)
        const key = `${it.ingredient_id}|${zone}`
        const r = resByBatch[it.id]
        const qty = Number(it.quantity_grams) || 0
        const batch = {
            ...it,
            quantity: qty,
            reserved: r ? Number(r.reserved) : 0,
            free: r ? Number(r.free) : qty,
            allocations: r ? r.allocations : [],
        }
        if (!groups[key]) {
            groups[key] = { key, zone, ingredient_id: it.ingredient_id, batches: [] }
        }
        groups[key].batches.push(batch)
    }

    for (const g of Object.values(groups)) {
        g.batches.sort(fefoCompare)
        g.total = g.batches.reduce((s, b) => s + b.quantity, 0)
        g.reserved = g.batches.reduce((s, b) => s + b.reserved, 0)
        g.free = g.batches.reduce((s, b) => s + b.free, 0)
        // 最早过期: 只看还有余量的批次(都为 0 时退回全部)
        const live = g.batches.filter((b) => b.quantity > 0)
        g.earliestExpiry = (live.length ? live : g.batches)
            .map((b) => b.expires_at).filter(Boolean).sort()[0] || null
    }
    return Object.values(groups)
}
