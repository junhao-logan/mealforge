// src/hooks/useApiQuery.js —— 带缓存的 GET(D-F9)
//
//   const { data, isPending, error } = useApiQuery('/inventory')
//   const { data } = useApiQuery('/meal-plans/entries', { start, end })
//
// 缓存 key = [path, params]: 同一个接口 + 同样参数, 不同页面共用一份缓存
// (比如首页和库存页都用 /inventory)。写操作后统一全部失效(见 useApi), 所以 key 不需要分层。
//
// 页面的显示规则:
// · isPending(还没有任何数据)才显示「加载中」—— 只会在第一次进入时出现
// · 有缓存时后台刷新失败, 继续显示缓存, 不切到错误页(error && !data 才算加载失败)
import { keepPreviousData, useQuery } from '@tanstack/react-query'

import { useApi } from '@/hooks/useApi'
import { api, searchIngredients } from '@/lib/api'

export function useApiQuery(path, params = null, options = {}) {
    const { call } = useApi()
    return useQuery({
        queryKey: [path, params],
        queryFn: () => call(api.get, path, params ? { params } : {}),
        ...options,
    })
}

// 食材搜索(D-P6 + D-F9): 结果带「是否拼写容错」标记, 所以不走通用 GET。
// 同样的搜索词 30 秒内直接用缓存; 换词时保留上一批结果, 新结果到了再替换(keepPreviousData)。
// loading 只在「正在拉一个还没有缓存的新搜索」时为 true, 后台刷新缓存时不闪「加载中」。
export function useIngredientSearch(params, { enabled = true } = {}) {
    const { call } = useApi()
    const q = useQuery({
        queryKey: ['/ingredients', params, 'search'],
        queryFn: () => searchIngredients(call, params),
        enabled,
        placeholderData: keepPreviousData,
    })
    if (!enabled) return { results: [], fuzzy: false, loading: false }
    return {
        results: q.data?.items || [],
        fuzzy: q.data?.fuzzy || false,
        loading: q.isFetching && (q.isPlaceholderData || !q.data),
    }
}

// 小票核对页搜包装商品(I32)。搜一次 1-3 秒, 结果留着: 关掉面板再打开不重搜
export function useProductSearch(q, brand) {
    const { call } = useApi()
    const query = useQuery({
        queryKey: ['/receipts/products', q, brand],
        queryFn: () => call(api.get, '/receipts/products', { params: { q, brand } }),
        enabled: q.length > 1,
        staleTime: 10 * 60 * 1000,
    })
    return { products: query.data?.items || [], loading: query.isFetching, failed: query.isError }
}
