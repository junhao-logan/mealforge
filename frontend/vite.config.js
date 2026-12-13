import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath, URL } from 'node:url'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    rolldownOptions: {
      output: {
        // 第三方库单独成 chunk(D-F8): 只改业务代码再部署时这些文件名(hash)不变,
        // 回访用户直接用浏览器缓存。只分首屏必需的几组; 其余库(UI 组件、图标)留给默认拆分,
        // 跟着用到它们的页面走, 不进首屏。
        codeSplitting: {
          groups: [
            { name: 'react', test: /node_modules[\\/](react|react-dom|scheduler|react-router)[\\/]/, priority: 30 },
            { name: 'clerk', test: /node_modules[\\/]@clerk[\\/]/, priority: 20 },
            // React Query(D-F9): 所有页面都用, 版本稳定, 单独一个 chunk 长期缓存
            { name: 'query', test: /node_modules[\\/]@tanstack[\\/]/, priority: 15 },
            { name: 'i18n', test: /node_modules[\\/](i18next|react-i18next)[\\/]|src[\\/]i18n[\\/]/, priority: 10 },
            { name: 'shared', test: /node_modules[\\/](lucide-react|clsx|tailwind-merge|class-variance-authority)[\\/]|src[\\/]lib[\\/]utils\.js$/, priority: 5 },
          ],
        },
      },
    },
  },
  resolve: {
    alias: {
      // @ 指向 src/ —— shadcn 组件之间用 @/components 互相引用, 必须配
      // 用 import.meta.url: 配置文件是 ES module, __dirname 在 ESM 里并不存在(Vite 恰好兜底)
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
})