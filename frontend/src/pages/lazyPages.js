// src/pages/lazyPages.js —— 页面按路由懒加载(D-F8)。
//
// 每个页面单独成 chunk, 打开该路由时才下载; 首屏只剩 React + Clerk + i18n + 外壳。
// loaders 集中在这里: 路由表用 pages, 外壳空闲时用 prefetchPages 提前把其余页面下载好
// (import() 本身有缓存, 预取过的页面再打开不会闪「加载中」)。
import { lazy } from 'react'

const loaders = {
    DashboardPage: () => import('./DashboardPage'),
    InventoryPage: () => import('./InventoryPage'),
    ReceiptScanPage: () => import('./ReceiptScanPage'),
    RecipesPage: () => import('./RecipesPage'),
    RecipeDetailPage: () => import('./RecipeDetailPage'),
    MealPlansPage: () => import('./MealPlansPage'),
    ShoppingPage: () => import('./ShoppingPage'),
    NutritionPage: () => import('./NutritionPage'),
    AccountPage: () => import('./AccountPage'),
}

// 页面都是具名导出(export function XxxPage), React.lazy 要 default, 这里转一下
export const pages = Object.fromEntries(
    Object.entries(loaders).map(([name, load]) => [
        name,
        lazy(() => load().then((m) => ({ default: m[name] }))),
    ]),
)

// 首屏渲染完、浏览器空闲时预取其余页面。Safari 没有 requestIdleCallback, 退回 2 秒后。
// 失败(离线、部署切换中)静默忽略: 真正打开该页面时还会再请求一次。
export function prefetchPages() {
    const run = () => {
        for (const load of Object.values(loaders)) load().catch(() => {})
    }
    if ('requestIdleCallback' in window) window.requestIdleCallback(run, { timeout: 5000 })
    else setTimeout(run, 2000)
}
