// src/components/common/SrcBtn.jsx
// 二选一的分段按钮(AI 生成弹窗的「食材来源 / 菜谱来源」共用)
export function SrcBtn({ active, onClick, children }) {
    return (
        <button
            type="button"
            className={`rounded-md border px-3 py-1.5 text-sm ${active
                ? 'border-slate-900 bg-slate-900 text-white'
                : 'border-slate-300 text-slate-600 hover:bg-slate-50'
                }`}
            onClick={onClick}
        >
            {children}
        </button>
    )
}
