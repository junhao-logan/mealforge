// src/lib/queryClient.js —— 客户端数据缓存(D-F9, React Query)
//
// 策略: stale-while-revalidate。回到看过的页面先显示缓存, 后台再刷新,
// 「加载中」只在第一次进入某个页面时出现。
// · staleTime 30 秒: 30 秒内来回切页不发请求; 超过 30 秒先显示缓存再后台刷新
// · gcTime 用默认 5 分钟: 5 分钟没有页面用到的数据才从内存清掉
// · 切回浏览器标签页(refetchOnWindowFocus, 默认开)时刷新过期数据
// · 写操作后的失效不在这里, 见 hooks/useApi.js(任何写请求后全部失效)
import { QueryClient } from '@tanstack/react-query'

export const queryClient = new QueryClient({
    defaultOptions: {
        queries: {
            staleTime: 30_000,
            // 4xx(没权限、不存在、参数错)重试也没用; 网络错误和 5xx 重试一次
            retry: (failureCount, error) => {
                if (error?.status >= 400 && error?.status < 500) return false
                return failureCount < 1
            },
        },
    },
})
