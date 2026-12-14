// src/components/layout/navItems.js
import {
    LayoutDashboard, Package, BookOpen, CalendarDays, ShoppingCart, Target, User,
} from 'lucide-react'

// 导航项集中定义, 加页面只改这里(侧栏和手机底栏共用)。labelKey → i18n 键
// mobileTab: 手机底栏放不下 7 个, 账户页改从顶栏进
export const NAV_ITEMS = [
    { to: '/', labelKey: 'nav.dashboard', icon: LayoutDashboard, end: true },
    { to: '/inventory', labelKey: 'nav.inventory', icon: Package },
    { to: '/recipes', labelKey: 'nav.recipes', icon: BookOpen },
    { to: '/meal-plans', labelKey: 'nav.mealPlans', icon: CalendarDays },
    { to: '/shopping', labelKey: 'nav.shopping', icon: ShoppingCart },
    { to: '/nutrition', labelKey: 'nav.nutrition', icon: Target },
    { to: '/account', labelKey: 'nav.account', icon: User, mobileTab: false },
]
