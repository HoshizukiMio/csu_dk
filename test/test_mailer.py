"""SMTP 邮件发送。"""
from __future__ import annotations

import io
import json
import smtplib
import ssl

import pytest
import structlog

from app import config as cfg
from app import log, mailer
from app.errors import UpstreamError


@pytest.fixture()
def log_output(monkeypatch):
    stream = io.StringIO()
    monkeypatch.setattr(log, "_logger", structlog.wrap_logger(structlog.PrintLogger(stream)))
    return stream


def _enable(monkeypatch, **updates):
    config = cfg.config.model_copy(update={
        "smtp_host": "smtp.example.com",
        "smtp_port": 465,
        "smtp_username": "mailer-user",
        "smtp_password": "smtp-secret-password",
        "smtp_security": "ssl",
        "mail_from": "HoshizukiMio <no-reply@hoshizukimio.moe>",
        **updates,
    })
    monkeypatch.setattr(cfg, "config", config)


def _capture_smtp(monkeypatch, *, refused: dict | None = None, fail_exc: Exception | None = None):
    captured: list[dict] = []

    class _FakeClient:
        def __init__(self, mode: str, host: str, port: int, timeout: int, context=None):
            self.record = {
                "mode": mode,
                "host": host,
                "port": port,
                "timeout": timeout,
                "context": context,
                "events": [],
                "login": None,
                "message": None,
                "from_addr": None,
                "to_addrs": None,
            }
            captured.append(self.record)

        def __enter__(self):
            if fail_exc is not None:
                raise fail_exc
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def ehlo(self):
            self.record["events"].append("ehlo")

        def starttls(self, context=None):
            self.record["events"].append("starttls")
            self.record["starttls_context"] = context

        def login(self, username: str, password: str):
            self.record["events"].append("login")
            self.record["login"] = (username, password)

        def send_message(self, msg, from_addr=None, to_addrs=None):
            self.record["events"].append("send_message")
            self.record["message"] = msg
            self.record["from_addr"] = from_addr
            self.record["to_addrs"] = to_addrs
            return refused or {}

    monkeypatch.setattr(
        mailer.smtplib, "SMTP_SSL",
        lambda host, port, timeout=None, context=None: _FakeClient("ssl", host, port, timeout, context),
    )
    monkeypatch.setattr(
        mailer.smtplib, "SMTP",
        lambda host, port, timeout=None: _FakeClient("plain", host, port, timeout),
    )
    return captured


def test_login_code_sends_over_smtp_ssl(monkeypatch):
    _enable(monkeypatch)
    captured = _capture_smtp(monkeypatch)

    result = mailer.send_login_code("user@example.com", "4<24242")

    assert result["sent"] is True
    assert len(result["id"]) == 32

    req = captured[0]
    assert req["mode"] == "ssl"
    assert req["host"] == "smtp.example.com"
    assert req["port"] == 465
    assert req["timeout"] == 15
    assert isinstance(req["context"], ssl.SSLContext)
    assert req["login"] == ("mailer-user", "smtp-secret-password")
    assert req["from_addr"] == "no-reply@hoshizukimio.moe"
    assert req["to_addrs"] == ["user@example.com"]

    msg = req["message"]
    assert msg["To"] == "user@example.com"
    assert msg["From"] == "HoshizukiMio <no-reply@hoshizukimio.moe>"
    assert msg["Subject"] == "【CSU打卡】登录验证码"
    assert msg["Message-ID"] == f"<{result['id']}@hoshizukimio.moe>"
    body = msg.get_content()
    assert "4&lt;24242" in body
    assert "4<24242" not in body
    assert "10 分钟内有效" in body
    assert "CSU打卡" in body
    assert "smtp-secret-password" not in body


def test_starttls_mode_upgrades_connection_before_login(monkeypatch):
    _enable(monkeypatch, smtp_port=587, smtp_security="starttls")
    captured = _capture_smtp(monkeypatch)

    result = mailer.send_login_code("user@example.com", "123456")

    assert result["sent"] is True
    req = captured[0]
    assert req["mode"] == "plain"
    assert req["port"] == 587
    assert req["events"] == ["ehlo", "starttls", "ehlo", "login", "send_message"]
    assert isinstance(req["starttls_context"], ssl.SSLContext)


def test_none_security_without_username_skips_tls_and_auth(monkeypatch):
    _enable(monkeypatch, smtp_port=1025, smtp_security="none", smtp_username="", smtp_password="")
    captured = _capture_smtp(monkeypatch)

    result = mailer.send_login_code("user@example.com", "654321")

    assert result["sent"] is True
    req = captured[0]
    assert req["mode"] == "plain"
    assert req["port"] == 1025
    assert req["events"] == ["send_message"]
    assert req["login"] is None


def test_credential_notice_sends_only_username_tail(monkeypatch):
    _enable(monkeypatch, mail_from="sender@hoshizukimio.moe")
    captured = _capture_smtp(monkeypatch)

    result = mailer.send_credential_invalid_notice("user@example.com", "7803250916")
    mailer.send_credential_invalid_notice("user@example.com", "")

    assert result["sent"] is True
    notice, empty = captured
    assert notice["message"]["From"] == "sender@hoshizukimio.moe"
    assert notice["message"]["Subject"] == "【CSU打卡】账号登录异常"
    notice_body = notice["message"].get_content()
    assert "学号尾号 0916" in notice_body
    assert "7803250916" not in notice_body
    assert "学号尾号" not in empty["message"].get_content()


@pytest.mark.parametrize("send_notice", [False, True], ids=["login-code", "credential-notice"])
def test_mail_errors_hide_upstream_details(monkeypatch, send_notice):
    _enable(monkeypatch)
    secret = "smtp-secret-password"
    _capture_smtp(monkeypatch, fail_exc=smtplib.SMTPAuthenticationError(535, f"auth failed: {secret}".encode()))

    send = (lambda: mailer.send_credential_invalid_notice("user@example.com", "12345678")) \
        if send_notice else (lambda: mailer.send_login_code("user@example.com", "424242"))

    with pytest.raises(UpstreamError) as exc:
        send()

    assert exc.value.message == "邮件发送失败，请稍后重试"
    assert secret not in str(exc.value)
    assert isinstance(exc.value.__cause__, smtplib.SMTPAuthenticationError)


def test_refused_recipient_raises_generic_failure(monkeypatch):
    _enable(monkeypatch)
    _capture_smtp(monkeypatch, refused={"user@example.com": (550, b"user@example.com rejected")})

    with pytest.raises(UpstreamError) as exc:
        mailer.send_login_code("user@example.com", "424242")

    assert exc.value.message == "邮件发送失败，请稍后重试"
    assert "user@example.com" not in str(exc.value)
    assert exc.value.__cause__ is None


@pytest.mark.parametrize("send_notice", [False, True], ids=["login-code", "credential-notice"])
def test_success_logs_hide_mail_recipient_and_content(monkeypatch, log_output, capsys, send_notice):
    _enable(monkeypatch)
    _capture_smtp(monkeypatch)

    if send_notice:
        result = mailer.send_credential_invalid_notice("user@example.com", "8301210402")
    else:
        result = mailer.send_login_code("user@example.com", "424242")

    text = log_output.getvalue() + capsys.readouterr().out
    for secret in ("user@example.com", "8301210402", "424242", "smtp-secret-password"):
        assert secret not in text
    row = json.loads(log_output.getvalue())
    assert row["event"] == ("mail.credential_invalid_sent" if send_notice else "mail.verification_code_sent")
    assert row["email"] == "***"
    assert row["message_id"] == result["id"]


def test_debug_code_is_explicit_and_hides_recipient(log_output, capsys):
    result = mailer.send_login_code("user@example.com", "424242")

    assert result == {"sent": False, "dev_code": "424242"}
    text = capsys.readouterr().out
    assert "本地调试验证码" in text
    assert "424242" in text
    assert "user@example.com" not in text + log_output.getvalue()
    assert "424242" not in log_output.getvalue()


def test_unconfigured_notice_logs_without_recipient(log_output, capsys):
    assert mailer.send_credential_invalid_notice("user@example.com", "8301210402") == {"sent": False}
    row = json.loads(log_output.getvalue())
    assert row["event"] == "mail.credential_invalid_skipped"
    assert row["email"] == "***"
    assert capsys.readouterr().out == ""


def test_parse_mail_from_keeps_display_name():
    assert cfg.parse_mail_from("HoshizukiMio <no-reply@hoshizukimio.moe>") == cfg.MailAddress(
        name="HoshizukiMio", email="no-reply@hoshizukimio.moe",
    )
    assert cfg.parse_mail_from("sender@hoshizukimio.moe") == cfg.MailAddress(
        name="", email="sender@hoshizukimio.moe",
    )
