// src/lib/localName.js
// 食材名按界面语言显示(I18N-3)。
//
// 接口同时给规范名 name 和译名 name_i18n({"en": ..., "zh": ...}); 后端不认语言, 由这里挑:
// 精确语言码(zh-CN)→ 基础语言码(zh)→ 规范名。与后端 app/ingredients/access.local_name 同一规则。
// 用户 / AI 新建的食材 name_i18n 为 {}, 自然退回 name(保持创建时的语言, I18N-1 边界)。

import i18n from '@/i18n'

export function localName(name, nameI18n, lng) {
    const lang = lng || i18n.language || 'en'
    const names = nameI18n || {}
    return names[lang] || names[lang.split('-')[0]] || name
}
