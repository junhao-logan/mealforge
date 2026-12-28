// src/lib/receiptImage.js —— 上传前把小票照片缩小(I27)
//
// iPhone 原图 3–5 MB, 缩到最长边 1600 像素的 JPEG 约 300 KB: 上传快, 也不会碰到后端 8 MB 上限。
// 实测(I26)1600 像素和原图识别结果一样。PDF 和解码失败的图片原样上传(后端会再判断类型)。
// <img> 解码会按 EXIF 方向转正(现代浏览器默认 image-orientation: from-image), 画到 canvas 上就是正的。

const MAX_SIDE = 1600
const QUALITY = 0.85

function loadImage(file) {
    return new Promise((resolve, reject) => {
        const url = URL.createObjectURL(file)
        const img = new Image()
        img.onload = () => { URL.revokeObjectURL(url); resolve(img) }
        img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('decode failed')) }
        img.src = url
    })
}

export async function prepareReceiptFile(file) {
    if (!file.type.startsWith('image/')) return file
    try {
        const img = await loadImage(file)
        const scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight))
        const w = Math.round(img.naturalWidth * scale)
        const h = Math.round(img.naturalHeight * scale)
        const canvas = document.createElement('canvas')
        canvas.width = w
        canvas.height = h
        canvas.getContext('2d').drawImage(img, 0, 0, w, h)
        const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', QUALITY))
        if (!blob || blob.size >= file.size) return file   // 已经很小(截图)就不用转
        return new File([blob], 'receipt.jpg', { type: 'image/jpeg' })
    } catch {
        return file
    }
}
