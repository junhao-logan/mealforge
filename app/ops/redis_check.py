"""只读诊断: 线上的 REDIS_URL 连不连得上, 连不上时说明像是哪种问题。

输出在公开的 Actions 日志里: 只打印「是 / 否」和错误类别, 绝不打印地址、主机名、密码或异常原文。
"""
from __future__ import annotations

import asyncio
import socket
from urllib.parse import urlsplit

from redis.asyncio import Redis


def describe_url(url: str) -> dict[str, bool]:
    """地址格式检查, 每一项 True = 正常。"""
    try:
        parts = urlsplit(url.strip())
        host, port, password = parts.hostname or "", parts.port, parts.password or ""
    except ValueError:                      # 端口不是数字等
        return {"parses": False}
    return {
        "parses": True,
        "no_spaces_or_quotes": not any(c in url for c in " \t\r\n\"'"),
        "tls_scheme": parts.scheme == "rediss",
        "upstash_host": host.endswith(".upstash.io"),
        "port_6379": port == 6379,
        "has_password": bool(password),
        "password_not_masked": "*" not in password and "•" not in password,
    }


def classify(exc: BaseException) -> str:
    """异常 → 类别(不含原文: 原文带主机名)。"""
    text = f"{type(exc).__name__} {exc}".lower()
    if "name or service" in text or "nodename" in text or "name resolution" in text:
        return "host not found"
    if "wrongpass" in text or "noauth" in text or "authentication" in text or "password" in text:
        return "wrong password"
    if "ssl" in text or "tls" in text:
        return "tls problem"
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if "connection closed" in text or "reset" in text:
        return "connection closed (often missing TLS)"
    if "refused" in text:
        return "refused"
    return type(exc).__name__


async def report(client: Redis, url: str) -> bool:
    for key, ok in describe_url(url).items():
        print(f"redis url {key}: {ok}")
    try:
        await asyncio.to_thread(socket.getaddrinfo, urlsplit(url.strip()).hostname, 6379)
        print("redis host resolves: True")
    except (OSError, ValueError, UnicodeError):
        print("redis host resolves: False")
    for attempt in range(3):
        try:
            await client.ping()
            print("redis: ok")
            return True
        except Exception as e:  # noqa: BLE001 —— 诊断: 只报类别
            print(f"redis: FAILED (try {attempt + 1}) {classify(e)}")
            await asyncio.sleep(1)
    return False
