"""框架报错 → 错误码(F12, I18N-4)。

FastAPI / Starlette 自己抛的 HTTPException(没带 token 的 401、未知路由 404、方法不对的 405)
detail 是英文字符串, 前端没法按语言翻译。这里注册一个全局处理器, 按状态码套上错误码,
响应格式与 AppError 相同: {"detail": {"code", "message", "params"}}。
码仍登记在 app/core/errors.py 的 ERROR_CODES(契约测试会扫到这里的用法)。

未捕获异常 → 500 错误码(F13, I18N-6)。
Starlette 的 ServerErrorMiddleware 永远在最外层(CORS 外面), 它返回的纯文本 500 没有 CORS 头,
浏览器直接丢掉响应体, 前端只看到 "Failed to fetch"。这里在 CORS 内层加一个兜底中间件,
接住路由里漏出来的异常: 记完整堆栈 + request_id, 返回同格式的 server.internal_error。
"""

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

# 框架字符串报错 → 错误码(F12)。没列的状态码走 http.error 兜底。
FRAMEWORK_ERROR_CODES: dict[int, str] = {
    401: "auth.not_authenticated",
    404: "http.not_found",
    405: "http.method_not_allowed",
}


async def _framework_http_error(request: Request, exc: StarletteHTTPException) -> Response:
    """所有 HTTPException 的统一出口。

    - detail 已是 {code, ...}(AppError): 交给 FastAPI 默认处理器, 行为不变。
    - detail 是字符串(框架自己抛的): 按状态码套错误码, 原英文串留作 message 兜底。
    两种情况都保留原响应头(401 的 WWW-Authenticate、405 的 Allow)。
    注册在 Starlette 的 HTTPException 上: 路由 404 / 405 是 Starlette 抛的, 不是 FastAPI 子类。
    """
    if isinstance(exc.detail, dict) and "code" in exc.detail:
        return await http_exception_handler(request, exc)

    code = FRAMEWORK_ERROR_CODES.get(exc.status_code, "http.error")
    params = {"status": exc.status_code} if code == "http.error" else {}
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": {"code": code, "message": str(exc.detail), "params": params}},
        headers=exc.headers,
    )


def _error_body(*, code: str, message: str, params: dict) -> dict:
    return {"detail": {"code": code, "message": message, "params": params}}


class UnhandledErrorMiddleware:
    """未捕获异常的兜底出口(F13)。必须挂在 CORSMiddleware 内层, 500 才带得上 CORS 头。

    纯 ASGI 实现(不用 BaseHTTPMiddleware): 不包装请求体、不影响以后的流式响应。
    - 响应还没开始发: 记日志(带 request_id 与完整堆栈), 返回 500 JSON。
    - 响应已经开始发(流式接口中途出错): 头已发出改不了, 原样抛给外层的 ServerErrorMiddleware。
    message 只放通用英文, 不回传异常原文, 免得把内部信息漏给客户端。
    HTTPException / AppError 在更内层的 ExceptionMiddleware 已处理, 不会走到这里。
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            if response_started:
                raise
            # 8 位短 id: 用户报错时截图里有它, 在日志里一搜就能定位到这条堆栈
            request_id = uuid.uuid4().hex[:8]
            logger.exception(
                "Unhandled error request_id=%s %s %s",
                request_id, scope.get("method"), scope.get("path"),
            )
            response = JSONResponse(
                status_code=500,
                content=_error_body(
                    code="server.internal_error",
                    message="Internal server error",
                    params={"request_id": request_id},
                ),
            )
            await response(scope, receive, send)


def install_error_handlers(app: FastAPI) -> None:
    """注册错误出口。必须在 add_middleware(CORSMiddleware) 之前调用:
    后加的中间件在外层, 先加的兜底中间件才会落在 CORS 里面。"""
    app.add_exception_handler(StarletteHTTPException, _framework_http_error)
    app.add_middleware(UnhandledErrorMiddleware)
