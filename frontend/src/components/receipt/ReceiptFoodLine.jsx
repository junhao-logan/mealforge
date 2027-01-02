// src/components/receipt/ReceiptFoodLine.jsx —— 确认页上的一个食物行(I27)
//
// 小票原文 + 金额; 下面是食材选择(候选 / 新食物 / 搜索 / 不加入)。深色的那个 = 会入库的,
// 再点一下深色的退回点之前; 「不加入」折叠成一行, 可撤销(Logan 2026-12-28, 原来的勾选框去掉了)。
// 要入库的行才显示数量、单位、储存区、过期日。
// 没把握的行(low / none)默认不入库、黄边标出, 用户选了食材才入库。
import { Ban, Pencil, Plus, Search, Tag, Undo2, X } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { UnitSelect } from '@/components/ingredients/UnitPicker'
import { useIngredientSearch, useProductSearch } from '@/hooks/useApiQuery'
import { useDebounce } from '@/hooks/useDebounce'
import { draftKcalText, fmtAmount, ZONED_KEYS, zoneOptions } from '@/lib/inventoryView'
import { localName } from '@/lib/localName'
import {
    chosenIngredient, fmtMoney, isConfident, localNameOf, NEW, nutritionEdited, nutritionForm, packageUnitOf, per100From,
    skipLine, undoChoice,
    unitsFor, unskipLine, withChoice, withFoodEdit, withNewFoodUnit, withProduct,
} from '@/lib/receiptDraft'
import { unitLabel } from '@/lib/units'

const ZONES = zoneOptions(ZONED_KEYS)

export function ReceiptFoodLine({ line, onChange, currency, error }) {
    const { t, i18n } = useTranslation()
    const [searching, setSearching] = useState(false)
    const [editing, setEditing] = useState(false)
    const { raw } = line
    const confident = isConfident(raw)
    const ingredient = chosenIngredient(line)

    // 候选 + 搜索选中的(不在候选里时排最后)
    const options = [...(raw.candidates || [])]
    if (line.picked && !options.some((c) => c.id === line.picked.id)) options.push(line.picked)

    const set = (patch) => onChange({ ...line, ...patch })
    const choose = (choice, extra) => { onChange(withChoice(line, choice, extra)); setSearching(false); setEditing(false) }
    // 深色 = 会入库的那个; 再点一下深色的 = 退回点之前(Logan 2026-12-28)
    const isOn = (choice) => line.checked && line.choice === choice
    const toggle = (choice, extra) => (isOn(choice) ? onChange(undoChoice(line)) : choose(choice, extra))

    // 估算标签: 值还是草稿给的才显示(用户改过就不是估算了)
    const amountEstimated = raw.amount_estimated && raw.amount != null && line.amount === String(Number(raw.amount))
    const expiryEstimated = raw.expires_estimated && raw.expires_at && line.expiresAt === raw.expires_at
    // AI 认出来的名字: 没选上食材时帮用户判断是什么
    const aiName = raw.names?.[i18n.language] || raw.names?.[i18n.language?.split('-')[0]] || raw.names?.en
    // 品牌商品(I28): 新食物草稿带 fdc_id = USDA 品牌库对上的商品, 显示「品牌：X · 567 克」
    const branded = Boolean(line.newIngredient?.fdc_id)
    const newName = line.newIngredient
        ? localName(line.newIngredient.name, line.newIngredient.names)
        : ''

    // 新食物的营养从哪来: 扫描时已在 USDA 通用库查过; 没对上就是 AI 估算。
    // 用户自己在搜索框新建的名字还没查过, 不显示
    const ni = line.newIngredient
    let nutritionHint = null
    if (isOn(NEW) && !branded && ni && 'per100g' in ni) {
        // 按包 / 盒 / 瓶入库就显示每包的, 按重量就每 100 g(I33)
        const kcal = draftKcalText(ni.per100g, packageUnitOf(line), ni.package_grams, line.unit)
        if (ni.manual_nutrition) nutritionHint = t('receipt.nutritionManual', { kcal })
        else if (ni.usda_description) nutritionHint = t('receipt.nutritionUsda', { name: ni.usda_description, kcal })
        else if (kcal != null) nutritionHint = t('receipt.nutritionAi', { kcal })
        else nutritionHint = t('receipt.nutritionNone')
    }

    const border = error ? 'border-red-300' : !line.checked ? 'border-amber-300 bg-amber-50/40' : 'border-slate-200'

    // 「不加入」的行折叠成一行, 可以撤销(Logan 2026-12-28)
    if (line.skipped) {
        return (
            <div className="flex items-center gap-2 rounded-lg border border-dashed border-slate-200 bg-slate-50 px-3 py-2">
                <span className="min-w-0 flex-1 truncate font-mono text-xs text-slate-400 line-through">{raw.raw_text}</span>
                <span className="shrink-0 text-xs text-slate-400">{t('receipt.skipped')}</span>
                <button
                    type="button"
                    className="inline-flex shrink-0 items-center gap-1 rounded-full border border-slate-300 bg-white px-2.5 py-1 text-xs text-slate-700"
                    onClick={() => onChange(unskipLine(line))}
                >
                    <Undo2 className="h-3 w-3" /> {t('receipt.undo')}
                </button>
            </div>
        )
    }

    return (
        <div className={`rounded-lg border bg-white p-3 ${border}`}>
            <div className="flex items-baseline justify-between gap-2">
                <span className="truncate font-mono text-xs text-slate-500">{raw.raw_text}</span>
                <span className="shrink-0 text-sm font-medium text-slate-800">
                    {fmtMoney(raw.total_price, currency, i18n.language)}
                </span>
            </div>
            {!line.checked && raw.vague && (
                <div className="mt-0.5 text-xs text-amber-700">
                    {t('receipt.vague', { name: [raw.brand, aiName].filter(Boolean).join(' ') })}
                </div>
            )}
            {!line.checked && !raw.vague && (
                <div className="mt-0.5 text-xs text-amber-700">
                    {aiName && !confident ? t('receipt.aiThinks', { name: aiName }) + ' · ' : ''}{t('receipt.pickToAdd')}
                </div>
            )}

            {/* 选食材 */}
            <div className="mt-2 flex flex-wrap gap-1.5">
                {options.map((c) => (
                    <Chip key={c.id} active={isOn(c.id)} onClick={() => toggle(c.id, { picked: line.picked })}>
                        {localName(c.name, c.name_i18n)}
                    </Chip>
                ))}
                {line.newIngredient && (
                    <Chip active={isOn(NEW)} onClick={() => toggle(NEW)}>
                        {branded ? <Tag className="h-3 w-3" /> : <Plus className="h-3 w-3" />}
                        {branded
                            ? t('receipt.brandedFood', { name: newName })
                            : t('receipt.newFood', { name: newName })}
                        {branded && line.newIngredient.package_grams && (
                            <span className="opacity-70">· {line.newIngredient.package_estimated ? '≈' : ''}{fmtAmount(line.newIngredient.package_grams, 'g')}</span>
                        )}
                    </Chip>
                )}
                {isOn(NEW) && (
                    <Chip active={editing} onClick={() => { setSearching(false); setEditing((v) => !v) }}>
                        {editing ? <X className="h-3 w-3" /> : <Pencil className="h-3 w-3" />}
                        {t('receipt.editFood')}
                    </Chip>
                )}
                <Chip active={searching} onClick={() => { setEditing(false); setSearching((v) => !v) }}>
                    {searching ? <X className="h-3 w-3" /> : <Search className="h-3 w-3" />}
                    {t('receipt.search')}
                </Chip>
                <button
                    type="button"
                    className="ml-auto inline-flex items-center gap-1 rounded-full px-2 py-1 text-xs text-slate-500 hover:bg-slate-100"
                    onClick={() => { setSearching(false); setEditing(false); onChange(skipLine(line)) }}
                >
                    <Ban className="h-3 w-3" /> {t('receipt.skip')}
                </button>
            </div>

            {branded && isOn(NEW) && (
                <p className="mt-1 text-[11px] text-slate-400">
                    {line.newIngredient.package_grams
                        ? t(line.newIngredient.package_estimated ? 'receipt.brandedHintBoxEst' : 'receipt.brandedHintBox', {
                            unit: unitLabel(packageUnitOf(line)),
                            amount: fmtAmount(line.newIngredient.package_grams, 'g'),
                        })
                        : t('receipt.brandedHint')}
                </p>
            )}

            {nutritionHint && <p className="mt-1 text-[11px] text-slate-400">{nutritionHint}</p>}
            {!branded && isOn(NEW) && packageUnitOf(line) && (
                <p className="mt-1 text-[11px] text-slate-400">
                    {t(line.newIngredient.package_estimated ? 'receipt.packHintEst' : 'receipt.packHint', {
                        unit: unitLabel(packageUnitOf(line)),
                        amount: fmtAmount(line.newIngredient.package_grams, 'g'),
                    })}
                </p>
            )}

            {editing && isOn(NEW) && (
                <FoodEditPanel
                    line={line}
                    onSave={(next) => { onChange(next); setEditing(false) }}
                    onCancel={() => setEditing(false)}
                />
            )}

            {searching && (
                <SearchPanel
                    initial={raw.vague ? '' : aiName || ''}
                    english={raw.names?.en}
                    brand={raw.brand || ''}
                    onPickProduct={(p) => { onChange(withProduct(line, p)); setSearching(false) }}
                    onPick={(ing) => choose(ing.id, { picked: ing })}
                    onCreate={(name) => choose(NEW, { newIngredient: { name, names: {} }, autoIngredient: null, foodForm: null })}
                />
            )}

            {/* 入库详情: 勾上才显示 */}
            {line.checked && (
                <div className="mt-3 space-y-2">
                    <div className="flex items-center gap-2">
                        <input
                            type="number" inputMode="decimal" min="0"
                            aria-label={t('inventory.quantity')}
                            className="w-24 rounded-md border border-slate-300 px-2 py-1.5 text-sm"
                            placeholder={t('inventory.quantity')}
                            value={line.amount}
                            onChange={(e) => set({ amount: e.target.value })}
                        />
                        {ingredient ? (
                            <UnitSelect ingredient={ingredient} value={line.unit} onChange={(u) => set({ unit: u })} className="py-1.5" />
                        ) : (
                            <select
                                className="rounded-md border border-slate-300 px-2 py-1.5 text-sm"
                                value={line.unit}
                                onChange={(e) => onChange(withNewFoodUnit(line, e.target.value))}
                            >
                                {unitsFor(line).map((u) => <option key={u} value={u}>{unitLabel(u)}</option>)}
                            </select>
                        )}
                        {amountEstimated && <EstTag />}
                    </div>
                    {/* 储存区窄、日期占剩下的宽度: 手机上日期要完整显示 */}
                    <div className="flex items-center gap-2">
                        <select
                            aria-label={t('inventory.storageZone')}
                            className="w-24 shrink-0 rounded-md border border-slate-300 px-2 py-1.5 text-sm"
                            value={line.location}
                            onChange={(e) => set({ location: e.target.value })}
                        >
                            {ZONES.map((z) => <option key={z.value} value={z.value}>{t(z.labelKey)}</option>)}
                        </select>
                        <input
                            type="date"
                            aria-label={t('inventory.expiryOptional')}
                            className="min-w-0 flex-1 rounded-md border border-slate-300 px-2 py-1.5 text-sm"
                            value={line.expiresAt}
                            onChange={(e) => set({ expiresAt: e.target.value })}
                        />
                        {expiryEstimated && <EstTag />}
                    </div>
                </div>
            )}

            {error && <p className="mt-2 text-xs text-red-600">{t(error)}</p>}
        </div>
    )
}

function Chip({ active, onClick, children }) {
    return (
        <button
            type="button"
            onClick={onClick}
            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs ${active
                ? 'border-slate-900 bg-slate-900 text-white'
                : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'}`}
        >
            {children}
        </button>
    )
}

function EstTag() {
    const { t } = useTranslation()
    return <span className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500">{t('receipt.estimated')}</span>
}

// 行内编辑新食物(I29): 改名字 + 营养。营养预先填好现在的, 改成包装上「每份」的也行,
// 份量和显示用的不一样时, 下面实时显示换算结果
function FoodEditPanel({ line, onSave, onCancel }) {
    const { t, i18n } = useTranslation()
    const lang = i18n.language?.split('-')[0] || 'en'
    const [base] = useState(() => nutritionForm(line))
    const [form, setForm] = useState(() => ({
        ...(line.foodForm || base),
        name: localNameOf(line.newIngredient, lang),
        pack: line.newIngredient.package_grams ? String(Number(line.newIngredient.package_grams)) : '',
    }))
    const [error, setError] = useState(null)
    const put = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setError(null) }
    const { per100g } = per100From(form)
    const shownGrams = Number(line.unit === packageUnitOf(line) ? form.pack : 100)
    const converted = per100g && nutritionEdited(form, base) && Number(form.serving) !== shownGrams

    function save() {
        const res = withFoodEdit(line, form, lang, base)
        if (res.error) setError(res.error)
        else onSave(res.line)
    }

    const field = (k, label) => (
        <label className="block text-xs text-slate-500">
            {label}
            <input
                type="number" inputMode="decimal" min="0" placeholder="—"
                className="mt-0.5 w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900"
                value={form[k]}
                onChange={put(k)}
            />
        </label>
    )
    return (
        <div className="mt-2 space-y-2 rounded-md border border-slate-200 bg-slate-50 p-3">
            <label className="block text-xs text-slate-500">
                {t('ingredient.name')}
                <input
                    maxLength={200}
                    className="mt-0.5 w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm text-slate-900"
                    value={form.name}
                    onChange={put('name')}
                />
            </label>
            {packageUnitOf(line) && field('pack', t(
                packageUnitOf(line) === '瓶' ? 'receipt.packSizeMl' : 'receipt.packSizeG',
                { unit: unitLabel(packageUnitOf(line)) },
            ))}
            {field('serving', t('receipt.serving'))}
            <div className="grid grid-cols-2 gap-2">
                {field('calories', t('ingredient.calories'))}
                {field('protein', t('ingredient.protein'))}
                {field('carbs', t('ingredient.carbs'))}
                {field('fat', t('ingredient.fat'))}
            </div>
            {converted && <p className="text-xs text-slate-500">{t('receipt.per100Preview', { kcal: draftKcalText(per100g, packageUnitOf(line), form.pack, line.unit) })}</p>}
            {error && <p className="text-xs text-red-600">{t(error)}</p>}
            <div className="flex justify-end gap-2">
                <button type="button" className="rounded-md px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100" onClick={onCancel}>
                    {t('common.cancel')}
                </button>
                <button type="button" className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white" onClick={save}>
                    {t('common.save')}
                </button>
            </div>
        </div>
    )
}

// 行内搜索: 我的食材 + 包装商品(I32, 选中即带营养和包装大小), 或用输入的名字建成新食物
function SearchPanel({ initial, english, brand, onPick, onPickProduct, onCreate }) {
    const { t } = useTranslation()
    const [query, setQuery] = useState(initial)
    const debounced = useDebounce(query.trim(), 300)
    const { results, loading } = useIngredientSearch(
        { limit: 8, name: debounced },
        { enabled: debounced.length > 0 },
    )
    // 商品库是英文的: 没改过搜索词就直接用识别出来的英文名, 省一次翻译
    const typed = useDebounce(query.trim(), 600)
    const { products, loading: loadingProducts, failed } = useProductSearch(
        typed && typed === initial && english ? english : typed, brand,
    )
    return (
        <div className="mt-2 space-y-1 rounded-md border border-slate-200 bg-slate-50 p-2">
            <input
                autoFocus
                className="w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm"
                placeholder={brand ? t('receipt.searchBrandPh', { brand }) : t('recipes.searchPh')}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
            />
            {results.length > 0 && <SectionTitle>{t('receipt.myFoods')}</SectionTitle>}
            {!loading && results.map((ing) => (
                <button
                    key={ing.id}
                    type="button"
                    className="block w-full rounded px-2 py-1.5 text-left text-sm text-slate-800 hover:bg-white"
                    onClick={() => onPick(ing)}
                >
                    {localName(ing.name, ing.name_i18n)}
                </button>
            ))}
            {typed.length > 1 && <SectionTitle>{t('receipt.products')}</SectionTitle>}
            {typed.length > 1 && loadingProducts && <p className="px-2 py-1 text-xs text-slate-400">{t('receipt.searchingProducts')}</p>}
            {typed.length > 1 && !loadingProducts && products.length === 0 && (
                <p className="px-2 py-1 text-xs text-slate-400">{t(failed ? 'receipt.productsFailed' : 'receipt.noProducts')}</p>
            )}
            {!loadingProducts && products.map((p, i) => (
                <button
                    key={`${p.fdc_id || p.name}-${i}`}
                    type="button"
                    className="block w-full rounded px-2 py-1.5 text-left hover:bg-white"
                    onClick={() => onPickProduct(p)}
                >
                    <span className="block text-sm text-slate-800">{localName(p.name, p.names)}</span>
                    <span className="block text-xs text-slate-500">
                        {[
                            p.usda_description && t('receipt.genericFood'),
                            p.package_grams && fmtAmount(p.package_grams, 'g'),
                            draftKcalText(p.per100g, p.package_unit, p.package_grams) || t('receipt.nutritionNone'),
                        ].filter(Boolean).join(' · ')}
                    </span>
                </button>
            ))}
            {query.trim() && (
                <button
                    type="button"
                    className="flex w-full items-center gap-1 rounded px-2 py-1.5 text-left text-sm text-slate-600 hover:bg-white"
                    onClick={() => onCreate(query.trim())}
                >
                    <Plus className="h-3.5 w-3.5" /> {t('receipt.newFood', { name: query.trim() })}
                </button>
            )}
        </div>
    )
}

function SectionTitle({ children }) {
    return <p className="px-2 pt-1.5 text-[11px] font-medium text-slate-400">{children}</p>
}
