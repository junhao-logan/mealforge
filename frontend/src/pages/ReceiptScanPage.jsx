// src/pages/ReceiptScanPage.jsx —— 扫小票入库(I27, 小票导入第 2 步)
//
// 流程: 库存页点「扫小票」选好照片 / PDF → 这里上传识别(POST /receipts/parse, 2–3 秒)
//   → 确认页: 改店名 / 日期 / 合计, 每个食物行选食材、填量 → POST /receipts(存小票 + 勾选的行入库)。
// 单独一页而不是弹窗: 小票通常十来行, 手机上弹窗放不下。
// 识别结果和用户改过的内容存 sessionStorage(lib/receiptDraft): 刷新不用重新识别, 每次识别都占每天的次数。
import { ArrowLeft, ChevronDown, ChevronRight, Loader2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'

import { ReceiptFilePicker } from '@/components/receipt/ReceiptFilePicker'
import { ReceiptFoodLine } from '@/components/receipt/ReceiptFoodLine'
import { useApi } from '@/hooks/useApi'
import { api } from '@/lib/api'
import {
    buildPayload, checkedCount, clearDraft, fmtMoney, initLines, lineError,
    hasPendingFiles, loadDraft, saveDraft, takePendingFiles,
} from '@/lib/receiptDraft'
import { prepareReceiptFile } from '@/lib/receiptImage'

const MAX_FILES = 6        // 与后端 receipt_max_files 一致

const KIND_KEYS = { non_food: 'receipt.kindNonFood', discount: 'receipt.kindDiscount', fee: 'receipt.kindFee' }

function headerOf(draft) {
    return {
        storeName: draft.store_name || '',
        purchasedAt: draft.purchased_at || '',
        total: draft.total != null ? String(Number(draft.total)) : '',
    }
}

export function ReceiptScanPage() {
    const { t, i18n } = useTranslation()
    const { call } = useApi()
    const navigate = useNavigate()

    // 进页面时: 库存页带来了文件 → 识别中; 否则恢复上次没提交的识别结果; 都没有 → 选文件
    const [saved] = useState(() => (hasPendingFiles() ? null : loadDraft()))
    // phase: pick(选文件) | reading(识别中) | review(确认)
    const [phase, setPhase] = useState(() => (hasPendingFiles() ? 'reading' : saved?.draft ? 'review' : 'pick'))
    const [draft, setDraft] = useState(saved?.draft ?? null)
    const [source, setSource] = useState(saved?.source || 'photo')
    const [header, setHeader] = useState(() => (saved?.draft ? saved.header ?? headerOf(saved.draft) : null))
    const [lines, setLines] = useState(() => (saved?.draft ? saved.lines ?? initLines(saved.draft) : []))
    const [error, setError] = useState(null)
    const [showErrors, setShowErrors] = useState(false)
    const [saving, setSaving] = useState(false)
    const [othersOpen, setOthersOpen] = useState(false)
    const started = useRef(false)

    function startReview(d, src) {
        setDraft(d)
        setSource(src)
        setHeader(headerOf(d))
        setLines(initLines(d))
        setShowErrors(false)
        setPhase('review')
    }

    // 改动也跟着存(I29): 手填的营养表刷新后不用重填
    useEffect(() => {
        if (phase === 'review' && draft) saveDraft({ draft, source, header, lines })
    }, [phase, draft, source, header, lines])

    // 上传 + 识别(调用前 phase 已是 reading)
    // 几个文件 = 同一张小票的几张图, 一次请求一起读, 只算 1 次(I35)
    async function parse(files) {
        const src = files.some((f) => f.type === 'application/pdf') ? 'file' : 'photo'
        try {
            if (files.length > MAX_FILES) throw new Error(t('errors.receipt.too_many_files', { max: MAX_FILES }))
            const form = new FormData()
            // 逐张压缩: 几张原图同时解码会占很多内存, 手机上可能卡住
            for (const f of files) form.append('file', await prepareReceiptFile(f))
            const d = await call(api.post, '/receipts/parse', { form, params: { lang: i18n.language || 'en' } })
            saveDraft({ draft: d, source: src })
            startReview(d, src)
        } catch (e) {
            setError(e.message || t('receipt.readFailed'))
            setPhase('pick')
        }
    }

    function read(files) {
        setPhase('reading')
        setError(null)
        parse(files)
    }

    // 库存页带来的文件: 进页面就识别(ref 防 StrictMode 开发模式下 effect 跑两次把文件识别两遍)
    useEffect(() => {
        if (started.current) return
        started.current = true
        const files = takePendingFiles()
        // 识别是对外部系统(后端)的请求, 结果回来才 setState; 规则把 catch 里的 setState 也算成同步
        // eslint-disable-next-line react-hooks/set-state-in-effect
        if (files) parse(files)
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [])

    function cancel() {
        clearDraft()
        navigate('/inventory')
    }

    async function submit() {
        if (lines.some(lineError)) { setShowErrors(true); return }
        try {
            setSaving(true)
            setError(null)
            await call(api.post, '/receipts', { body: buildPayload(draft, header, lines, source) })
            clearDraft()
            navigate('/inventory', { state: { receiptAdded: checkedCount(lines) } })
        } catch (e) {
            setError(e.message || t('common.saveFailed'))
        } finally {
            setSaving(false)
        }
    }

    if (phase === 'reading') {
        return (
            <div className="flex h-64 flex-col items-center justify-center gap-3 text-slate-500">
                <Loader2 className="h-8 w-8 animate-spin" />
                <p className="text-sm">{t('receipt.reading')}</p>
            </div>
        )
    }

    if (phase === 'pick') {
        return (
            <div className="mx-auto max-w-xl">
                <BackTitle onBack={() => navigate('/inventory')} title={t('receipt.title')} />
                {error && <p className="mb-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
                <ReceiptFilePicker onFiles={read} />
            </div>
        )
    }

    const currency = draft.currency
    const lng = i18n.language
    const food = lines.filter((l) => l.raw.kind === 'food')
    const others = lines.filter((l) => l.raw.kind !== 'food')
    const n = checkedCount(lines)
    const patch = (key, next) => setLines((ls) => ls.map((l) => (l.key === key ? next : l)))

    return (
        <div className="mx-auto max-w-xl pb-4">
            <BackTitle onBack={cancel} title={t('receipt.reviewTitle')} />

            {/* 小票信息 */}
            <div className="mb-3 space-y-2 rounded-xl bg-white p-4 shadow-sm">
                <input
                    aria-label={t('receipt.store')}
                    className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm font-medium"
                    placeholder={t('receipt.store')}
                    value={header.storeName}
                    onChange={(e) => setHeader({ ...header, storeName: e.target.value })}
                />
                <div className="grid grid-cols-2 gap-2">
                    <label className="text-xs text-slate-500">
                        {t('receipt.date')}
                        <input
                            type="date"
                            className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm text-slate-800"
                            value={header.purchasedAt}
                            onChange={(e) => setHeader({ ...header, purchasedAt: e.target.value })}
                        />
                    </label>
                    <label className="text-xs text-slate-500">
                        {t('receipt.total')}{currency ? ` (${currency})` : ''}
                        <input
                            type="number" inputMode="decimal"
                            className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm text-slate-800"
                            value={header.total}
                            onChange={(e) => setHeader({ ...header, total: e.target.value })}
                        />
                    </label>
                </div>
                {draft.reconciled === false && (
                    <Warn>{t('receipt.warnTotal', {
                        lines: fmtMoney(draft.lines_total, currency, lng),
                        total: fmtMoney(draft.total, currency, lng),
                    })}</Warn>
                )}
                {draft.items_match === false && <Warn>{t('receipt.warnItems', { count: draft.items_sold })}</Warn>}
                {!header.purchasedAt && <p className="text-xs text-slate-400">{t('receipt.noDate')}</p>}
            </div>

            {/* 食物行 */}
            <div className="mb-2 flex items-baseline justify-between px-1">
                <h2 className="text-sm font-semibold text-slate-700">{t('receipt.foodLines', { count: food.length })}</h2>
                <span className="text-xs text-slate-400">{t('receipt.checkHint')}</span>
            </div>
            {food.length === 0 ? (
                <p className="rounded-lg bg-white p-6 text-center text-sm text-slate-400">{t('receipt.noFood')}</p>
            ) : (
                <div className="space-y-2">
                    {food.map((l) => (
                        <ReceiptFoodLine
                            key={l.key}
                            line={l}
                            currency={currency}
                            error={showErrors ? lineError(l) : null}
                            onChange={(next) => patch(l.key, next)}
                        />
                    ))}
                </div>
            )}

            {/* 非食物 / 折扣 / 税费: 只记账 */}
            {others.length > 0 && (
                <div className="mt-3 rounded-lg bg-white p-3 shadow-sm">
                    <button
                        type="button"
                        className="flex w-full items-center gap-1 text-left text-sm text-slate-600"
                        onClick={() => setOthersOpen((v) => !v)}
                    >
                        {othersOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                        {t('receipt.otherLines', { count: others.length })}
                    </button>
                    {othersOpen && (
                        <ul className="mt-2 space-y-1 pl-5">
                            {others.map((l) => (
                                <li key={l.key} className="flex items-baseline justify-between gap-2 text-xs">
                                    <span className="truncate font-mono text-slate-500">{l.raw.raw_text}</span>
                                    <span className="shrink-0 text-slate-400">
                                        {t(KIND_KEYS[l.raw.kind])} · {fmtMoney(l.raw.total_price, currency, lng)}
                                    </span>
                                </li>
                            ))}
                        </ul>
                    )}
                </div>
            )}

            {/* 底部操作条: 跟着内容区滚动, 停在可见区底部 */}
            <div className="sticky bottom-0 -mx-4 mt-4 border-t bg-slate-50/95 px-4 py-3 backdrop-blur md:mx-0 md:rounded-lg md:border">
                {error && <p className="mb-2 text-sm text-red-600">{error}</p>}
                {showErrors && lines.some(lineError) && (
                    <p className="mb-2 text-sm text-red-600">{t('receipt.errFix')}</p>
                )}
                <div className="flex gap-2">
                    <button
                        type="button"
                        className="rounded-lg border border-slate-300 px-4 py-2.5 text-sm text-slate-600 hover:bg-white"
                        onClick={cancel}
                    >
                        {t('common.cancel')}
                    </button>
                    <button
                        type="button"
                        className="flex-1 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                        disabled={saving}
                        onClick={submit}
                    >
                        {saving ? t('common.saving') : n > 0 ? t('receipt.submit', { count: n }) : t('receipt.submitNone')}
                    </button>
                </div>
            </div>
        </div>
    )
}

function BackTitle({ onBack, title }) {
    const { t } = useTranslation()
    return (
        <div className="mb-4 flex items-center gap-2">
            <button type="button" aria-label={t('common.back')} className="rounded-md p-1 text-slate-600 hover:bg-slate-100" onClick={onBack}>
                <ArrowLeft className="h-5 w-5" />
            </button>
            <h1 className="text-xl font-bold text-slate-900">{title}</h1>
        </div>
    )
}

function Warn({ children }) {
    return <p className="rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-800">{children}</p>
}
