// src/lib/receiptDraft.js —— 小票确认页的纯逻辑(I27)
//
// 后端 POST /receipts/parse 给草稿(ReceiptDraft), 用户在确认页改完, 这里拼成 POST /receipts 的请求体。
// 抽成纯函数: 页面只管显示和改状态, 规则(默认勾哪些、能不能提交、带回哪些字段)集中在这里。
//
// 每个食物行的「选择」choice:
//   数字        = 已有食材的 id(候选或搜索选中的)
//   NEW         = 建成新食物(用草稿里的 new_ingredient, 确认时后端查重 → USDA → AI 估算)
//   null        = 还没选
// 新食物按克建(D-AI10), 所以只给克系单位; 知道整包净重的品牌商品再加「盒」/「瓶」(1 盒 = 整包, 排第一)。

export const NEW = 'new'
export const NEW_FOOD_UNITS = ['g', 'kg', 'lb', 'oz']
export const PACKAGE_UNIT = '盒'
const GRAMS_PER = { g: 1, kg: 1000, lb: 453.592, oz: 28.3495 }

// 有把握的(名字对上 / AI 从清单里挑的)默认勾上; 库里没有的默认建成新食物, 也勾上
// (Logan 2026-12-28 改: 名字基本都认得对, 不想要的点「不加入」)。连名字都没认出来的不勾
const CONFIDENT = new Set(['high', 'medium'])

export function isConfident(line) {
    return CONFIDENT.has(line.confidence)
}

// 草稿行 → 确认页状态。key 用下标: 草稿不会增删行
export function initLines(draft) {
    return draft.lines.map((ln, i) => {
        const base = { key: i, raw: ln }
        if (ln.kind !== 'food') return base
        const confident = isConfident(ln) && !ln.vague     // 只写了大类(「SPICE」): 等用户选(I32)
        // 低把握也先放上最像的那个(或「新食物」), 只是不勾
        const choice = ln.ingredient_id ?? (ln.new_ingredient ? NEW : null)
        const named = Object.values(ln.names || {}).some(Boolean)
        return {
            ...base,
            checked: ln.vague ? false : choice === NEW ? named || confident : confident && choice != null,
            choice,
            picked: null,                  // 搜索选中的食材(不在候选里时)
            // 「建成新食物」用的名字: 草稿给的, 或用户在搜索框里输入后点「建成新食物」
            newIngredient: ln.new_ingredient || null,
            amount: ln.amount != null ? String(Number(ln.amount)) : '',
            unit: ln.unit || (choice === NEW ? 'g' : null),
            location: ln.location || 'fridge',
            expiresAt: ln.expires_at || '',
        }
    })
}

// 当前选中的食材对象(候选 / 搜索选中的); 新食物和没选返回 null
export function chosenIngredient(line) {
    if (line.choice == null || line.choice === NEW) return null
    if (line.picked?.id === line.choice) return line.picked
    return (line.raw.candidates || []).find((c) => c.id === line.choice) || null
}

// 某一选择下可用的单位
export function unitsFor(line) {
    if (line.choice === NEW) {
        const pkg = packageUnitOf(line)
        return pkg ? [pkg, ...NEW_FOOD_UNITS] : NEW_FOOD_UNITS
    }
    const ing = chosenIngredient(line)
    return ing?.allowed_units?.length ? ing.allowed_units : ['g']
}

// 换选择: 单位还能用就保留量; 不能用就换成第一个单位并清空量(量的意思变了, 要用户重填)。
// 换了就勾上: 用户主动选了, 说明要入库。extra: { picked } 或 { newIngredient }
// 记下换之前的样子(prev): 再点一下选中的那个就退回去(Logan 2026-12-28)
export function withChoice(line, choice, extra = {}) {
    const before = { ...line }
    delete before.prev                  // 只记一层
    const next = { ...line, ...extra, choice, checked: true, prev: before }
    const units = unitsFor(next)
    if (!units.includes(next.unit)) {
        next.unit = units[0]
        next.amount = ''
    }
    return next
}

// 选中搜到的商品(I32): 名字、营养、包装大小一起带上; 知道整包多重就按「几盒」入库
export function withProduct(line, product) {
    const next = withChoice(line, NEW, { newIngredient: product, autoIngredient: null, foodForm: null })
    if (!product.package_grams) return next
    const n = Number(line.raw.quantity)
    return { ...next, unit: product.package_unit || PACKAGE_UNIT, amount: String(Number.isInteger(n) && n > 0 ? n : 1) }
}

// 用户用铅笔改新食物(I29)。form: { name, serving, calories, protein, carbs, fat } 都是输入框的字符串,
// 营养按包装的「每份」填, 这里换算成每 100 g。返回 { line } 或 { error: i18n key }。
//   · pack = 1 盒 / 瓶 / 包多少克(知道整包净重时才有)
//   · 营养预先填好系统给的(nutritionForm); 没动过或清空 = 用系统给的, 来源不变
//   · autoIngredient 记住系统给的那份, 反复改都从它出发
const NUTRIENTS = ['calories', 'protein', 'carbs', 'fat']
const NUTRITION_FIELDS = ['serving', ...NUTRIENTS]
const str = (v) => (v == null ? '' : String(Number(Number(v).toFixed(2))))

// 系统给的营养(USDA / AI)按一份填好: 按包 / 盒 / 瓶入库 = 一包, 按重量 = 100 g(同 I33)
export function nutritionForm(line) {
    const { per100g } = line.autoIngredient || line.newIngredient
    const pack = line.newIngredient.package_grams // 用户改过包装大小就按改后的
    if (per100g?.calories == null) return Object.fromEntries(NUTRITION_FIELDS.map((k) => [k, '']))
    const serving = pack && line.unit === packageUnitOf(line) ? Number(pack) : 100
    return {
        serving: str(serving),
        ...Object.fromEntries(NUTRIENTS.map((k) => [
            k, per100g[k] == null ? '' : str(Number(per100g[k]) * serving / 100),
        ])),
    }
}

// 用户动过营养没有(base = 打开编辑框那一刻的 nutritionForm): 和系统给的一样 = 没动(换算过的数存回去会有误差, 来源也会变成「你填的」)
export function nutritionEdited(form, base) {
    return NUTRITION_FIELDS.some((k) => String(form[k] ?? '').trim() !== base[k])
}

export function per100From(form) {
    if (NUTRIENTS.every((k) => String(form[k] ?? '').trim() === '')) return { per100g: null }
    const serving = Number(form.serving)
    if (!(serving > 0)) return { error: 'receipt.errServing' }
    if (String(form.calories).trim() === '') return { error: 'receipt.errCalories' }
    const per100g = {}
    for (const k of NUTRIENTS) {
        const s = String(form[k] ?? '').trim()
        const n = s === '' ? null : Math.round((Number(s) * 100 / serving) * 100) / 100
        if (n != null && !(n >= 0 && n <= (k === 'calories' ? 900 : 100))) return { error: 'receipt.errPer100' }
        per100g[k] = n
    }
    // 三大营养加起来不可能超过总重(留一点四舍五入的余地)
    if ((per100g.protein ?? 0) + (per100g.carbs ?? 0) + (per100g.fat ?? 0) > 110) return { error: 'receipt.errPer100' }
    return { per100g }
}

export function withFoodEdit(line, form, lang, base = nutritionForm(line)) {
    const name = form.name.trim()
    if (!name) return { error: 'ingredient.errName' }
    const { per100g, error } = nutritionEdited(form, base) ? per100From(form) : { per100g: null }
    if (error) return { error }
    const pack = Number(form.pack)
    if (line.newIngredient.package_grams && !(pack > 0 && pack < 100000)) return { error: 'receipt.errPack' }
    const auto = line.autoIngredient || line.newIngredient
    const ni = { ...auto }
    if (name !== localNameOf(auto, lang)) {
        // 旧译名说的可能是另一种叫法, 只留用户写的; 营养仍按改名前的英文名查
        ni.name = name
        ni.names = { [lang]: name }
        if (auto.usda_description) ni.usda_name = auto.names?.en || auto.name
    }
    // 一瓶 / 一包多大(液体 1 ml ≈ 1 g): 用户改过就不再是估算
    if (auto.package_grams && pack !== Number(auto.package_grams)) {
        ni.package_grams = pack
        ni.package_estimated = false
    }
    if (per100g) {
        Object.assign(ni, { per100g, manual_nutrition: true, fdc_id: null, usda_description: null })
        delete ni.usda_name
    }
    return { line: { ...line, newIngredient: ni, autoIngredient: auto, foodForm: per100g ? form : null } }
}

export function localNameOf(ni, lang) {
    return ni.names?.[lang] || ni.name
}

// 新食物换单位: 按克换算填好的量(1 盒 → 623 克), 不让「1」从 1 盒变成 1 克; 换不了就原样
export function packageUnitOf(line) {
    const ni = line.newIngredient
    return ni?.package_grams ? ni.package_unit || PACKAGE_UNIT : null
}

export function withNewFoodUnit(line, unit) {
    const pkg = packageUnitOf(line)
    const per = (u) => (pkg && u === pkg ? Number(line.newIngredient.package_grams) : GRAMS_PER[u])
    const from = per(line.unit), to = per(unit), n = Number(line.amount)
    if (!line.amount || !(n > 0) || !from || !to) return { ...line, unit }
    return { ...line, unit, amount: String(Math.round((n * from / to) * 100) / 100) }
}

// 再点一下已选中的: 退回点之前的样子; 没有「之前」(草稿预选的)就变成没选、不入库
export function undoChoice(line) {
    if (line.prev) return line.prev
    return { ...line, choice: null, checked: false }
}

// 「不加入」: 折叠成一行, 不入库(仍记账); 撤销回到点之前是否入库
export function skipLine(line) {
    return { ...line, skipped: true, checkedBeforeSkip: line.checked, checked: false }
}
export function unskipLine(line) {
    return { ...line, skipped: false, checked: Boolean(line.checkedBeforeSkip) }
}

// 勾选的食物行是否填完整; 返回错误 key(i18n)或 null
export function lineError(line) {
    if (line.raw.kind !== 'food' || !line.checked) return null
    if (line.choice == null) return 'receipt.errPick'
    const n = Number(line.amount)
    if (!line.amount || !Number.isFinite(n) || n <= 0) return 'receipt.errAmount'
    return null
}

export function checkedCount(lines) {
    return lines.filter((l) => l.raw.kind === 'food' && l.checked).length
}

function money(v) {
    if (v === '' || v == null) return null
    const n = Number(v)
    return Number.isFinite(n) ? n : null
}

// 确认页状态 → POST /receipts 请求体。所有行都带上(记账用), 只有勾选的食物行带 stock_in
export function buildPayload(draft, header, lines, source) {
    return {
        store_name: header.storeName.trim() || null,
        purchased_at: header.purchasedAt || null,
        currency: draft.currency || null,
        subtotal: draft.subtotal ?? null,
        tax: draft.tax ?? null,
        total: money(header.total),
        source,
        ai_log_id: draft.ai_log_id,
        lines: lines.map(({ raw, ...st }) => {
            const out = {
                raw_text: raw.raw_text,
                kind: raw.kind,
                quantity: raw.quantity ?? null,
                unit_price: raw.unit_price ?? null,
                total_price: raw.total_price ?? null,
                stock_in: null,
                prediction: raw.kind === 'food' ? raw.prediction ?? null : null,
            }
            if (raw.kind === 'food' && st.checked) {
                const isNew = st.choice === NEW
                out.stock_in = {
                    ingredient_id: isNew ? null : st.choice,
                    new_ingredient: isNew ? st.newIngredient : null,
                    input_amount: Number(st.amount),
                    input_unit: st.unit,
                    expires_at: st.expiresAt || null,
                    location: st.location || null,
                }
            }
            return out
        }),
    }
}

// 金额显示: 有币种用本地写法($11.99), 没有就两位小数
export function fmtMoney(v, currency, lng) {
    if (v == null || v === '') return ''
    const n = Number(v)
    if (!Number.isFinite(n)) return ''
    if (currency) {
        try {
            return new Intl.NumberFormat(lng, { style: 'currency', currency }).format(n)
        } catch { /* 不认识的币种: 退回数字 */ }
    }
    return n.toFixed(2)
}

// 从库存页选好的文件交给确认页: 放模块变量里(File 不适合放进路由 state / sessionStorage)
let pendingFiles = null
export function setPendingFiles(files) { pendingFiles = files }
export function hasPendingFiles() { return pendingFiles != null }
export function takePendingFiles() {
    const f = pendingFiles
    pendingFiles = null
    return f
}

// 识别结果存进 sessionStorage: 刷新页面不用重新识别(每次识别都占每天的次数)
const DRAFT_KEY = 'mf_receipt_draft'
export function saveDraft(value) {
    try { sessionStorage.setItem(DRAFT_KEY, JSON.stringify(value)) } catch { /* 存不了就算了 */ }
}
export function loadDraft() {
    try { return JSON.parse(sessionStorage.getItem(DRAFT_KEY)) } catch { return null }
}
export function clearDraft() {
    try { sessionStorage.removeItem(DRAFT_KEY) } catch { /* 同上 */ }
}
