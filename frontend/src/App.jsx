// src/App.jsx —— 路由表 + 登录保护(页面懒加载, 见 pages/lazyPages.js)
import { SignedIn, SignedOut, SignInButton, useAuth } from '@clerk/clerk-react'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { Route, Routes } from 'react-router'

import { AppLayout } from '@/components/layout/AppLayout'
import { pages } from '@/pages/lazyPages'

// 页面按路由懒加载(D-F8); 加载中的占位在 AppLayout 的 Suspense 里
const {
  AccountPage, DashboardPage, InventoryPage, MealPlansPage,
  NutritionPage, ReceiptScanPage, RecipeDetailPage, RecipesPage, ShoppingPage,
} = pages

function LandingPage() {
  const { t } = useTranslation()
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50">
      <div className="rounded-xl bg-white p-10 text-center shadow-lg">
        <h1 className="text-3xl font-bold text-slate-900">{t('app.name')}</h1>
        <p className="mt-2 text-slate-500">{t('app.tagline')}</p>
        <div className="mt-6">
          <SignInButton mode="modal">
            <button className="rounded-lg bg-slate-900 px-6 py-2 font-medium text-white hover:bg-slate-800">
              {t('landing.signIn')}
            </button>
          </SignInButton>
        </div>
      </div>
    </div>
  )
}

// 换账号 / 退出登录时清空数据缓存(D-F9): 同一台设备换人登录, 不能先闪出上一个人的数据
function ClearCacheOnUserChange() {
  const { isLoaded, userId } = useAuth()
  const queryClient = useQueryClient()
  const lastUserId = useRef(undefined)
  useEffect(() => {
    if (!isLoaded) return
    if (lastUserId.current !== undefined && lastUserId.current !== userId) queryClient.clear()
    lastUserId.current = userId
  }, [isLoaded, userId, queryClient])
  return null
}

function App() {
  return (
    <>
      <ClearCacheOnUserChange />
      <SignedIn>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<DashboardPage />} />
            <Route path="inventory" element={<InventoryPage />} />
            <Route path="inventory/receipt" element={<ReceiptScanPage />} />
            <Route path="recipes" element={<RecipesPage />} />
            <Route path="recipes/:id" element={<RecipeDetailPage />} />
            <Route path="meal-plans" element={<MealPlansPage />} />
            <Route path="shopping" element={<ShoppingPage />} />
            <Route path="nutrition" element={<NutritionPage />} />
            <Route path="account" element={<AccountPage />} />
          </Route>
        </Routes>
      </SignedIn>
      <SignedOut>
        <LandingPage />
      </SignedOut>
    </>
  )
}

export default App