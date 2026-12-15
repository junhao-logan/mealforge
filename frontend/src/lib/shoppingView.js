// src/lib/shoppingView.js
// A8: 清单里同一食材的自动项 + 手动项在界面上合成一行(数据库仍是多行, 重算时手动部分不丢)。
// 结算时只提交代表行, 后端会把同食材的兄弟行一起标记已购(不重复入库)。

import { makeAmountFmt } from '@/lib/inventoryView'
import { localName } from '@/lib/localName'
import { convertAmount, unitSourceOf } from '@/lib/units'

// 返回显示行: { key, rep, items, name, unit, needed, autoAmt, manualAmt, purchased, purchasedAmt, purchasedUnit, merged }
// purchasedAmt + purchasedUnit = 用户结算时填的原样(E5: 可能是「2 斤」而不是规范单位)
export function groupListItems(items) {
    const rows = []
    const groups = {}
    for (const it of items) {
        // 纯文本项 / 不入库项: 不合并, 各自一行
        if (it.ingredient_id == null || !it.add_to_inventory) {
            rows.push(single(it))
            continue
        }
        const key = `${it.ingredient_id}|${it.is_purchased ? 'done' : 'todo'}`
        if (!groups[key]) {
            groups[key] = {
                key, items: [], name: localName(it.ingredient_name, it.ingredient_name_i18n), unit: it.unit || 'g',
                needed: 0, autoAmt: 0, manualAmt: 0, purchased: it.is_purchased, bought: [],
            }
            rows.push(groups[key])
        }
        const g = groups[key]
        g.items.push(it)
        const n = Number(it.needed_grams) || 0
        g.needed += n
        if (it.source === 'auto') g.autoAmt += n; else g.manualAmt += n
        if (it.purchased_amount != null) g.bought.push(it)
    }
    for (const g of Object.values(groups)) {
        Object.assign(g, purchasedOf(g.bought, g.unit))
        delete g.bought
        // 代表行: 优先自动项(兄弟行由后端一起关)
        g.rep = g.items.find((i) => i.source === 'auto') || g.items[0]
        g.merged = g.items.length > 1
    }
    return rows
}

function single(it) {
    const n = Number(it.needed_grams) || 0
    return {
        key: `item-${it.id}`, rep: it, items: [it],
        name: localName(it.ingredient_name, it.ingredient_name_i18n) || it.item_name, unit: it.unit || 'g',
        needed: n, autoAmt: it.source === 'auto' ? n : 0, manualAmt: it.source === 'auto' ? 0 : n,
        purchased: it.is_purchased, merged: false,
        ...purchasedOf(it.purchased_amount != null ? [it] : [], it.unit || 'g'),
    }
}

// 已买多少: 都用同一个单位填的 → 原样相加(「已买 2 斤」); 单位不一 → 按规范单位量相加
function purchasedOf(bought, canonical) {
    if (bought.length === 0) return { purchasedAmt: 0, purchasedUnit: canonical }
    const units = new Set(bought.map((it) => it.purchased_unit || canonical))
    if (units.size === 1) {
        return {
            purchasedAmt: bought.reduce((s, it) => s + (Number(it.purchased_amount) || 0), 0),
            purchasedUnit: [...units][0],
        }
    }
    return {
        purchasedAmt: bought.reduce((s, it) => s + (Number(it.purchased_grams) || 0), 0),
        purchasedUnit: canonical,
    }
}

// I24: 勾选 / 加入清单时的预填 —— 按常用单位(同库存页 I22)填「缺多少」: 450 g → { amount: '3', unit: '碗' }。
// item = 清单条目或缺口行(带 unit / display_unit / unit_options); canonicalAmt = 规范单位量。
// 换算不了或四舍五入成 0(3 g 米 = 0 斤)时退回规范单位, 不预填「0 斤」。
export function prefillIn(item, canonicalAmt) {
    const canonicalUnit = item?.unit || 'g'
    const n = Number(canonicalAmt) || 0
    const plain = { amount: n ? String(Number(n.toFixed(2))) : '', unit: canonicalUnit }
    const unit = makeAmountFmt(item).unit
    if (unit === canonicalUnit || !(n > 0)) return plain
    const converted = convertAmount(unitSourceOf(item), n, canonicalUnit, unit)
    return Number(converted) > 0 ? { amount: converted, unit } : plain
}
