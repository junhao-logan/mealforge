// src/App.jsx —— 路由表 + 登录保护(页面懒加载, 见 pages/lazyPages.js)
import { SignedIn, SignedOut, SignInButton } from '@clerk/clerk-react'
import { useTranslation } from 'react-i18next'
import { Route, Routes } from 'react-router'

import { AppLayout } from '@/components/layout/AppLayout'
import { pages } from '@/pages/lazyPages'

// 页面按路由懒加载(D-F8); 加载中的占位在 AppLayout 的 Suspense 里
const {
  AccountPage, DashboardPage, InventoryPage, MealPlansPage,
  NutritionPage, RecipeDetailPage, RecipesPage, ShoppingPage,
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

function App() {
  return (
    <>
      <SignedIn>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<DashboardPage />} />
            <Route path="inventory" element={<InventoryPage />} />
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