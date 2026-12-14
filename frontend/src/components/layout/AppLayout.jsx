// src/components/layout/AppLayout.jsx
// 页面外壳: 电脑 / 平板 = 左侧栏 + 右侧内容区; 手机 = 顶栏 + 内容区 + 底部标签栏(D-F10)。
// <Outlet /> 是子路由(各页面)渲染的位置。
// 页面是懒加载的(D-F8): 下载页面代码时侧栏不动, 只有内容区显示「加载中」;
// 外壳挂载后空闲时预取其余页面, 之后切换不再等待。
import { Suspense, useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { Outlet } from 'react-router'

import { prefetchPages } from '@/pages/lazyPages'

import { MobileHeader, MobileTabBar } from './MobileNav'
import { Sidebar } from './Sidebar'

function PageLoading() {
    const { t } = useTranslation()
    return <p className="py-10 text-center text-sm text-slate-400">{t('common.loading')}</p>
}

export function AppLayout() {
    useEffect(() => { prefetchPages() }, [])

    return (
        // h-dvh: iOS Safari 的 100vh 包含地址栏, 会让底部被挡; dvh 按实际可见高度算。
        // 左右安全区: iPhone 横屏时刘海在侧边
        <div className="flex h-dvh flex-col bg-slate-50 pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)] md:flex-row">
            <Sidebar />
            <MobileHeader />
            <main className="min-h-0 flex-1 overflow-y-auto">
                <div className="mx-auto max-w-6xl p-4 md:p-8">
                    <Suspense fallback={<PageLoading />}>
                        <Outlet />   {/* 当前路由的页面在这里渲染 */}
                    </Suspense>
                </div>
            </main>
            <MobileTabBar />
        </div>
    )
}
