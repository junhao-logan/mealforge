"""诊断输出进公开日志: 不能带出主机名或密码。"""
from app.ops.redis_check import classify, describe_url, report

URL = "rediss://default:s3cretpw@known-host-1.upstash.io:6379"


def test_describe_url():
    assert all(describe_url(URL).values())
    assert describe_url(URL.replace("rediss", "redis"))["tls_scheme"] is False
    assert describe_url(URL.replace("s3cretpw", "********"))["password_not_masked"] is False
    assert describe_url(f'"{URL}"')["no_spaces_or_quotes"] is False
    assert describe_url(URL.replace("6379", "port")) == {"parses": False}


async def test_report_never_prints_host_or_password(capsys, monkeypatch):
    class Broken:
        async def ping(self):
            raise ConnectionError(
                "Error -2 connecting to known-host-1.upstash.io:6379. Name or service not known.")

    async def instant(_seconds):
        return None
    monkeypatch.setattr("app.ops.redis_check.asyncio.sleep", instant)
    monkeypatch.setattr("app.ops.redis_check.socket.getaddrinfo", lambda *a: [])
    assert await report(Broken(), URL) is False
    out = capsys.readouterr().out
    assert "host not found" in out
    assert "known-host" not in out and "s3cretpw" not in out


def test_classify():
    assert classify(Exception("WRONGPASS invalid username-password pair")) == "wrong password"
    assert classify(TimeoutError()) == "timeout"
