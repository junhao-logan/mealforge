// src/lib/api.js
// 后端调用统一封装 —— 所有页面调 API 都走这里, 不直接 fetch。
//
// 职责:
// 1. 自动带上 Clerk JWT(后端所有端点都要认证)
// 2. 统一 base URL、JSON 头、错误处理
// 3. 页面只调 api.get('/inventory') 这种, 不关心 token / 拼 header

import i18n from '@/i18n'
import { parseApiError } from '@/lib/apiErrors'

const BASE_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

// 浏览器所在时区(如 America/New_York)。后端据此算「今天」(A4.2),
// 否则服务器按 UTC, 纽约晚 8 点后就算成第二天了。取不到就不带, 后端退回 UTC。
function browserTimeZone() {
    try { return Intl.DateTimeFormat().resolvedOptions().timeZone || null } catch { return null }
}
const TIME_ZONE = browserTimeZone()

// Clerk 的 getToken 在组件里通过 useAuth() 拿, 但 api.js 是普通模块。
// 方案: 调用方把 getToken 传进来(见 useApi hook), 或用全局注册。
// 这里用"传入 token"的简单做法: 每个请求带上当前 token。

// withHeaders: true 时返回 { data, headers }, 给需要读响应头的调用方(如食材搜索的 X-Search-Mode)
// form: FormData(上传文件, 小票识别 I25)。这时不设 Content-Type, 让浏览器自己带 multipart 边界
async function request(method, path, { token, body, form, params, withHeaders = false } = {}) {
    // 拼 query 参数
    let url = `${BASE_URL}${path}`
    if (params) {
        const qs = new URLSearchParams(params).toString()
        if (qs) url += `?${qs}`
    }

    const headers = form ? {} : { 'Content-Type': 'application/json' }
    if (token) headers['Authorization'] = `Bearer ${token}`
    if (TIME_ZONE) headers['X-Timezone'] = TIME_ZONE

    let resp
    try {
        resp = await fetch(url, {
            method,
            headers,
            body: form || (body ? JSON.stringify(body) : undefined),
        })
    } catch (err) {
        // 主动取消照原样抛, 调用方按 AbortError 处理
        if (err?.name === 'AbortError') throw err
        // 断网 / 服务器连不上: 浏览器只给 TypeError(Chrome "Failed to fetch"、Safari "Load failed"),
        // 换成当前语言的可读文案(F13)。status 0 = 没拿到任何 HTTP 响应。
        throw new ApiError(i18n.t('common.networkError'), 0)
    }

    // 204 无内容
    if (resp.status === 204) return withHeaders ? { data: null, headers: resp.headers } : null

    const data = await resp.json().catch(() => null)

    if (!resp.ok) {
        // 后端错误统一抛出: 错误码按界面语言翻译成 message(I18N-2, 见 lib/apiErrors.js),
        // 页面照旧显示 e.message; 需要分支时看 e.code(同是 400 可能是不同原因)。
        const { message, code, params } = parseApiError(data, resp.status)
        throw new ApiError(message, resp.status, code, params)
    }
    return withHeaders ? { data, headers: resp.headers } : data
}

export class ApiError extends Error {
    constructor(message, status, code = null, params = {}) {
        super(message)
        this.name = 'ApiError'
        this.status = status
        this.code = code       // 后端错误码, 如 'ai.empty_inventory'; 非 AppError 时为 null
        this.params = params   // 错误码参数(原始值, 未按语言加工)
    }
}

// 便捷方法: 页面用 api.get(path, {token, params}) 等
export const api = {
    get: (path, opts) => request('GET', path, opts),
    post: (path, opts) => request('POST', path, opts),
    put: (path, opts) => request('PUT', path, opts),
    patch: (path, opts) => request('PATCH', path, opts),
    del: (path, opts) => request('DELETE', path, opts),
}

// 食材搜索(D-P6): 包含匹配搜不到时, 后端对英文词做拼写容错, 并以响应头 X-Search-Mode: fuzzy 标明。
// 返回 { items, fuzzy }: fuzzy=true 时界面要提示「以下是相近结果」。
export async function searchIngredients(call, params) {
    const { data, headers } = await call(api.get, '/ingredients', { params, withHeaders: true })
    return { items: data || [], fuzzy: headers.get('X-Search-Mode') === 'fuzzy' }
}
