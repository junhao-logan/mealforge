// scripts/bundle-report.mjs —— 每个页面「首屏要下载的 JS」(原始 / gzip), 拆包前后对比用(D-F8)。
//
// 用法(frontend/ 下):
//   VITE_CLERK_PUBLISHABLE_KEY=pk_test_xxx npx vite build --manifest
//   node scripts/bundle-report.mjs [--json out.json]
//
// 算法: 从 Vite 构建清单出发, 入口 + 它静态 import 的 chunk = 登录页首屏;
// 某页面首屏 = 上面那些 + 该页面动态 chunk 及其静态依赖(浏览器打开该路由时必须下载的)。
// 只算 JS(CSS 是单独一个文件, 拆包不影响)。gzip 用 level 9 近似 CDN 压缩。
import { readFileSync, writeFileSync } from 'node:fs'
import { gzipSync } from 'node:zlib'

const DIST = new URL('../dist/', import.meta.url)
const manifest = JSON.parse(readFileSync(new URL('.vite/manifest.json', DIST)))

const sizeCache = new Map()
function size(file) {
    if (!sizeCache.has(file)) {
        const buf = readFileSync(new URL(file, DIST))
        sizeCache.set(file, { raw: buf.length, gzip: gzipSync(buf, { level: 9 }).length })
    }
    return sizeCache.get(file)
}

function closure(key, seen = new Set()) {
    if (seen.has(key)) return seen
    seen.add(key)
    for (const dep of manifest[key].imports ?? []) closure(dep, seen)
    return seen
}

function total(keys) {
    let raw = 0, gzip = 0
    for (const k of keys) {
        const file = manifest[k].file
        if (!file.endsWith('.js')) continue
        const s = size(file)
        raw += s.raw
        gzip += s.gzip
    }
    return { raw, gzip }
}

const entryKey = Object.keys(manifest).find((k) => manifest[k].isEntry)
const base = closure(entryKey)
const rows = [{ page: '(登录页 / 入口)', ...total(base) }]
for (const [key, chunk] of Object.entries(manifest)) {
    if (!chunk.isDynamicEntry || !key.startsWith('src/pages/')) continue
    rows.push({ page: key.replace('src/pages/', '').replace('.jsx', ''), ...total(closure(key, new Set(base))) })
}
const all = total(Object.keys(manifest))
const kb = (n) => (n / 1000).toFixed(1)

console.log('| 页面 | 首屏 JS (kB) | gzip (kB) |')
console.log('|---|---:|---:|')
for (const r of rows) console.log(`| ${r.page} | ${kb(r.raw)} | ${kb(r.gzip)} |`)
console.log(`| (全部 JS 合计) | ${kb(all.raw)} | ${kb(all.gzip)} |`)

const i = process.argv.indexOf('--json')
if (i > 0) {
    const files = Object.fromEntries(
        Object.values(manifest).filter((c) => c.file.endsWith('.js')).map((c) => [c.file, size(c.file)]),
    )
    writeFileSync(process.argv[i + 1], JSON.stringify({ rows, all, files }, null, 2))
}
