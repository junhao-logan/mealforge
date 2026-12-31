// src/lib/dialogFocus.js
// 传给 DialogContent 的 initialFocus: 触屏上打开弹窗时聚焦弹窗本身而不是输入框, 否则键盘弹出来挡住下面的字段;
// 鼠标设备照默认聚焦第一个输入框。
// 弹窗由页面 state 打开(没有 DialogTrigger), Base UI 不一定知道是触屏点开的, 所以自己判断。
export function focusUnlessTouch() {
    if (!window.matchMedia('(pointer: coarse)').matches) return true
    return document.querySelector('[data-slot="dialog-content"]') ?? false
}
