// src/hooks/useEntryCompletion.js
// 完成 / 撤销完成餐次的统一处理(F6: 餐计划页 / 今日概览原先各写一份)。
// · 完成: 有库存短缺时提示条数。文案 key 由调用方给 —— 两页故意不同
//   (今日概览简短; 餐计划页多一句「短缺已记录, 可去采购」)
// · 撤销: 退不回去的部分(原批次已删)提示用户(A5)
// 写完 React Query 缓存自动失效, 不用手动刷新。与 useEntryDelete 并列(那个带弹窗状态, 不合并)。
import { useTranslation } from 'react-i18next'

import { useApi } from '@/hooks/useApi'
import { api } from '@/lib/api'
import { reportRestockLosses } from '@/lib/restock'

export function useEntryCompletion(shortStockKey) {
    const { t } = useTranslation()
    const { call } = useApi()

    async function handleComplete(entry) {
        try {
            const res = await call(
                api.patch,
                `/meal-plans/${entry.plan_id}/entries/${entry.id}/complete`,
            )
            if (res?.shortfalls?.length > 0) {
                alert(t(shortStockKey, { count: res.shortfalls.length }))
            }
        } catch (e) {
            alert(e.message || t('meal.completeFailed'))
        }
    }

    async function handleUncomplete(entry) {
        try {
            const res = await call(api.patch, `/meal-plans/${entry.plan_id}/entries/${entry.id}/uncomplete`)
            reportRestockLosses(res, t)
        } catch (e) {
            alert(e.message || t('meal.uncompleteFailed'))
        }
    }

    return { handleComplete, handleUncomplete }
}
