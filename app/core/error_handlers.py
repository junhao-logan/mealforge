"""框架报错 → 错误码(F12, I18N-4)。

FastAPI / Starlette 自己抛的 HTTPException(没带 token 的 401、未知路由 404、方法不对的 405)
detail 是英文字符串, 前端没法按语言翻译。这里注册一个全局处理器, 按状态码套上错误码,
响应格式与 AppError 相同: {"detail": {"code", "message", "params"}}。
码仍登记在 app/core/errors.py 的 ERROR_CODES(契约测试会扫到这里的用法)。
"""

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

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


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, _framework_http_error)
