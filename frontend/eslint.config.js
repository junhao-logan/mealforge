import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import { defineConfig, globalIgnores } from 'eslint/config'

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{js,jsx}'],
    extends: [
      js.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      globals: globals.browser,
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    // react-hooks/set-state-in-effect 恢复默认级别(error): 取数已换成 React Query(D-F9), 12 处清零,
    // 以后再在 effect 里同步 setState 直接让 CI 失败(原降为 warn, 技术债 #18 ✅)
  },
  {
    // shadcn/ui 组件按官方写法同时导出组件和 variants(如 buttonVariants), 不改源码结构
    files: ['src/components/ui/**/*.{js,jsx}'],
    rules: { 'react-refresh/only-export-components': 'off' },
  },
])
