// src/components/common/NutritionSourceBadge.jsx
// 营养来源标签(D-AI11): USDA = 淡灰小字(内置食材大多是, 不抢眼); AI 估算 = 琥珀色(少数, 提醒可能不准)。
// USDA · 品牌(I28): 小票里的品牌商品, 营养来自包装营养表, 和 USDA 一样是可靠数据, 同样淡灰。
// 用户手填营养(source 为空)不显示。
import { useTranslation } from 'react-i18next'

export function NutritionSourceBadge({ source }) {
    const { t } = useTranslation()
    if (source === 'usda' || source === 'usda_branded') {
        const branded = source === 'usda_branded'
        return (
            <span
                className="text-[10px] font-medium tracking-wide text-slate-400"
                title={t(branded ? 'nutritionSource.usdaBrandedHint' : 'nutritionSource.usdaHint')}
            >
                {t(branded ? 'nutritionSource.usdaBranded' : 'nutritionSource.usda')}
            </span>
        )
    }
    if (source === 'ai_estimate') {
        return (
            <span
                className="rounded-full bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-700"
                title={t('nutritionSource.aiHint')}
            >
                {t('nutritionSource.ai')}
            </span>
        )
    }
    return null
}
