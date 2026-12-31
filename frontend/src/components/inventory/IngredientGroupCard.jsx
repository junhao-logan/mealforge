// src/components/inventory/IngredientGroupCard.jsx
// A4: 同一储存区的同一食材合并成一张卡片。收起显示汇总; 展开按过期顺序列批次,
// 每批拆成「未预留」+「被哪个计划的哪一餐预留多少」。点餐次行 → 打开餐次明细弹窗。
// I30: 展开显示营养(每基准量的热量 / 蛋白 / 碳水 / 脂肪 + 来源)和现有总热量, 自己建的食材可以改。
// I30 修订 1: 收起只留 名字 + 总量 / 热量 + 过期日; 预留、可用只在真有预留时出现。
// I30 修订 2: 没有笔和垃圾桶, 点批次 / 营养整块弹出修改窗口(删除在批次弹窗里), 右侧小箭头表示可点。
// I31: 展开后最下面「全部删除」, 只删这张卡片(这个储存区)里列出的批次。
// E3(I22): 数量按「常用单位」显示(fmt = makeAmountFmt), 「≈ 规范单位量」在展开后的总热量旁。
import { ChevronDown, ChevronRight } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { NutritionSourceBadge } from '@/components/common/NutritionSourceBadge'
import { Card } from '@/components/ui/card'
import { daysUntil, expiryColor, expiryLabel, fmtExpiry } from '@/lib/expiry'
import { fmtAmount, kcalText, nutritionPerUnit, totalKcal } from '@/lib/inventoryView'
import { mealTitle } from '@/lib/meals'
import { unitLabel } from '@/lib/units'

export function IngredientGroupCard({
    group, name, fmt, shortfall, entriesById, expanded, onToggle,
    freeFirst, onEdit, onOpenMeal, info, onEditNutrition, onDeleteAll, deleting,
}) {
    const { t, i18n } = useTranslation()
    const days = daysUntil(group.earliestExpiry)
    const label = expiryLabel(days)
    const amt = fmt.amt
    // 营养按这种食材的常用单位显示(I33)
    const nutrition = info?.nutrition
    const view = nutrition ? nutritionPerUnit(nutrition, info) : null
    const summary = [
        view && kcalText(view),
        group.earliestExpiry && t('inventory.expiresAt', { date: fmtExpiry(group.earliestExpiry, i18n.language) }),
    ].filter(Boolean).join(' · ')

    return (
        <Card
            className="gap-0 border-0 p-3 shadow-none transition-shadow hover:shadow-md"
            style={{ backgroundColor: expiryColor(days) }}
        >
            {/* 汇总行(点击展开/收起) */}
            <button className="flex w-full items-start gap-1.5 text-left" onClick={onToggle}>
                {expanded
                    ? <ChevronDown className="mt-1 h-4 w-4 shrink-0 text-slate-400" />
                    : <ChevronRight className="mt-1 h-4 w-4 shrink-0 text-slate-400" />}
                <div className="min-w-0 flex-1">
                    <div className="flex items-baseline justify-between gap-3">
                        <span className="min-w-0 break-words font-medium text-slate-900">{name}</span>
                        <span className="shrink-0 font-semibold tabular-nums text-slate-900">{amt(group.total)}</span>
                    </div>
                    {summary && <div className="mt-0.5 text-xs text-slate-500">{summary}</div>}
                    {group.reserved > 0 && (
                        <div className="mt-0.5 text-xs text-slate-500">
                            {t('inventory.reserved', { amount: amt(group.reserved) })}
                            {' · '}{t('inventory.available', { amount: amt(group.free) })}
                        </div>
                    )}
                    {(label || shortfall > 0) && (
                        <div className="mt-1.5 flex flex-wrap gap-1">
                            {label && (
                                <span className={`rounded-full px-2 py-0.5 text-xs font-medium text-white ${label.variant === 'expired' ? 'bg-red-600' : 'bg-amber-500'}`}>
                                    {label.variant === 'expired' ? t('inventory.expired') : t('inventory.expiring')}
                                </span>
                            )}
                            {shortfall > 0 && (
                                <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-medium text-red-700">
                                    {t('inventory.short', { amount: amt(shortfall) })}
                                </span>
                            )}
                        </div>
                    )}
                </div>
            </button>

            {/* 展开: 按过期顺序的批次 */}
            {expanded && (
                <div className="mt-3 space-y-2">
                    {nutrition && (
                        <NutritionRow
                            nutrition={nutrition} view={view} total={group.total}
                            canonical={fmt.canonical(group.total)}
                            onEdit={onEditNutrition}
                        />
                    )}
                    {group.batches.map((b, i) => (
                        <BatchRow
                            key={b.id} batch={b} index={group.batches.length > 1 ? i : null} amt={amt}
                            entriesById={entriesById} freeFirst={freeFirst}
                            onEdit={onEdit} onOpenMeal={onOpenMeal}
                        />
                    ))}
                    <button
                        type="button"
                        className="w-full rounded-lg py-2 text-xs font-medium text-red-600 hover:bg-white/70 disabled:opacity-50"
                        onClick={onDeleteAll}
                        disabled={deleting}
                    >
                        {t('inventory.deleteAll')}
                    </button>
                </div>
            )}
        </Card>
    )
}

// 「每包（136.9 克）」; 食材本来就按个计时只写「每个」
function basisLabel(view, t) {
    if (!view.perUnit) return t('inventory.perBasis', { basis: fmtAmount(view.amount, view.unit) })
    if (view.unit === view.canonical) return t('inventory.perUnit', { unit: unitLabel(view.unit) })
    return t('inventory.perUnitSize', { unit: unitLabel(view.unit), amount: fmtAmount(view.amount, view.canonical) })
}

// 展开后的营养详情(I30)
function NutritionRow({ nutrition, view, total, canonical, onEdit }) {
    const { t } = useTranslation()
    const known = nutrition.calories != null
    const g = (v) => (v != null ? `${Number(Number(v).toFixed(1))} g` : '—')
    const kcal = totalKcal(nutrition, total)
    const tiles = [
        [t('inventory.kcalLabel'), known ? Math.round(view.calories) : '—'],
        [t('units.field.protein'), g(view.protein)],
        [t('units.field.carbs'), g(view.carbs)],
        [t('units.field.fat'), g(view.fat)],
    ]
    // 自己的食材: 整块是按钮; 内置食材不能改, 只展示
    const Box = nutrition.editable ? 'button' : 'div'
    const boxProps = nutrition.editable
        ? { type: 'button', onClick: onEdit, title: t('inventory.editNutrition') }
        : {}
    return (
        <Box
            {...boxProps}
            className={`block w-full rounded-lg bg-white/70 p-3 text-left ${nutrition.editable ? 'hover:bg-white' : ''}`}
        >
            <div className="flex items-center justify-between gap-2 text-xs text-slate-500">
                <span className="flex items-center gap-1.5">
                    {known
                        ? basisLabel(view, t)
                        : t('inventory.nutritionUnknown')}
                    <NutritionSourceBadge source={nutrition.source} />
                </span>
                {nutrition.editable && <ChevronRight className="h-4 w-4 shrink-0 text-slate-400" />}
            </div>
            {known && (
                <div className="mt-2 grid grid-cols-4 gap-1 text-center">
                    {tiles.map(([labelText, value]) => (
                        <div key={labelText}>
                            <div className="text-sm font-semibold tabular-nums text-slate-900">{value}</div>
                            <div className="text-[11px] text-slate-500">{labelText}</div>
                        </div>
                    ))}
                </div>
            )}
            {kcal != null && (
                <div className="mt-2 border-t border-slate-900/5 pt-2 text-xs text-slate-500">
                    {canonical
                        ? t('inventory.stockKcalWith', { amount: canonical, kcal })
                        : t('inventory.stockKcal', { kcal })}
                </div>
            )}
        </Box>
    )
}

function BatchRow({ batch, index, amt, entriesById, freeFirst, onEdit, onOpenMeal }) {
    const { t, i18n } = useTranslation()
    const bDays = daysUntil(batch.expires_at)
    const bLabel = expiryLabel(bDays)

    // 没有任何预留时, 「未预留」就是整批的量, 不重复显示
    const freeLine = batch.free > 0 && batch.allocations.length > 0 ? (
        <div key="free" className="rounded bg-white/60 px-2 py-1 text-xs text-slate-600">
            {t('inventory.unreserved', { amount: amt(batch.free) })}
        </div>
    ) : null
    const allocLines = batch.allocations.map((a, i) => (
        <AllocationLine
            key={`${a.entry_id}-${i}`} alloc={a} amt={amt}
            entry={entriesById[a.entry_id]} ingredientId={batch.ingredient_id}
            onOpenMeal={onOpenMeal}
        />
    ))
    const lines = freeFirst ? [freeLine, ...allocLines] : [...allocLines, freeLine]

    return (
        <div className={`overflow-hidden rounded-lg bg-white/70 ${batch.quantity <= 0 ? 'opacity-50' : ''}`}>
            <button
                type="button"
                className="flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left hover:bg-white"
                onClick={() => onEdit(batch)}
                title={t('inventory.edit')}
            >
                <div className="text-xs font-medium text-slate-800">
                    {index != null && (
                        <span className="mr-1.5 inline-flex h-4 w-4 items-center justify-center rounded-full bg-slate-800 text-[10px] text-white">
                            {index + 1}
                        </span>
                    )}
                    {batch.expires_at
                        ? t('inventory.expiresAt', { date: fmtExpiry(batch.expires_at, i18n.language) })
                        : t('inventory.noExpiry')}
                    {' · '}{amt(batch.quantity)}
                    {bLabel && (
                        <span className={`ml-1 rounded px-1 text-[10px] text-white ${bLabel.variant === 'expired' ? 'bg-red-600' : 'bg-amber-500'}`}>
                            {bLabel.variant === 'expired' ? t('inventory.expired') : t('inventory.expiring')}
                        </span>
                    )}
                </div>
                <ChevronRight className="h-4 w-4 shrink-0 text-slate-400" />
            </button>
            {lines.some(Boolean) && <div className="space-y-1 px-3 pb-2">{lines}</div>}
        </div>
    )
}

function AllocationLine({ alloc, amt, entry, ingredientId, onOpenMeal }) {
    const { t } = useTranslation()
    if (!entry) return null
    // 这顿饭的这种食材跨了几批
    const line = entry.lines.find((l) => l.ingredient_id === ingredientId)
    const span = line ? line.allocations.length : 1
    return (
        <button
            className="flex w-full flex-wrap items-center gap-1 rounded bg-white/80 px-2 py-1 text-left text-xs text-slate-700 hover:bg-white"
            onClick={() => onOpenMeal(entry.entry_id)}
            title={t('inventory.viewMeal')}
        >
            <span className="font-medium">{amt(alloc.amount)}</span>
            <span>→ {mealTitle(entry, t)}</span>
            {alloc.manual && (
                <span className="rounded bg-sky-100 px-1 text-[10px] font-medium text-sky-700">{t('inventory.manualBadge')}</span>
            )}
            {span > 1 && (
                <span className="rounded bg-violet-100 px-1 text-[10px] font-medium text-violet-700">{t('inventory.spansBatches', { count: span })}</span>
            )}
        </button>
    )
}
