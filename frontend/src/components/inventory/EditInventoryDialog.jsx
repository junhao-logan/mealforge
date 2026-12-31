// src/components/inventory/EditInventoryDialog.jsx
// 编辑库存批次: 改数量/过期日/储存区 → PATCH /inventory/{id}(盘点修正); 底部可删除这批
// E3(I22): 数量默认按常用单位填(与库存卡片一致), 可换单位; 保存时换成规范单位(后端不变)
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import {
    Dialog, DialogContent, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { useApi } from '@/hooks/useApi'
import { api } from '@/lib/api'
import { UnitHint, UnitSelect } from '@/components/ingredients/UnitPicker'
import { focusUnlessTouch } from '@/lib/dialogFocus'
import { makeAmountFmt, PICKER_ZONE_KEYS, zoneOf, zoneOptions } from '@/lib/inventoryView'
import { convertAmount, optionOf, unitSourceOf } from '@/lib/units'

// 储存区: value 存后端, labelKey 显示('' = 未指定)
const ZONES = zoneOptions(PICKER_ZONE_KEYS)

export function EditInventoryDialog({ item, name, ingredient, onClose }) {
    const { t } = useTranslation()
    return (
        <Dialog open={item !== null} onOpenChange={(o) => { if (!o) onClose?.() }}>
            <DialogContent initialFocus={focusUnlessTouch}>
                <DialogHeader>
                    <DialogTitle>{t('inventory.editTitle', { name })}</DialogTitle>
                </DialogHeader>
                {/* 表单在弹窗内容里: 每次打开重新挂载, 用当前值做初始值(不在 effect 里预填 state) */}
                <EditInventoryForm item={item} ingredient={ingredient} onClose={onClose} />
            </DialogContent>
        </Dialog>
    )
}

function EditInventoryForm({ item, ingredient, onClose }) {
    const { t } = useTranslation()
    const { call } = useApi()
    // 单位来源: 规范单位 + 可选单位(只有规范单位时 UnitSelect 显示成灰色标签)
    const source = unitSourceOf(ingredient)
    const canonical = source.nutrition_basis_unit
    const original = item?.quantity_grams != null ? String(Number(Number(item.quantity_grams).toFixed(2))) : ''
    const [unit, setUnit] = useState(() => makeAmountFmt(ingredient).unit)
    const [quantity, setQuantity] = useState(() => (
        unit === canonical ? original : (convertAmount(source, original, canonical, unit) ?? original)
    ))
    // 没动过数量: 保存时原样回传规范单位量, 不让「0.67 碗」四舍五入后变成 100.5 g
    const [touched, setTouched] = useState(false)
    const [expiresAt, setExpiresAt] = useState(() => item?.expires_at || '')
    const [location, setLocation] = useState(() => (
        zoneOf(item?.location) !== 'unzoned' ? item.location : ''
    ))
    const [submitting, setSubmitting] = useState(false)
    const [error, setError] = useState(null)

    // 换单位: 同一个量换个单位表示(3 碗 → 450 g); 换算不了就保留原数字
    function changeUnit(next) {
        setQuantity((q) => convertAmount(source, q, unit, next) ?? q)
        setUnit(next)
    }

    async function save() {
        if (quantity === '' || Number(quantity) < 0) { setError(t('inventory.errAmountZero')); return }
        const factor = Number(optionOf(source, unit)?.amount_in_canonical) || 1
        const quantityCanonical = !touched && item?.quantity_grams != null
            ? Number(item.quantity_grams)
            : Number((Number(quantity) * (unit === canonical ? 1 : factor)).toFixed(2))
        try {
            setSubmitting(true)
            setError(null)
            await call(api.patch, `/inventory/${item.id}`, {
                body: {
                    quantity_grams: quantityCanonical,
                    expires_at: expiresAt || null,
                    location: location || null,
                },
            })
            onClose?.()
        } catch (e) {
            setError(e.message || t('common.saveFailed'))
        } finally {
            setSubmitting(false)
        }
    }

    async function remove() {
        if (!confirm(t('inventory.confirmDelete'))) return
        try {
            setSubmitting(true)
            setError(null)
            await call(api.del, `/inventory/${item.id}`)
            onClose?.()
        } catch (e) {
            setError(e.message || t('common.deleteFailed'))
        } finally {
            setSubmitting(false)
        }
    }

    return (
        <div className="space-y-4">
            <div>
                <label className="mb-1 block text-sm font-medium text-slate-700">{t('inventory.quantity')}</label>
                <div className="flex gap-2">
                    <input
                        type="number" min="0" step="any"
                        className="min-w-0 flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
                        value={quantity}
                        onChange={(e) => { setQuantity(e.target.value); setTouched(true) }}
                    />
                    <UnitSelect
                        ingredient={source} value={unit} onChange={changeUnit}
                        className="flex shrink-0 items-center py-2"
                    />
                </div>
                <UnitHint ingredient={source} amount={quantity} unit={unit} />
            </div>
            <div>
                <label className="mb-1 block text-sm font-medium text-slate-700">{t('inventory.expiry')}</label>
                <input
                    type="date"
                    className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                    value={expiresAt}
                    onChange={(e) => setExpiresAt(e.target.value)}
                />
            </div>
            <div>
                <label className="mb-1 block text-sm font-medium text-slate-700">{t('inventory.storageZone')}</label>
                <select
                    className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                    value={location}
                    onChange={(e) => setLocation(e.target.value)}
                >
                    {ZONES.map((z) => (
                        <option key={z.value} value={z.value}>{t(z.labelKey)}</option>
                    ))}
                </select>
            </div>
            {error && <p className="text-sm text-red-500">{error}</p>}
            <button
                className="w-full rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                onClick={save}
                disabled={submitting}
            >
                {submitting ? t('common.saving') : t('common.save')}
            </button>
            <button
                type="button"
                className="w-full rounded-lg px-4 py-2 text-sm font-medium text-red-600 hover:bg-red-50 disabled:opacity-50"
                onClick={remove}
                disabled={submitting}
            >
                {t('common.delete')}
            </button>
        </div>
    )
}
