// src/components/recipes/CreateRecipeDialog.jsx
// 手动创建菜谱(精简版): 菜名 + 做法说明 + 配料(≥1) → POST /recipes
// 配料的食材从库里搜/或现场创建(A2 单位本位), 单位下拉用后端 allowed_units。
import { Plus, Search, Trash2, X } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { CreateIngredientForm } from '@/components/ingredients/CreateIngredientForm'
import { AddUnitButton, UnitHint, UnitSelect } from '@/components/ingredients/UnitPicker'
import {
    Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { useApi } from '@/hooks/useApi'
import { useIngredientSearch } from '@/hooks/useApiQuery'
import { useDebounce } from '@/hooks/useDebounce'
import { api } from '@/lib/api'
import { localName } from '@/lib/localName'
import { unitsOf } from '@/lib/units'

let rowSeq = 0   // 配料行 id 生成器(只在前端用)

export function CreateRecipeDialog({ onCreated }) {
    const { t } = useTranslation()
    const { call } = useApi()
    const [open, setOpen] = useState(false)
    const [submitting, setSubmitting] = useState(false)
    const [error, setError] = useState(null)

    const [name, setName] = useState('')
    const [cuisine, setCuisine] = useState('')
    const [servings, setServings] = useState('')
    const [instructions, setInstructions] = useState('')
    // 配料行: { ingredient|null, amount, unit, creating, pendingName, prefill }
    const [rows, setRows] = useState([])

    function reset() {
        setName(''); setCuisine(''); setServings(''); setInstructions('')
        setRows([]); setError(null)
    }

    function addRow() {
        // 每行一个稳定 id 作 key: 用下标当 key 时删掉中间一行, 后面行的搜索 / 新建状态会错位到上一行
        setRows((rs) => [...rs, { id: ++rowSeq, ingredient: null, amount: '', unit: 'g', creating: false, pendingName: '', prefill: null }])
    }
    function removeRow(i) {
        setRows((rs) => rs.filter((_, idx) => idx !== i))
    }
    function setRowIngredient(i, ing) {
        setRows((rs) => rs.map((r, idx) => idx === i
            ? { ...r, ingredient: ing, unit: unitsOf(ing)[0], creating: false, prefill: null }
            : r))
    }
    // 加 / 删单位后换成后端返回的新食材(E1); 加成功直接选中新单位, 删掉的是当前单位就退回第一项
    function updateRowIngredient(i, ing, newUnit) {
        setRows((rs) => rs.map((r, idx) => {
            if (idx !== i) return r
            const units = unitsOf(ing)
            const unit = newUnit && units.includes(newUnit) ? newUnit
                : units.includes(r.unit) ? r.unit : units[0]
            return { ...r, ingredient: ing, unit }
        }))
    }
    // 营养对不上 →「建成新食物」: 这一行切到创建表单, 带上单位和营养
    function createFoodForRow(i, prefill) {
        setRows((rs) => rs.map((r, idx) => idx === i
            ? { ...r, ingredient: null, creating: true, pendingName: '', prefill }
            : r))
    }
    function setRowField(i, field, val) {
        setRows((rs) => rs.map((r, idx) => idx === i ? { ...r, [field]: val } : r))
    }

    async function submit() {
        if (!name.trim()) { setError(t('recipes.errName')); return }
        if (!instructions.trim()) { setError(t('recipes.errInstructions')); return }
        const filled = rows.filter((r) => r.ingredient && Number(r.amount) > 0)
        if (filled.length === 0) { setError(t('recipes.errIngredient')); return }

        try {
            setSubmitting(true)
            setError(null)
            const body = {
                name: name.trim(),
                cuisine: cuisine.trim() || null,
                variant: {
                    name: name.trim(),
                    instructions: instructions.trim(),
                    servings: servings ? Number(servings) : 1,
                    ingredients: filled.map((r) => ({
                        ingredient_id: r.ingredient.id,
                        input_amount: Number(r.amount),
                        input_unit: r.unit,
                    })),
                },
            }
            const created = await call(api.post, '/recipes', { body })
            reset()
            setOpen(false)
            onCreated?.(created)
        } catch (e) {
            setError(e.message || t('recipes.errCreate'))
        } finally {
            setSubmitting(false)
        }
    }

    return (
        <Dialog open={open} onOpenChange={(o) => { setOpen(o); if (!o) reset() }}>
            {/* Base UI 的 Trigger 本身渲染成原生 <button>: 样式直接写在上面, 不再包一层 span(旧的 asChild 写法在 Base UI 里无效) */}
            <DialogTrigger className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
                <Plus className="h-4 w-4" />
                {t('recipes.manualCreate')}
            </DialogTrigger>
            <DialogContent>
                <DialogHeader>
                    <DialogTitle>{t('recipes.manualTitle')}</DialogTitle>
                </DialogHeader>

                <div className="max-h-[70vh] space-y-4 overflow-y-auto pr-1">
                    <div>
                        <label className="mb-1 block text-sm font-medium text-slate-700">{t('recipes.name')}</label>
                        <input
                            className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                            placeholder={t('recipes.namePh')}
                            value={name}
                            onChange={(e) => setName(e.target.value)}
                        />
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                        <div>
                            <label className="mb-1 block text-sm font-medium text-slate-700">{t('recipes.cuisineOpt')}</label>
                            <input
                                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                                placeholder={t('recipes.cuisinePh')}
                                value={cuisine}
                                onChange={(e) => setCuisine(e.target.value)}
                            />
                        </div>
                        <div>
                            <label className="mb-1 block text-sm font-medium text-slate-700">{t('recipes.servings')}</label>
                            <input
                                type="number"
                                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                                placeholder={t('recipes.servingsPhDefault')}
                                value={servings}
                                onChange={(e) => setServings(e.target.value)}
                            />
                        </div>
                    </div>

                    <div>
                        <div className="mb-1 flex items-center justify-between">
                            <label className="text-sm font-medium text-slate-700">{t('recipes.ingredients')}</label>
                            <button
                                type="button"
                                className="flex items-center gap-1 text-sm text-slate-600 hover:text-slate-900"
                                onClick={addRow}
                            >
                                <Plus className="h-4 w-4" /> {t('recipes.addIngredient')}
                            </button>
                        </div>
                        {rows.length === 0 && (
                            <p className="rounded-md border border-dashed border-slate-300 px-3 py-3 text-center text-sm text-slate-400">
                                {t('recipes.ingredientsEmpty')}
                            </p>
                        )}
                        <div className="space-y-2">
                            {rows.map((row, i) => (
                                <IngredientRow
                                    key={row.id}
                                    row={row}
                                    onPick={(ing) => setRowIngredient(i, ing)}
                                    onIngredientChange={(ing, u) => updateRowIngredient(i, ing, u)}
                                    onCreateFood={(p) => createFoodForRow(i, p)}
                                    onField={(f, v) => setRowField(i, f, v)}
                                    onRemove={() => removeRow(i)}
                                />
                            ))}
                        </div>
                    </div>

                    <div>
                        <label className="mb-1 block text-sm font-medium text-slate-700">{t('recipes.instructions')}</label>
                        <textarea
                            rows={4}
                            className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                            placeholder={t('recipes.instructionsPh')}
                            value={instructions}
                            onChange={(e) => setInstructions(e.target.value)}
                        />
                    </div>

                    {error && <p className="text-sm text-red-500">{error}</p>}

                    <button
                        className="w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                        onClick={submit}
                        disabled={submitting}
                    >
                        {submitting ? t('recipes.creating') : t('recipes.createBtn')}
                    </button>
                </div>
            </DialogContent>
        </Dialog>
    )
}

// 一条配料: 未选 → 搜索 / 创建食物; 已选 → 名字 + 数量 + 单位 + 删除
function IngredientRow({ row, onPick, onIngredientChange, onCreateFood, onField, onRemove }) {
    const { t } = useTranslation()
    // 创建食物模式
    if (row.creating) {
        return (
            <div className="rounded-md border border-slate-200 p-3">
                <CreateIngredientForm
                    initialName={row.pendingName}
                    initial={row.prefill}
                    onCreated={(ing) => onPick(ing)}
                    onCancel={() => onField('creating', false)}
                />
            </div>
        )
    }
    // 未选食材: 搜索
    if (!row.ingredient) {
        return (
            <div className="rounded-md border border-slate-200 p-2">
                <div className="mb-1 flex items-center justify-between">
                    <span className="px-1 text-xs text-slate-400">{t('recipes.pickIngredient')}</span>
                    <button type="button" onClick={onRemove} className="text-slate-400 hover:text-slate-600">
                        <X className="h-4 w-4" />
                    </button>
                </div>
                <InlineIngredientSearch
                    onPick={onPick}
                    onCreateNew={(name) => { onField('pendingName', name); onField('creating', true) }}
                />
            </div>
        )
    }
    // 已选: 单位来自 allowed_units(含自定义单位, E1)
    return (
        <div className="rounded-md border border-slate-200 px-3 py-2">
            <div className="flex items-center gap-2">
                <span className="flex-1 truncate text-sm text-slate-800">{localName(row.ingredient.name, row.ingredient.name_i18n)}</span>
                <input
                    type="number"
                    className="w-20 rounded-md border border-slate-300 px-2 py-1 text-sm"
                    placeholder={t('recipes.amount')}
                    value={row.amount}
                    onChange={(e) => onField('amount', e.target.value)}
                />
                <UnitSelect
                    ingredient={row.ingredient}
                    value={row.unit}
                    onChange={(u) => onField('unit', u)}
                    className="py-1"
                />
                <button type="button" onClick={onRemove} className="text-slate-400 hover:text-red-500">
                    <Trash2 className="h-4 w-4" />
                </button>
            </div>
            <UnitHint ingredient={row.ingredient} amount={row.amount} unit={row.unit} />
            <AddUnitButton
                ingredient={row.ingredient}
                onIngredientChange={onIngredientChange}
                onCreateFood={onCreateFood}
            />
        </div>
    )
}

// 内联食材搜索(/ingredients?name= + 分组); 搜不到 → 交给父级切"创建食物"
function InlineIngredientSearch({ onPick, onCreateNew }) {
    const { t } = useTranslation()
    const [query, setQuery] = useState('')
    const debounced = useDebounce(query, 300)
    // fuzzy(D-P6): 结果是拼写容错的相近结果。没输入时不搜
    const { results, fuzzy, loading } = useIngredientSearch(
        { name: debounced, limit: 50 }, { enabled: Boolean(debounced) },
    )

    // 相近结果(拼写容错)也算「没搜到原词」: 照样提供「创建 xxx」
    const noResult = !loading && (results.length === 0 || fuzzy) && debounced

    return (
        <div>
            <div className="relative">
                <Search className="absolute left-2.5 top-2 h-4 w-4 text-slate-400" />
                <input
                    autoFocus
                    className="w-full rounded-md border border-slate-300 py-1.5 pl-8 pr-3 text-sm"
                    placeholder={t('recipes.searchPh')}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                />
            </div>
            {(results.length > 0 || loading || noResult) && (
                <div className="mt-1 max-h-40 space-y-0.5 overflow-y-auto">
                    {loading && <p className="py-2 text-center text-xs text-slate-400">{t('recipes.searching')}</p>}
                    {!loading && fuzzy && (
                        <p className="px-2 py-1 text-xs text-amber-700">{t('recipes.fuzzyHint', { query: debounced })}</p>
                    )}
                    {results.map((ing) => (
                        <button
                            key={ing.id}
                            type="button"
                            className="flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-sm text-slate-800 hover:bg-slate-100"
                            onClick={() => onPick(ing)}
                        >
                            <span>{localName(ing.name, ing.name_i18n)}</span>
                            {ing.visibility === 'private' && (
                                <span className="text-xs text-slate-400">{t('recipes.private')}</span>
                            )}
                        </button>
                    ))}
                    {noResult && (
                        <button
                            type="button"
                            className="flex w-full items-center gap-2 rounded-md border border-dashed border-slate-300 px-2 py-1.5 text-sm text-slate-600 hover:bg-slate-50"
                            onClick={() => onCreateNew(debounced)}
                        >
                            <Plus className="h-4 w-4" />
                            {t('recipes.createNamed', { name: debounced })}
                        </button>
                    )}
                </div>
            )}
        </div>
    )
}
