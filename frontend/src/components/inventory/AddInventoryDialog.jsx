// src/components/inventory/AddInventoryDialog.jsx
// 三步式加库存:
//   视图1 选食材(tab: 全部食物 / 我的食物; 排序: 最近添加 / 字母; 搜不到可创建)
//   视图2 创建食物(选单位 + 每单位营养, A2)
//   视图3 填详情(数量 + 单位[按 allowed_units] + 过期日 + 储存区域)→ POST /inventory
import { Plus, Search } from 'lucide-react'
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
import { ZONED_KEYS, zoneOptions } from '@/lib/inventoryView'
import { unitLabel, unitsOf } from '@/lib/units'
import { localName } from '@/lib/localName'
import { NutritionSourceBadge } from '@/components/common/NutritionSourceBadge'

// 储存区: value 存后端, labelKey 显示(常温 / 冷藏 / 冷冻, 无「未指定」)
const ZONES = zoneOptions(ZONED_KEYS)

// 数字去掉多余小数(220.0 → 220, 1.00 → 1)
function fmtNum(v) {
    if (v === null || v === undefined) return ''
    return String(Number(Number(v).toFixed(2)))   // 最多两位小数、去掉多余的 0(与 fmtAmount 一致)
}

export function AddInventoryDialog({ onAdded }) {
    const { t } = useTranslation()
    const [open, setOpen] = useState(false)
    const [step, setStep] = useState('select')     // 'select' | 'create' | 'detail'
    const [chosen, setChosen] = useState(null)
    const [pendingName, setPendingName] = useState('')
    const [prefill, setPrefill] = useState(null)   // 「建成新食物」带过去的单位 + 营养(E1)

    function close() {
        setOpen(false)
        setTimeout(() => { setStep('select'); setChosen(null); setPendingName(''); setPrefill(null) }, 200)
    }

    const title = step === 'select' ? t('inventory.selectFood')
        : step === 'create' ? t('ingredient.createFood') : t('inventory.addDetail')

    return (
        <Dialog open={open} onOpenChange={(o) => (o ? setOpen(true) : close())}>
            {/* Base UI 的 Trigger 本身渲染成原生 <button>: 样式直接写在上面, 不再包一层 span(旧的 asChild 写法在 Base UI 里无效) */}
            <DialogTrigger className="inline-flex cursor-pointer rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800">
                {t('inventory.addStock')}
            </DialogTrigger>
            <DialogContent>
                <DialogHeader>
                    <DialogTitle>{title}</DialogTitle>
                </DialogHeader>

                {step === 'select' && (
                    <SelectIngredientView
                        onPick={(ing) => { setChosen(ing); setStep('detail') }}
                        onCreateNew={(name) => { setPendingName(name); setPrefill(null); setStep('create') }}
                    />
                )}
                {step === 'create' && (
                    <CreateIngredientForm
                        initialName={pendingName}
                        initial={prefill}
                        onCreated={(ing) => { setChosen(ing); setStep('detail') }}
                        onCancel={() => setStep('select')}
                    />
                )}
                {step === 'detail' && (
                    <FillDetailView
                        ingredient={chosen}
                        onBack={() => setStep('select')}
                        onDone={() => { close(); onAdded?.() }}
                        onCreateFood={(p) => { setPendingName(''); setPrefill(p); setStep('create') }}
                    />
                )}
            </DialogContent>
        </Dialog>
    )
}

// ── 视图1: 选食材(tab + 排序 + 搜索 + 创建) ──
function SelectIngredientView({ onPick, onCreateNew }) {
    const { t, i18n } = useTranslation()
    const lang = i18n.language || 'en'
    const [tab, setTab] = useState('all')          // 'all'(全部食物) | 'mine'(我的食物)
    const [sort, setSort] = useState('recent')     // 'recent'(最近使用, I20) | 'name'(字母)
    const [query, setQuery] = useState('')
    const debounced = useDebounce(query, 300)
    // 参数: 全部 / 我的, 最近 / 字母序(I18N-3: 按界面语言的译名排), 有输入才带 name
    const params = { limit: 50, sort }
    if (tab === 'mine') params.scope = 'mine'
    if (debounced) params.name = debounced
    if (sort === 'name') params.lang = lang
    const { results, fuzzy, loading } = useIngredientSearch(params)   // fuzzy: D-P6 拼写容错的相近结果

    const noResult = !loading && results.length === 0 && debounced

    return (
        <div className="space-y-3">
            {/* tab */}
            <div className="flex gap-1 border-b border-slate-200">
                <TabBtn active={tab === 'all'} onClick={() => setTab('all')}>{t('inventory.tabAll')}</TabBtn>
                <TabBtn active={tab === 'mine'} onClick={() => setTab('mine')}>{t('inventory.tabMine')}</TabBtn>
            </div>

            {/* 搜索 + 排序 */}
            <div className="relative">
                <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                    autoFocus
                    className="w-full rounded-md border border-slate-300 py-2 pl-9 pr-3 text-sm"
                    placeholder={t('recipes.searchPh')}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                />
            </div>
            <div className="flex items-center gap-2 text-xs">
                <span className="text-slate-400">{t('inventory.sort')}</span>
                <SortBtn active={sort === 'recent'} onClick={() => setSort('recent')}>{t('inventory.sortRecent')}</SortBtn>
                <SortBtn active={sort === 'name'} onClick={() => setSort('name')}>{t('inventory.sortName')}</SortBtn>
            </div>

            {/* 常驻: 创建新食物(始终在最上, 不必先搜不到) */}
            <button
                className="flex w-full items-center gap-2 rounded-md border border-dashed border-slate-300 px-3 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
                onClick={() => onCreateNew(query.trim())}
            >
                <Plus className="h-4 w-4" /> {t('inventory.createNewFood')}
            </button>

            {/* 结果列表 */}
            <div className="max-h-72 space-y-1 overflow-y-auto">
                {loading && <p className="py-4 text-center text-sm text-slate-400">{t('common.loading')}</p>}
                {!loading && fuzzy && (
                    <p className="px-3 py-1 text-xs text-amber-700">{t('recipes.fuzzyHint', { query: debounced })}</p>
                )}

                {!loading && results.map((ing) => (
                    <button
                        key={ing.id}
                        className="flex w-full items-center justify-between rounded-md px-3 py-2 text-left hover:bg-slate-100"
                        onClick={() => onPick(ing)}
                    >
                        <div>
                            <div className="flex items-center gap-1.5 text-sm text-slate-800">
                                {localName(ing.name, ing.name_i18n)}
                                {ing.visibility === 'private' && (
                                    <span className="text-xs text-slate-400">{t('recipes.private')}</span>
                                )}
                                <NutritionSourceBadge source={ing.nutrition_source} />
                            </div>
                            {ing.per_100g_calories !== null && ing.per_100g_calories !== undefined && (
                                <div className="mt-0.5 text-xs text-slate-400">
                                    {t('inventory.nutritionPreview', {
                                        cal: fmtNum(ing.per_100g_calories),
                                        basis: fmtNum(ing.nutrition_basis_amount),
                                        unit: unitLabel(ing.nutrition_basis_unit),
                                    })}
                                </div>
                            )}
                        </div>
                        <Plus className="h-4 w-4 shrink-0 text-slate-400" />
                    </button>
                ))}

                {noResult && (
                    <p className="py-4 text-center text-sm text-slate-400">
                        {t('inventory.noSearchHint', { query: debounced })}
                    </p>
                )}

                {!loading && results.length === 0 && !debounced && (
                    <p className="py-6 text-center text-sm text-slate-400">
                        {tab === 'mine' ? t('inventory.emptyMine') : t('inventory.emptyAll')}
                    </p>
                )}
            </div>
        </div>
    )
}

function TabBtn({ active, onClick, children }) {
    return (
        <button
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium transition-colors ${active
                ? 'border-slate-900 text-slate-900'
                : 'border-transparent text-slate-500 hover:text-slate-700'
                }`}
            onClick={onClick}
        >
            {children}
        </button>
    )
}

function SortBtn({ active, onClick, children }) {
    return (
        <button
            className={`rounded-full px-2.5 py-1 ${active
                ? 'bg-slate-900 text-white'
                : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
            onClick={onClick}
        >
            {children}
        </button>
    )
}

// ── 视图3: 填详情 ──
function FillDetailView({ ingredient: initialIngredient, onBack, onDone, onCreateFood }) {
    const { t } = useTranslation()
    const { call } = useApi()
    // 加 / 删单位后用后端返回的新食材(E1)
    const [ingredient, setIngredient] = useState(initialIngredient)
    const [amount, setAmount] = useState('')
    const [unit, setUnit] = useState(unitsOf(initialIngredient)[0])

    function changeIngredient(updated, newUnit) {
        setIngredient(updated)
        const units = unitsOf(updated)
        if (newUnit && units.includes(newUnit)) setUnit(newUnit)
        else if (!units.includes(unit)) setUnit(units[0])   // 删掉的正是当前单位
    }
    const [expiresAt, setExpiresAt] = useState('')
    const [location, setLocation] = useState('fridge')
    const [submitting, setSubmitting] = useState(false)
    const [error, setError] = useState(null)

    async function submit() {
        if (!amount || Number(amount) <= 0) { setError(t('inventory.errAmount')); return }
        try {
            setSubmitting(true)
            setError(null)
            await call(api.post, '/inventory', {
                body: {
                    ingredient_id: ingredient.id,
                    input_amount: Number(amount),
                    input_unit: unit,
                    expires_at: expiresAt || null,
                    location,
                },
            })
            onDone()
        } catch (e) {
            setError(e.message || t('inventory.errAdd'))
        } finally {
            setSubmitting(false)
        }
    }

    return (
        <div className="space-y-4">
            <button
                className="flex items-center gap-2 text-sm font-medium text-slate-900"
                onClick={onBack}
            >
                ← {localName(ingredient.name, ingredient.name_i18n)}
            </button>

            <div>
                <label className="mb-1 block text-sm font-medium text-slate-700">{t('inventory.quantity')}</label>
                <div className="flex items-center gap-2">
                    <input
                        type="number" autoFocus
                        className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                        placeholder={t('inventory.quantityPh')}
                        value={amount}
                        onChange={(e) => setAmount(e.target.value)}
                    />
                    <UnitSelect ingredient={ingredient} value={unit} onChange={setUnit} className="py-2" />
                </div>
                <UnitHint ingredient={ingredient} amount={amount} unit={unit} />
                <AddUnitButton
                    ingredient={ingredient}
                    onIngredientChange={changeIngredient}
                    onCreateFood={onCreateFood}
                />
            </div>

            <div>
                <label className="mb-1 block text-sm font-medium text-slate-700">{t('inventory.expiryOptional')}</label>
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
                onClick={submit}
                disabled={submitting}
            >
                {submitting ? t('inventory.adding') : t('inventory.confirmAdd')}
            </button>
        </div>
    )
}
