// src/components/layout/Sidebar.jsx
// 左侧固定导航栏 —— 平板 / 电脑(md 及以上)用; 手机用 MobileNav 的底部标签栏(D-F10)。NavLink 高亮当前页。
import { UserButton } from '@clerk/clerk-react'
import { useTranslation } from 'react-i18next'
import { NavLink } from 'react-router'

import { NAV_ITEMS } from './navItems'

export function Sidebar() {
    const { t } = useTranslation()
    return (
        <aside className="hidden h-full w-60 shrink-0 flex-col border-r bg-white md:flex">
            {/* Logo */}
            <div className="flex h-16 items-center gap-2 border-b px-6">
                <span className="text-xl font-bold text-slate-900">{t('app.name')}</span>
            </div>

            {/* 导航 */}
            <nav className="flex-1 space-y-1 p-3">
                {NAV_ITEMS.map(({ to, labelKey, icon: Icon, end }) => (
                    <NavLink
                        key={to}
                        to={to}
                        end={end}
                        className={({ isActive }) =>
                            `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${isActive
                                ? 'bg-slate-900 text-white'
                                : 'text-slate-600 hover:bg-slate-100'
                            }`
                        }
                    >
                        <Icon className="h-5 w-5" />
                        {t(labelKey)}
                    </NavLink>
                ))}
            </nav>

            {/* 底部用户 */}
            <div className="border-t p-4">
                <UserButton showName />
            </div>
        </aside>
    )
}