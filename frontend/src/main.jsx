import { ClerkProvider } from '@clerk/clerk-react'
import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'

import App from './App.jsx'
import './i18n'
import './index.css'
import { queryClient } from './lib/queryClient'

// 部署后旧标签页的保护(D-F8): Cloudflare Pages 只保留最新版本的文件, 旧页面再去拉
// 旧文件名的页面 chunk 会 404 → 白屏。捕获 Vite 的加载失败, 刷新一次拿新版本;
// 10 秒内不重复刷新, 防止真的离线 / 文件真不存在时无限循环(那时让错误照常抛出)。
const RELOAD_KEY = 'mf_chunk_reload_at'
window.addEventListener('vite:preloadError', (event) => {
  let last = 0
  try { last = Number(sessionStorage.getItem(RELOAD_KEY)) || 0 } catch { /* 隐私模式 */ }
  if (Date.now() - last < 10_000) return
  try { sessionStorage.setItem(RELOAD_KEY, String(Date.now())) } catch { /* 隐私模式 */ }
  event.preventDefault()
  window.location.reload()
})

const PUBLISHABLE_KEY = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY
if (!PUBLISHABLE_KEY) {
  throw new Error('Missing Publishable Key: 检查 frontend/.env.local 里的 VITE_CLERK_PUBLISHABLE_KEY')
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ClerkProvider publishableKey={PUBLISHABLE_KEY} afterSignOutUrl="/">
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>
    </ClerkProvider>
  </StrictMode>,
)