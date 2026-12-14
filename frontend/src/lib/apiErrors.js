// src/lib/apiErrors.js
// 后端错误 → 当前界面语言的可读文案(I18N-2)。
//
// 后端 AppError 返回 detail = {code, message, params}:
//   - code   → 查 errors.<code> 翻译(如 errors.meal_plan.not_found)
//   - params → 插值参数; 先按语言加工(字段名 → 表单标签、单位 → 单位标签、列表 → 本语言分隔符)
//   - message → 英文兜底: 前端缺这条翻译时显示它, 不至于空白
// Pydantic 校验 422 仍是 FastAPI 原格式(数组), 统一显示「输入不合法: 字段」。
// 页面不用改: 照旧显示 e.message, 需要分支时按 e.code 判断(比状态码精确)。

import i18n from '@/i18n'
import { unitLabel } from '@/lib/units'
import { localName } from '@/lib/localName'

// 后端字段名 → 表单上的标签 key(目前只有营养目标「缺哪些身体数据」用到)
const FIELD_LABEL_KEYS = {
    height_cm: 'nutrition.height',
    weight_kg: 'nutrition.weight',
    age: 'nutrition.age',
    biological_sex: 'nutrition.sex',
    activity_level: 'nutrition.activity',
}

function fieldLabel(field) {
    const key = FIELD_LABEL_KEYS[field]
    return key ? i18n.t(key) : field
}

// 本语言的列表写法: en "a, b, and c" / "a or b"; zh "a、b和c" / "a或b"。
// 老浏览器没有 Intl.ListFormat 时退回逗号拼接。
export function formatList(items, type = 'conjunction') {
    const list = items.map(String)
    try {
        return new Intl.ListFormat(i18n.language || 'en', { style: 'long', type }).format(list)
    } catch {
        return list.join(', ')
    }
}

// 各参数按语言加工。名字固定(与后端 ERROR_CODES 的 params 说明一致), 其余原样传。
function localizeParams(params = {}) {
    const out = { ...params }
    if (typeof params.unit === 'string') out.unit = unitLabel(params.unit)
    if (Array.isArray(params.allowed)) {
        out.allowed = formatList(params.allowed.map((u) => unitLabel(u)), 'disjunction')
    }
    if (Array.isArray(params.fields)) out.fields = formatList(params.fields.map(fieldLabel))
    if (Array.isArray(params.ids)) out.ids = formatList(params.ids.map((id) => `#${id}`))
    // name: 食材规范名 + name_i18n 译名(I18N-3) → 本语言名
    if (typeof params.name === 'string') out.name = localName(params.name, params.name_i18n)
    delete out.name_i18n
    return out
}

// 把后端错误响应体变成 {message, code, params}。status 用于没有 body 时的兜底文案。
export function parseApiError(data, status) {
    const d = data?.detail

    // AppError: {code, message, params}
    if (d && typeof d === 'object' && !Array.isArray(d) && typeof d.code === 'string') {
        const params = d.params || {}
        const key = `errors.${d.code}`
        const message = i18n.exists(key)
            ? i18n.t(key, localizeParams(params))
            : d.message || i18n.t('common.requestFailed', { status })
        return { message, code: d.code, params }
    }

    // Pydantic 校验错误: [{loc: ['body', 'field'], msg}, ...] → 「输入不合法: field」
    if (Array.isArray(d)) {
        const fields = [...new Set(
            d.map((e) => (Array.isArray(e?.loc) ? e.loc[e.loc.length - 1] : null))
                .filter((f) => f != null && f !== 'body'),
        )]
        const message = fields.length
            ? i18n.t('errors.invalidInputFields', { fields: formatList(fields.map(fieldLabel)) })
            : i18n.t('errors.invalidInput')
        return { message, code: 'validation.invalid_input', params: { fields } }
    }

    // 字符串 detail: 框架报错后端已统一套上错误码(F12), 这里只是最后兜底(如代理层返回的非 JSON 错误)
    if (typeof d === 'string') return { message: d, code: null, params: {} }

    return { message: i18n.t('common.requestFailed', { status }), code: null, params: {} }
}
