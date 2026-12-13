// src/hooks/useApi.js
// 把 "拿 Clerk token + 调 api" 封装成 hook, 页面用起来最简单。
//
// 读数据(GET)用 useApiQuery(带缓存, 见 hooks/useApiQuery.js);
// 写数据和少数「动作发生时才查一次」的读用 call:
//   const { call } = useApi()
//   await call(api.post, '/inventory', { body })
// call 会自动注入当前用户的 token, 页面不用管认证。
//
// 缓存失效(D-F9 方案 A): 任何非 GET 请求结束后(成功或失败都算, 失败可能已部分写入),
// 把所有缓存标记为过期。当前页面用到的数据立刻后台重拉, 其他页面下次进入时先显示旧数据再刷新。
// MealForge 的数据耦合很重(完成一餐同时改库存、营养、购物缺口、餐次), 逐个列出受影响的
// 缓存容易漏; 统一在这里做, 新增写操作不用记得去刷新哪些页面。

import { useAuth } from '@clerk/clerk-react'
import { useQueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'

import { api } from '@/lib/api'

export function useApi() {
    const { getToken } = useAuth()   // Clerk: 拿当前会话 token
    const queryClient = useQueryClient()

    // call(apiFn, path, opts) —— 自动补 token 后调用 apiFn; 写请求结束后让缓存失效
    const call = useCallback(
        async (apiFn, path, opts = {}) => {
            const token = await getToken()          // 每次取最新 token(会自动刷新)
            if (apiFn === api.get) return apiFn(path, { ...opts, token })
            try {
                return await apiFn(path, { ...opts, token })
            } finally {
                // 等当前页面的数据重拉完再返回: 和以前「写完 await reload()」一样,
                // 弹窗关掉时页面已经是新数据, 不会先闪一下旧值(其他页面的缓存只标记过期, 不在这里等)
                await queryClient.invalidateQueries()
            }
        },
        [getToken, queryClient],
    )

    return { call }
}
