// src/pages/InventoryPage.jsx —— 库存页(A4)
// 三区展示; 同一区的同一食材合并成一张卡片, 可展开看各批次被哪些餐次预留。
// 预留来自 GET /inventory/reservations(读时模拟 FEFO + 手选, 不落库)。
import { ArrowUpDown } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigate } from 'react-router'

import { AddInventoryDialog } from '@/components/inventory/AddInventoryDialog'
import { EditInventoryDialog } from '@/components/inventory/EditInventoryDialog'
import { IngredientGroupCard } from '@/components/inventory/IngredientGroupCard'
import { MealReservationDialog } from '@/components/inventory/MealReservationDialog'
import { NutritionEditDialog } from '@/components/inventory/NutritionEditDialog'
import { ReceiptFilePicker } from '@/components/receipt/ReceiptFilePicker'
import { useApi } from '@/hooks/useApi'
import { useApiQuery } from '@/hooks/useApiQuery'
import { api } from '@/lib/api'
import { daysUntil, sortKey } from '@/lib/expiry'
import { groupInventory, makeAmountFmt, ZONE_LABEL_KEYS, ZONED_KEYS } from '@/lib/inventoryView'
import { localName } from '@/lib/localName'
import { setPendingFile } from '@/lib/receiptDraft'

// 区域: key 用于过滤, labelKey 用于 i18n 显示(键和文案来自 inventoryView, F6); 顶边颜色只属于本页
const ZONE_ACCENTS = {
    pantry: 'border-t-amber-400',
    fridge: 'border-t-sky-400',
    freezer: 'border-t-indigo-400',
    unzoned: 'border-t-slate-300',
}
const zoneCard = (key) => ({ key, labelKey: ZONE_LABEL_KEYS[key], accent: ZONE_ACCENTS[key] })
const ZONES = ZONED_KEYS.map(zoneCard)
// 未指定区(灰): location 不在三区(含 null)。采购回流未分区的落这里。
const UNZONED_ZONE = zoneCard('unzoned')

// 「未预留」排前/排后: 每个浏览器自己记住(纯显示偏好)
const SORT_KEY = 'mf_inv_free_first'
function readFreeFirst() {
    try { return localStorage.getItem(SORT_KEY) !== '0' } catch { return true }
}

// 空列表用同一个引用, 否则每次渲染都是新数组, useMemo 失效
const EMPTY = []

export function InventoryPage() {
    const { t } = useTranslation()
    const { call } = useApi()
    const [editItem, setEditItem] = useState(null)
    const [mealId, setMealId] = useState(null)
    const [nutritionId, setNutritionId] = useState(null)      // 正在改营养的食材(I30)
    const [expanded, setExpanded] = useState(() => new Set())
    const [freeFirst, setFreeFirst] = useState(readFreeFirst)
    const [deletingKey, setDeletingKey] = useState(null)      // 正在「全部删除」的卡片(I31)
    const navigate = useNavigate()
    // 扫小票入库后回到这里: 提示入库了几项(I27)
    const receiptAdded = useLocation().state?.receiptAdded

    function scanReceipt(file) {
        setPendingFile(file)
        navigate('/inventory/receipt')
    }

    // 库存批次 + 预留视图, 各自缓存(D-F9)。加/删/改/手选后由 useApi 统一让缓存失效, 自动重拉
    const invQ = useApiQuery('/inventory')
    const resQ = useApiQuery('/inventory/reservations')
    const items = invQ.data || EMPTY
    const res = resQ.data ?? null
    const loading = invQ.isPending || resQ.isPending
    const error = [invQ, resQ].find((q) => q.error && !q.data)?.error

    const groups = useMemo(() => groupInventory(items, res), [items, res])
    const entriesById = useMemo(
        () => Object.fromEntries((res?.entries || []).map((e) => [e.entry_id, e])),
        [res],
    )
    const shortByIng = useMemo(
        () => Object.fromEntries((res?.shortfalls || []).map((s) => [s.ingredient_id, Number(s.amount)])),
        [res],
    )
    const ingInfo = (id) => res?.ingredients?.[id] || {}
    // E3(I22): 每个食材的数量格式化(按最近一次入库用的单位显示)
    const fmtById = useMemo(
        () => Object.fromEntries(Object.entries(res?.ingredients || {}).map(([id, b]) => [id, makeAmountFmt(b)])),
        [res],
    )
    const fmtOf = (id) => fmtById[id] || makeAmountFmt(null)
    const nameOf = (id) => localName(ingInfo(id).name, ingInfo(id).name_i18n) || t('inventory.food', { id })

    function toggleExpand(key) {
        setExpanded((prev) => {
            const next = new Set(prev)
            if (next.has(key)) next.delete(key); else next.add(key)
            return next
        })
    }

    function toggleSort() {
        setFreeFirst((v) => {
            try { localStorage.setItem(SORT_KEY, v ? '0' : '1') } catch { /* 存不了就只在本次生效 */ }
            return !v
        })
    }

    // 删掉一张卡片里的全部批次(I31): 传页面上看到的批次 id, 后端一次删完; 用完的隐藏批次不在里面, 会保留
    async function deleteAll(group) {
        const { amt } = fmtOf(group.ingredient_id)
        const text = [
            t('inventory.confirmDeleteAll', {
                name: nameOf(group.ingredient_id), count: group.batches.length, amount: amt(group.total),
            }),
            group.reserved > 0 && t('inventory.confirmDeleteAllReserved', { amount: amt(group.reserved) }),
        ].filter(Boolean).join('\n')
        if (!confirm(text)) return
        try {
            setDeletingKey(group.key)
            await call(api.post, '/inventory/batch-delete', { body: { item_ids: group.batches.map((b) => b.id) } })
        } catch (e) {
            alert(e.message || t('common.deleteFailed'))
        } finally {
            setDeletingKey((k) => (k === group.key ? null : k))   // 期间又删了另一张时, 不动它的状态
        }
    }

    if (error) return <PageState text={t('common.errorPrefix', { msg: error.message || t('common.loadFailed') })} />
    if (loading) return <PageState text={t('common.loading')} />

    const hasUnzoned = groups.some((g) => g.zone === 'unzoned')
    const zones = hasUnzoned ? [...ZONES, UNZONED_ZONE] : ZONES

    return (
        <div>
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <h1 className="text-2xl font-bold text-slate-900">{t('inventory.title')}</h1>
                <div className="flex flex-wrap items-center gap-2">
                    <button
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-600 hover:bg-slate-50"
                        onClick={toggleSort}
                        title={freeFirst ? t('inventory.sortFreeFirst') : t('inventory.sortFreeLast')}
                    >
                        <ArrowUpDown className="h-4 w-4" />
                        {/* 手机上只留图标: 加了「扫小票」后三个按钮一行放不下(I27) */}
                        <span className="hidden sm:inline">
                            {freeFirst ? t('inventory.sortFreeFirst') : t('inventory.sortFreeLast')}
                        </span>
                    </button>
                    <ReceiptFilePicker compact onFile={scanReceipt} />
                    <AddInventoryDialog />
                </div>
            </div>

            {receiptAdded != null && (
                <p className="mb-4 rounded-lg border border-green-200 bg-green-50 px-4 py-3 text-sm text-green-800">
                    {t('receipt.added', { count: receiptAdded })}
                </p>
            )}

            {/* 缺口提示: 计划中的餐次会缺的食材(含完全没库存的) */}
            {res?.shortfalls?.length > 0 && (
                <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3">
                    <div className="text-sm text-red-800">
                        <span className="font-medium">{t('inventory.shortfallTitle')}</span>{' '}
                        {res.shortfalls
                            .map((s) => `${nameOf(s.ingredient_id)} ${fmtOf(s.ingredient_id).amt(s.amount)}`)
                            .join(t('inventory.listSep'))}
                    </div>
                    <Link
                        to="/shopping"
                        className="rounded-md bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-700"
                    >
                        {t('inventory.goShopping')}
                    </Link>
                </div>
            )}

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                {zones.map((zone) => {
                    const zoneGroups = groups
                        .filter((g) => g.zone === zone.key)
                        .sort((a, b) => sortKey(daysUntil(a.earliestExpiry)) - sortKey(daysUntil(b.earliestExpiry)))
                    return (
                        <div key={zone.key} className={`rounded-xl border-t-4 bg-white p-4 shadow-sm ${zone.accent}`}>
                            <div className="mb-3 flex items-center justify-between">
                                <h2 className="font-semibold text-slate-800">{t(zone.labelKey)}</h2>
                                <span className="text-sm text-slate-400">{t('inventory.count', { count: zoneGroups.length })}</span>
                            </div>
                            <div className="space-y-2">
                                {zoneGroups.length === 0 ? (
                                    <p className="py-6 text-center text-sm text-slate-300">{t('inventory.empty')}</p>
                                ) : (
                                    zoneGroups.map((g) => (
                                        <IngredientGroupCard
                                            key={g.key}
                                            group={g}
                                            name={nameOf(g.ingredient_id)}
                                            fmt={fmtOf(g.ingredient_id)}
                                            shortfall={shortByIng[g.ingredient_id] || 0}
                                            entriesById={entriesById}
                                            expanded={expanded.has(g.key)}
                                            onToggle={() => toggleExpand(g.key)}
                                            freeFirst={freeFirst}
                                            onEdit={setEditItem}
                                            onOpenMeal={setMealId}
                                            nutrition={ingInfo(g.ingredient_id).nutrition}
                                            unit={ingInfo(g.ingredient_id).unit}
                                            onEditNutrition={() => setNutritionId(g.ingredient_id)}
                                            onDeleteAll={() => deleteAll(g)}
                                            deleting={deletingKey === g.key}
                                        />
                                    ))
                                )}
                            </div>
                        </div>
                    )
                })}
            </div>

            {/* 编辑批次 */}
            <EditInventoryDialog
                item={editItem}
                name={editItem ? nameOf(editItem.ingredient_id) : ''}
                ingredient={editItem ? ingInfo(editItem.ingredient_id) : null}
                onClose={() => setEditItem(null)}
            />

            {/* 改食材营养(I30) */}
            <NutritionEditDialog
                ingredientId={nutritionId}
                name={nutritionId != null ? nameOf(nutritionId) : ''}
                info={nutritionId != null ? ingInfo(nutritionId) : null}
                onClose={() => setNutritionId(null)}
            />

            {/* 餐次明细 + 选择批次 */}
            <MealReservationDialog
                entry={mealId != null ? entriesById[mealId] : null}
                reservations={res}
                items={items}
                onClose={() => setMealId(null)}
            />
        </div>
    )
}

function PageState({ text }) {
    return (
        <div className="flex h-64 items-center justify-center text-slate-400">{text}</div>
    )
}
