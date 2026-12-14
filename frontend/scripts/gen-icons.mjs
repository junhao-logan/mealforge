// scripts/gen-icons.mjs —— 从 scripts/icons/icon.svg 生成 PWA / iOS 图标 PNG(D-F10)
// 运行: cd frontend && node scripts/gen-icons.mjs
// 需要能 import 'playwright'(本机装过 Playwright + Chromium 即可, 不进项目依赖: 图标很少改)
import { readFile, writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { fileURLToPath, URL } from 'node:url'

// 用 require 而不是 import: require 认 NODE_PATH, 全局装的 Playwright 也能找到
const { chromium } = createRequire(import.meta.url)('playwright')

const src = fileURLToPath(new URL('./icons/icon.svg', import.meta.url))
const out = (name) => fileURLToPath(new URL(`../public/${name}`, import.meta.url))

// 图标都是满版方形 + 不透明背景: iOS 会把透明部分填黑, 圆角由系统裁。
// 主体在中心 60% 以内, 同一张图也满足 Android maskable 的安全区(中心 80% 圆)。
const TARGETS = [
    ['apple-touch-icon.png', 180],
    ['pwa-192.png', 192],
    ['pwa-512.png', 512],
]

const svg = await readFile(src, 'utf8')
const browser = await chromium.launch()
try {
    for (const [name, size] of TARGETS) {
        const page = await browser.newPage({ viewport: { width: size, height: size }, deviceScaleFactor: 1 })
        await page.setContent(
            `<style>html,body{margin:0}svg{display:block;width:${size}px;height:${size}px}</style>${svg}`,
        )
        await writeFile(out(name), await page.screenshot({ type: 'png', omitBackground: false }))
        await page.close()
        console.log(`✓ public/${name} (${size}×${size})`)
    }
} finally {
    await browser.close()
}
