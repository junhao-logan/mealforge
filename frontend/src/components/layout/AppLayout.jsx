// src/components/layout/AppLayout.jsx
// 页面外壳: 左侧栏 + 右侧内容区。<Outlet /> 是子路由(各页面)渲染的位置。
// 页面是懒加载的(D-F8): 下载页面代码时侧栏不动, 只有内容区显示「加载中」;
// 外壳挂载后空闲时预取其余页面, 之后切换不再等待。
import { Suspense, useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { Outlet } from 'react-router'

import { prefetchPages } from '@/pages/lazyPages'

import { Sidebar } from './Sidebar'

function PageLoading() {
    const { t } = useTranslation()
    return <p className="py-10 text-center text-sm text-slate-400">{t('common.loading')}</p>
}

export function AppLayout() {
    useEffect(() => { prefetchPages() }, [])

    return (
        <div className="flex h-screen bg-slate-50">
            <Sidebar />
            <main className="flex-1 overflow-y-auto">
                <div className="mx-auto max-w-6xl p-8">
                    <Suspense fallback={<PageLoading />}>
                        <Outlet />   {/* 当前路由的页面在这里渲染 */}
                    </Suspense>
                </div>
            </main>
        </div>
    )
}
