// src/components/inventory/NutritionEditDialog.jsx
// 改自己食材的营养(I30): 照包装填「每多少克 + 热量 / 三大营养」→ PUT /ingredients/{id}/nutrition,
// 后端换算成食材的营养基准(多数是每 100 g)并重算用到它的菜谱。
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import {
    Dialog, DialogContent, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { useApi } from '@/hooks/useApi'
import { api } from '@/lib/api'
import { focusUnlessTouch } from '@/lib/dialogFocus'
import { fmtAmount, nutritionPerUnit } from '@/lib/inventoryView'
import { unitLabel } from '@/lib/units'

const FIELDS = ['calories', 'protein', 'carbs', 'fat']
const str = (v) => (v == null ? '' : String(Number(Number(v).toFixed(2))))

export function NutritionEditDialog({ ingredientId, name, info, onClose }) {
    const { t } = useTranslation()
    return (
        <Dialog open={ingredientId != null} onOpenChange={(o) => { if (!o) onClose?.() }}>
            <DialogContent initialFocus={focusUnlessTouch}>
                <DialogHeader>
                    <DialogTitle>{t('inventory.editNutritionTitle', { name })}</DialogTitle>
                </DialogHeader>
                {info?.nutrition && (
                    <NutritionForm ingredientId={ingredientId} info={info} onClose={onClose} />
                )}
            </DialogContent>
        </Dialog>
    )
}

function NutritionForm({ ingredientId, info, onClose }) {
    const { t } = useTranslation()
    const { call } = useApi()
    // 默认按 1 个食品单位填(1 包 = 136.9 克), 用户可以改成包装上写的一份(I33)
    const [view] = useState(() => nutritionPerUnit(info.nutrition, info))
    const [initial] = useState(() => ({
        amount: str(view.amount),
        ...Object.fromEntries(FIELDS.map((k) => [k, str(view[k])])),
    }))
    const [form, setForm] = useState(initial)
    const [saving, setSaving] = useState(false)
    const [error, setError] = useState(null)

    async function save() {
        if (!(Number(form.amount) > 0)) { setError(t('receipt.errServing')); return }
        if (form.calories.trim() === '') { setError(t('receipt.errCalories')); return }
        // 没改就不存: 换算过的数存回去会有误差, 来源也会变成「手填」
        if (Object.keys(initial).every((k) => form[k] === initial[k])) { onClose?.(); return }
        try {
            setSaving(true)
            setError(null)
            await call(api.put, `/ingredients/${ingredientId}/nutrition`, {
                body: {
                    amount: Number(form.amount),
                    ...Object.fromEntries(FIELDS.map((k) => [k, form[k].trim() === '' ? null : Number(form[k])])),
                },
            })
            onClose?.()
        } catch (e) {
            setError(e.message || t('common.saveFailed'))
            setSaving(false)
        }
    }

    const field = (k, label) => (
        <label className="block text-sm text-slate-700">
            {label}
            <input
                type="number" inputMode="decimal" min="0" step="any" placeholder="—"
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                value={form[k]}
                onChange={(e) => { setForm({ ...form, [k]: e.target.value }); setError(null) }}
            />
        </label>
    )
    return (
        <div className="space-y-4">
            <p className="text-xs text-slate-500">{t('inventory.editNutritionHint')}</p>
            <div>
                {field('amount', t('inventory.servingOf', { unit: unitLabel(info.unit) }))}
                {view.perUnit && view.unit !== view.canonical && (
                    <p className="mt-1 text-xs text-slate-500">
                        {t('units.equation', { unit: unitLabel(view.unit), amount: fmtAmount(view.amount, view.canonical) })}
                    </p>
                )}
            </div>
            <div className="grid grid-cols-2 gap-3">
                {FIELDS.map((k) => <div key={k}>{field(k, t(`ingredient.${k}`))}</div>)}
            </div>
            {error && <p className="text-sm text-red-500">{error}</p>}
            <button
                type="button"
                className="w-full rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                onClick={save}
                disabled={saving}
            >
                {saving ? t('common.saving') : t('common.save')}
            </button>
        </div>
    )
}
