// src/components/recipes/GenerateRecipeDialog.jsx
// AI 生成菜谱弹窗: 选食材来源 + 填偏好(全可选) → POST /recipes/generate → AI 现编并保存
import { ChefHat, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import {
    Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { useApi } from '@/hooks/useApi'
import { api } from '@/lib/api'
import { SrcBtn } from '@/components/common/SrcBtn'

// value 传给后端/AI(保持中文, 供 prompt 使用); labelKey 仅 UI 显示
const GOALS = [
    { value: '', labelKey: 'recipes.goalAny' },
    { value: '高蛋白', labelKey: 'recipes.goalProtein' },
    { value: '减脂', labelKey: 'recipes.goalCut' },
    { value: '增肌', labelKey: 'recipes.goalBulk' },
]

export function GenerateRecipeDialog({ onGenerated }) {
    const { t, i18n } = useTranslation()
    const { call } = useApi()
    const [open, setOpen] = useState(false)
    const [submitting, setSubmitting] = useState(false)
    const [error, setError] = useState(null)

    const [freeText, setFreeText] = useState('')
    const [cuisine, setCuisine] = useState('')
    const [goal, setGoal] = useState('')
    const [servings, setServings] = useState('')
    // 食材来源: 'any'=不限(库存为空也能生成, 可新建食材) | 'inventory'=只用库存
    const [ingredientSource, setIngredientSource] = useState('any')

    function reset() {
        setFreeText(''); setCuisine(''); setGoal(''); setServings(''); setIngredientSource('any'); setError(null)
    }

    async function generate() {
        try {
            setSubmitting(true)
            setError(null)
            // 全可选: 只传填了的
            const body = { ingredient_source: ingredientSource }
            if (freeText.trim()) body.free_text = freeText.trim()
            if (cuisine.trim()) body.cuisine = cuisine.trim()
            if (goal) body.goal = goal
            if (servings) body.servings = Number(servings)
            // 生成文字跟随界面语言(F11), 与周计划生成同一写法
            body.language = (i18n.language || 'en').startsWith('zh') ? 'zh' : 'en'

            const created = await call(api.post, '/recipes/generate', { body })
            reset()
            setOpen(false)
            onGenerated?.(created)   // 通知父组件(切到我的菜谱 + 刷新)
        } catch (e) {
            // 按错误码分支(I18N-2): 空库存给出去库存页的提示; AI 失败 502
            if (e.code === 'ai.empty_inventory') {
                setError(t('recipes.errEmptyStock'))
            } else if (e.code === 'ai.unavailable') {
                setError(t('recipes.errAiDown'))
            } else {
                setError(e.message || t('recipes.errGenerate'))
            }
        } finally {
            setSubmitting(false)
        }
    }

    return (
        <Dialog open={open} onOpenChange={(o) => { setOpen(o); if (!o) reset() }}>
            {/* Base UI 的 Trigger 本身渲染成原生 <button>: 样式直接写在上面, 不再包一层 span(旧的 asChild 写法在 Base UI 里无效) */}
            <DialogTrigger className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800">
                <ChefHat className="h-4 w-4" />
                {t('recipes.aiGenerate')}
            </DialogTrigger>
            <DialogContent>
                <DialogHeader>
                    <DialogTitle className="flex items-center gap-2">
                        <Sparkles className="h-5 w-5 text-amber-500" />
                        {t('recipes.aiTitle')}
                    </DialogTitle>
                </DialogHeader>

                <div className="space-y-4">
                    <p className="text-sm text-slate-500">
                        {t('recipes.aiDesc')}
                    </p>

                    <div>
                        <label className="mb-1 block text-sm font-medium text-slate-700">{t('recipes.ingredientSource')}</label>
                        <div className="flex gap-2">
                            <SrcBtn active={ingredientSource === 'any'} onClick={() => setIngredientSource('any')}>
                                {t('recipes.srcAny')}
                            </SrcBtn>
                            <SrcBtn active={ingredientSource === 'inventory'} onClick={() => setIngredientSource('inventory')}>
                                {t('recipes.srcInventory')}
                            </SrcBtn>
                        </div>
                        <p className="mt-1 text-xs text-slate-400">
                            {t(ingredientSource === 'any' ? 'recipes.srcAnyHint' : 'recipes.srcInventoryHint')}
                        </p>
                    </div>

                    <div>
                        <label className="mb-1 block text-sm font-medium text-slate-700">{t('recipes.freeText')}</label>
                        <input
                            className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                            placeholder={t('recipes.freeTextPh')}
                            value={freeText}
                            onChange={(e) => setFreeText(e.target.value)}
                        />
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                        <div>
                            <label className="mb-1 block text-sm font-medium text-slate-700">{t('recipes.cuisine')}</label>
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
                                placeholder={t('recipes.servingsPh')}
                                value={servings}
                                onChange={(e) => setServings(e.target.value)}
                            />
                        </div>
                    </div>

                    <div>
                        <label className="mb-1 block text-sm font-medium text-slate-700">{t('recipes.goal')}</label>
                        <select
                            className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                            value={goal}
                            onChange={(e) => setGoal(e.target.value)}
                        >
                            {GOALS.map((g) => (
                                <option key={g.value} value={g.value}>{t(g.labelKey)}</option>
                            ))}
                        </select>
                    </div>

                    {error && <p className="text-sm text-red-500">{error}</p>}

                    <button
                        className="flex w-full items-center justify-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                        onClick={generate}
                        disabled={submitting}
                    >
                        {submitting ? (
                            <>
                                <Sparkles className="h-4 w-4 animate-pulse" />
                                {t('recipes.generating')}
                            </>
                        ) : (
                            <>
                                <Sparkles className="h-4 w-4" />
                                {t('recipes.generateStart')}
                            </>
                        )}
                    </button>
                </div>
            </DialogContent>
        </Dialog>
    )
}
