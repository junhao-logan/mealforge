// src/components/receipt/ReceiptFilePicker.jsx —— 选小票照片 / PDF(I27)
// 库存页的「扫小票」按钮(compact)和确认页的大选择框共用。单独放一个文件: 库存页引用它不会把确认页一起打包进来。
import { Camera } from 'lucide-react'
import { useTranslation } from 'react-i18next'

const ACCEPT = 'image/*,application/pdf'

// 选照片 / PDF, 可以多选: 长订单截了几张图就一起选(I35)。onFiles 收到数组。iPhone 上点了会让用户选「拍照 / 照片图库 / 文件」
export function ReceiptFilePicker({ onFiles, compact = false }) {
    const { t } = useTranslation()
    const input = (
        <input
            type="file"
            accept={ACCEPT}
            multiple
            className="hidden"
            onChange={(e) => {
                const files = [...(e.target.files || [])]     // 先拷出来: 下一行会清空它
                e.target.value = ''           // 同一批文件再选一次也能触发
                if (files.length) onFiles(files)
            }}
        />
    )
    if (compact) {
        return (
            <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700 hover:bg-slate-50">
                <Camera className="h-4 w-4" /> {t('receipt.scan')}
                {input}
            </label>
        )
    }
    return (
        <label className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed border-slate-300 bg-white px-6 py-12 text-slate-600 hover:bg-slate-50">
            <Camera className="h-10 w-10 text-slate-400" />
            <span className="font-medium">{t('receipt.pick')}</span>
            {input}
        </label>
    )
}
