// src/components/layout/MobileNav.jsx
// 手机布局(md 以下, D-F10): 顶栏(应用名 + 账户入口 + 头像) + 底部标签栏。
// 底栏给 iPhone 底部横条留安全区(env(safe-area-inset-bottom), 需要 index.html 的 viewport-fit=cover)。
import { UserButton } from '@clerk/clerk-react'
import { User } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { NavLink } from 'react-router'

import { NAV_ITEMS } from './navItems'

export function MobileHeader() {
    const { t } = useTranslation()
    return (
        <header className="flex h-12 shrink-0 items-center justify-between border-b bg-white px-4 md:hidden">
            <span className="text-lg font-bold text-slate-900">{t('app.name')}</span>
            <div className="flex items-center gap-3">
                <NavLink
                    to="/account"
                    aria-label={t('nav.account')}
                    className={({ isActive }) =>
                        `rounded-full p-1.5 ${isActive ? 'bg-slate-900 text-white' : 'text-slate-600'}`
                    }
                >
                    <User className="h-5 w-5" />
                </NavLink>
                <UserButton />
            </div>
        </header>
    )
}

export function MobileTabBar() {
    const { t } = useTranslation()
    const tabs = NAV_ITEMS.filter((item) => item.mobileTab !== false)
    return (
        <nav className="shrink-0 border-t bg-white pb-[env(safe-area-inset-bottom)] md:hidden">
            <div className="flex">
                {tabs.map(({ to, labelKey, icon: Icon, end }) => (
                    <NavLink
                        key={to}
                        to={to}
                        end={end}
                        className={({ isActive }) =>
                            `flex min-w-0 flex-1 flex-col items-center gap-0.5 pt-2 pb-1.5 text-[10px] leading-tight font-medium ${isActive
                                ? 'text-slate-900'
                                : 'text-slate-400'
                            }`
                        }
                    >
                        <Icon className="h-5 w-5" />
                        <span className="w-full truncate text-center">{t(labelKey)}</span>
                    </NavLink>
                ))}
            </div>
        </nav>
    )
}
