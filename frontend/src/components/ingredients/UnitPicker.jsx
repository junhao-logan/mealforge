// src/components/ingredients/UnitPicker.jsx
// 食材多单位(E1, D-E1): 单位下拉 + 「添加单位」面板, 加库存 / 写配方共用。
//
// 单位和换算来自后端 ingredient.unit_options(顺序 = 下拉顺序, 第一项默认选中):
// 展示单位 → 规范单位 → 固定换算(斤 / 两 / kg…)→ 内置 → 我加的。
// 添加单位二选一: 填换算量(1 碗 = 150 g), 或填「1 碗的营养」由后端按热量反推;
// 三大营养素对不上时后端回 409, 这里给「仍然保存 / 建成新食物 / 返回修改」。
// 「我加的单位」可以改大小(E4, PATCH)或删除; 改名不支持(库存按单位名显示, 见 I22)。
// 作为视图嵌在弹窗里, 不开新弹窗(与 CreateIngredientForm 同理, 避免嵌套弹窗)。
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useApi } from '@/hooks/useApi'
import { api } from '@/lib/api'
import { fmtAmount } from '@/lib/inventoryView'
import {
    FOOD_UNITS, canonicalAmount, canonicalOf, optionOf, unitLabel, unitsOf,
} from '@/lib/units'

// 下拉项文字: 食材自己的单位带上大小(「碗 · 150 g」), 规范单位和斤 / 两这类固定换算不用
function optionText(ingredient, unit) {
    const opt = optionOf(ingredient, unit)
    if (!opt || opt.kind === 'canonical' || opt.kind === 'fixed') return unitLabel(unit)
    return `${unitLabel(unit)} · ${fmtAmount(opt.amount_in_canonical, canonicalOf(ingredient))}`
}

// 单位下拉(只有一个单位时显示成灰色标签)
export function UnitSelect({ ingredient, value, onChange, className = '' }) {
    const units = unitsOf(ingredient)
    if (units.length === 1) {
        return (
            <span className={`whitespace-nowrap rounded-md border border-slate-200 bg-slate-50 px-3 text-sm text-slate-500 ${className}`}>
                {unitLabel(units[0])}
            </span>
        )
    }
    return (
        <select
            className={`rounded-md border border-slate-300 px-2 text-sm ${className}`}
            value={value}
            onChange={(e) => onChange(e.target.value)}
        >
            {units.map((u) => <option key={u} value={u}>{optionText(ingredient, u)}</option>)}
        </select>
    )
}

// 「≈ 300 g」小字; 选的是规范单位或还没填量时不显示
export function UnitHint({ ingredient, amount, unit }) {
    const { t } = useTranslation()
    const n = canonicalAmount(ingredient, amount, unit)
    if (n === null) return null
    return (
        <p className="mt-1 text-xs text-slate-400">
            {t('units.approx', { amount: fmtAmount(n, canonicalOf(ingredient)) })}
        </p>
    )
}

// 「+ 添加单位」按钮 + 展开的面板。
// onIngredientChange(updated, newUnit?): 加 / 删之后后端返回的新食材; 加成功时 newUnit = 新单位(父级可直接选中)。
// onCreateFood(prefill): 营养对不上时「建成新食物」; 不传就不显示这个按钮。
export function AddUnitButton({ ingredient, onIngredientChange, onCreateFood }) {
    const { t } = useTranslation()
    const [open, setOpen] = useState(false)
    if (!open) {
        return (
            <button
                type="button"
                className="mt-1 flex items-center gap-1 text-xs text-slate-500 hover:text-slate-900"
                onClick={() => setOpen(true)}
            >
                <Plus className="h-3.5 w-3.5" /> {t('units.addUnit')}
            </button>
        )
    }
    return (
        <AddUnitPanel
            ingredient={ingredient}
            onClose={() => setOpen(false)}
            onIngredientChange={onIngredientChange}
            onCreateFood={onCreateFood}
        />
    )
}

function AddUnitPanel({ ingredient, onClose, onIngredientChange, onCreateFood }) {
    const { t } = useTranslation()
    const { call } = useApi()
    const canonical = canonicalOf(ingredient)
    const existing = new Set(unitsOf(ingredient))
    // 可选的新单位: 单位表里还没有的。g / ml 放最后 —— 主要给「块」本位食材补克数用
    const isMass = (u) => u === 'g' || u === 'ml'
    const values = FOOD_UNITS.map((u) => u.value)
    const choices = [...values.filter((u) => !isMass(u)), ...values.filter(isMass)]
        .filter((u) => !existing.has(u))
    const [unit, setUnit] = useState(choices.includes('碗') ? '碗' : choices[0] || '')
    const [mode, setMode] = useState('amount')          // 'amount' | 'nutrition'
    const [amount, setAmount] = useState('')
    const [cal, setCal] = useState('')
    const [protein, setProtein] = useState('')
    const [carbs, setCarbs] = useState('')
    const [fat, setFat] = useState('')
    const [editing, setEditing] = useState(null)        // 正在改大小的「我的单位」(E4), null = 添加
    const [mismatch, setMismatch] = useState(null)      // 后端 409 的 params
    const [submitting, setSubmitting] = useState(false)
    const [error, setError] = useState(null)

    const mine = (ingredient.unit_options || []).filter((o) => o.deletable)
    const num = (v) => (v === '' ? null : Number(v))
    const nutrition = () => ({ calories: Number(cal), protein: num(protein), carbs: num(carbs), fat: num(fat) })
    const str = (v) => (v === null || v === undefined ? '' : String(Number(v)))
    // 当前表单针对的单位: 编辑时是那个单位(不可改名), 添加时是下拉选的
    const target = editing ? editing.unit : unit

    function fill(nextMode, nextAmount, n) {
        setMode(nextMode)
        setAmount(nextAmount)
        setCal(str(n?.calories))
        setProtein(str(n?.protein))
        setCarbs(str(n?.carbs))
        setFat(str(n?.fat))
        setError(null)
    }

    // 进入编辑: 按当初的填法预填(填营养的单位带回当初填的营养)
    function startEdit(opt) {
        setEditing(opt)
        fill(opt.defined_by === 'nutrition' ? 'nutrition' : 'amount', str(opt.amount_in_canonical), opt.entered_nutrition)
    }

    function stopEdit() {
        setEditing(null)
        fill('amount', '', null)
    }

    async function save(acceptMismatch = false) {
        if (!target) return
        if (mode === 'amount' && !(Number(amount) > 0)) { setError(t('units.errAmount')); return }
        if (mode === 'nutrition' && !(Number(cal) > 0)) { setError(t('units.errCalories')); return }
        const size = mode === 'amount'
            ? { amount_in_canonical: Number(amount) }
            : { nutrition: nutrition(), accept_mismatch: acceptMismatch }
        try {
            setSubmitting(true)
            setError(null)
            if (editing) {
                const updated = await call(
                    api.patch, `/ingredients/${ingredient.id}/units/${editing.id}`, { body: size },
                )
                onIngredientChange?.(updated)
                setMismatch(null)
                stopEdit()
                return
            }
            const updated = await call(api.post, `/ingredients/${ingredient.id}/units`, { body: { unit, ...size } })
            onIngredientChange?.(updated, unit)
            onClose()
        } catch (e) {
            if (e.code === 'ingredient.unit_nutrition_mismatch') setMismatch(e.params)
            else setError(e.message || t('common.saveFailed'))
        } finally {
            setSubmitting(false)
        }
    }

    async function remove(opt) {
        try {
            setError(null)
            const updated = await call(api.del, `/ingredients/${ingredient.id}/units/${opt.id}`)
            if (editing?.id === opt.id) stopEdit()
            onIngredientChange?.(updated)
        } catch (e) {
            setError(e.message || t('common.deleteFailed'))
        }
    }

    // 营养对不上: 解释 + 三个出口
    if (mismatch) {
        const fieldName = (f) => t(`units.field.${f}`)
        return (
            <div className="mt-2 space-y-2 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm">
                <p className="font-medium text-amber-900">{t('units.mismatchTitle')}</p>
                <p className="text-amber-900">
                    {t('units.mismatchBody', {
                        unit: unitLabel(target),
                        amount: fmtAmount(mismatch.amount, mismatch.unit),
                    })}
                </p>
                <ul className="list-disc pl-5 text-amber-900">
                    {(mismatch.mismatched || []).map((m) => (
                        <li key={m.field}>
                            {t('units.mismatchLine', {
                                field: fieldName(m.field), entered: m.entered, expected: m.expected,
                            })}
                        </li>
                    ))}
                </ul>
                <p className="text-xs text-amber-800">{t('units.mismatchHint')}</p>
                {error && <p className="text-red-500">{error}</p>}
                <div className="flex flex-wrap gap-2 pt-1">
                    {onCreateFood && !editing && (
                        <button
                            type="button"
                            className="rounded-md bg-slate-900 px-3 py-1.5 text-white hover:bg-slate-800"
                            onClick={() => onCreateFood({
                                unit, basis: 1, cal, protein, carbs, fat,
                            })}
                        >
                            {t('units.createFood')}
                        </button>
                    )}
                    <button
                        type="button"
                        className="rounded-md border border-slate-300 bg-white px-3 py-1.5 hover:bg-slate-50 disabled:opacity-50"
                        onClick={() => save(true)}
                        disabled={submitting}
                    >
                        {t('units.saveAnyway')}
                    </button>
                    <button
                        type="button"
                        className="px-2 py-1.5 text-slate-500 hover:text-slate-800"
                        onClick={() => setMismatch(null)}
                    >
                        {t('units.backToEdit')}
                    </button>
                </div>
            </div>
        )
    }

    return (
        <div className="mt-2 space-y-3 rounded-md border border-slate-200 bg-slate-50 p-3 text-sm">
            <div className="flex items-center justify-between">
                <span className="font-medium text-slate-700">
                    {editing ? t('units.editTitle', { unit: unitLabel(editing.unit) }) : t('units.addTitle')}
                </span>
                <button
                    type="button"
                    className="text-xs text-slate-500 hover:text-slate-800"
                    onClick={editing ? stopEdit : onClose}
                >
                    {t('common.cancel')}
                </button>
            </div>

            {mine.length > 0 && (
                <div>
                    <p className="mb-1 text-xs text-slate-500">{t('units.mine')}</p>
                    <ul className="space-y-1">
                        {mine.map((o) => (
                            <li
                                key={o.id}
                                className={`flex items-center justify-between gap-2 rounded px-2 py-1 ${editing?.id === o.id ? 'bg-slate-200' : 'bg-white'}`}
                            >
                                <span className="text-slate-700">
                                    {t('units.equation', {
                                        unit: unitLabel(o.unit),
                                        amount: fmtAmount(o.amount_in_canonical, canonical),
                                    })}
                                </span>
                                <span className="flex items-center gap-3">
                                    <button
                                        type="button"
                                        className="text-slate-400 hover:text-slate-900"
                                        aria-label={t('common.edit')}
                                        title={t('common.edit')}
                                        onClick={() => startEdit(o)}
                                    >
                                        <Pencil className="h-3.5 w-3.5" />
                                    </button>
                                    <button
                                        type="button"
                                        className="text-slate-400 hover:text-red-500"
                                        aria-label={t('common.delete')}
                                        title={t('common.delete')}
                                        onClick={() => remove(o)}
                                    >
                                        <Trash2 className="h-3.5 w-3.5" />
                                    </button>
                                </span>
                            </li>
                        ))}
                    </ul>
                </div>
            )}

            {editing ? (
                <p className="text-xs text-slate-500">{t('units.editHint', { unit: unitLabel(editing.unit) })}</p>
            ) : (
                <div className="flex items-center gap-2">
                    <span className="text-slate-600">{t('units.unit')}</span>
                    <select
                        className="rounded-md border border-slate-300 px-2 py-1.5"
                        value={unit}
                        onChange={(e) => setUnit(e.target.value)}
                    >
                        {choices.map((u) => <option key={u} value={u}>{unitLabel(u)}</option>)}
                    </select>
                </div>
            )}

            <div className="flex gap-1 rounded-md bg-white p-1 text-xs">
                {['amount', 'nutrition'].map((m) => (
                    <button
                        key={m}
                        type="button"
                        className={`flex-1 rounded px-2 py-1 ${mode === m ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
                        onClick={() => { setMode(m); setError(null) }}
                    >
                        {t(m === 'amount' ? 'units.modeAmount' : 'units.modeNutrition')}
                    </button>
                ))}
            </div>

            {mode === 'amount' ? (
                <div className="flex items-center gap-2">
                    <span className="whitespace-nowrap text-slate-600">{t('units.onePrefix', { unit: unitLabel(target) })}</span>
                    <input
                        type="number" min="0" step="any"
                        className="w-24 rounded-md border border-slate-300 px-2 py-1.5"
                        value={amount}
                        onChange={(e) => setAmount(e.target.value)}
                    />
                    <span className="text-slate-600">{unitLabel(canonical)}</span>
                </div>
            ) : (
                <div>
                    <p className="mb-1 text-slate-600">{t('units.nutritionOf', { unit: unitLabel(target) })}</p>
                    <div className="grid grid-cols-2 gap-2">
                        <NumField label={t('ingredient.calories')} value={cal} onChange={setCal} />
                        <NumField label={t('ingredient.protein')} value={protein} onChange={setProtein} />
                        <NumField label={t('ingredient.carbs')} value={carbs} onChange={setCarbs} />
                        <NumField label={t('ingredient.fat')} value={fat} onChange={setFat} />
                    </div>
                    <p className="mt-1 text-xs text-slate-400">{t('units.nutritionHint')}</p>
                </div>
            )}

            {error && <p className="text-red-500">{error}</p>}

            <button
                type="button"
                className="w-full rounded-md bg-slate-900 px-3 py-1.5 text-white hover:bg-slate-800 disabled:opacity-50"
                onClick={() => save(false)}
                disabled={submitting || !target}
            >
                {submitting ? t('common.saving') : t(editing ? 'units.saveEdit' : 'units.save')}
            </button>
        </div>
    )
}

function NumField({ label, value, onChange }) {
    return (
        <label className="block">
            <span className="mb-0.5 block text-xs text-slate-500">{label}</span>
            <input
                type="number" min="0" step="any"
                className="w-full rounded-md border border-slate-300 px-2 py-1.5"
                value={value}
                onChange={(e) => onChange(e.target.value)}
            />
        </label>
    )
}
