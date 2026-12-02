"""SMTP 事务邮件；未配置时提供本地调试验证码。"""
from __future__ import annotations

import smtplib
import ssl
import uuid
from email.message import EmailMessage
from email.utils import formataddr, formatdate
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import config as cfg
from .errors import UpstreamError
from .log import log_event

VERIFICATION_CODE_SUBJECT = "【CSU打卡】登录验证码"
CREDENTIAL_INVALID_SUBJECT = "【CSU打卡】账号登录异常"
SCHEDULE_RESET_SUBJECT = "【CSU打卡】打卡时间已调整"
TIMEOUT_SECONDS = 15
_ENV = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(["html"]),
)


def mailer_enabled() -> bool:
    return bool(cfg.config.smtp_host and cfg.config.mail_from)


def credential_invalid_notice_enabled() -> bool:
    return mailer_enabled()


def _render(name: str, **context: object) -> str:
    return _ENV.get_template(f"mail/{name}.html").render(**context)


def _build_message(recipient: str, subject: str, html_body: str) -> tuple[EmailMessage, str, str]:
    sender = cfg.parse_mail_from(cfg.config.mail_from)
    from_header = formataddr((sender.name, sender.email)) if sender.name else sender.email
    domain = sender.email.rsplit("@", 1)[-1]
    message_id = uuid.uuid4().hex

    msg = EmailMessage()
    msg["From"] = from_header
    msg["To"] = recipient
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = f"<{message_id}@{domain}>"
    msg.set_content(html_body, subtype="html", charset="utf-8")
    return msg, sender.email, message_id


def _deliver(msg: EmailMessage, sender_email: str, recipient: str) -> None:
    security = cfg.config.smtp_security
    ssl_context = ssl.create_default_context() if security in {"ssl", "starttls"} else None
    try:
        if security == "ssl":
            with smtplib.SMTP_SSL(
                cfg.config.smtp_host,
                cfg.config.smtp_port,
                timeout=TIMEOUT_SECONDS,
                context=ssl_context,
            ) as client:
                if cfg.config.smtp_username:
                    client.login(cfg.config.smtp_username, cfg.config.smtp_password)
                refused = client.send_message(msg, from_addr=sender_email, to_addrs=[recipient])
        else:
            with smtplib.SMTP(
                cfg.config.smtp_host,
                cfg.config.smtp_port,
                timeout=TIMEOUT_SECONDS,
            ) as client:
                if security == "starttls":
                    client.ehlo()
                    client.starttls(context=ssl_context)
                    client.ehlo()
                if cfg.config.smtp_username:
                    client.login(cfg.config.smtp_username, cfg.config.smtp_password)
                refused = client.send_message(msg, from_addr=sender_email, to_addrs=[recipient])
    except (smtplib.SMTPException, OSError) as error:
        raise UpstreamError("邮件发送失败，请稍后重试") from error

    if refused:
        raise UpstreamError("邮件发送失败，请稍后重试")


def _send(email: str, subject: str, body: str) -> dict:
    msg, sender_email, message_id = _build_message(email, subject, body)
    _deliver(msg, sender_email, email)
    return {"sent": True, "id": message_id}


def send_login_code(email: str, code: str) -> dict:
    if not mailer_enabled():
        log_event("mail.verification_code_debug", email=email)
        print(f"[mailer] 本地调试验证码（邮箱已隐藏）：{code}", flush=True)
        return {"sent": False, "dev_code": code}

    result = _send(email, VERIFICATION_CODE_SUBJECT, _render(
        "login_code", code=code, minutes=cfg.config.code_minutes))
    log_event("mail.verification_code_sent", email=email, message_id=result["id"])
    return result


def send_credential_invalid_notice(email: str, username: str) -> dict:
    """通知用户重新提交学校账号密码。"""
    if not credential_invalid_notice_enabled():
        log_event("mail.credential_invalid_skipped", email=email, reason="未配置账号异常邮件")
        return {"sent": False}

    result = _send(email, CREDENTIAL_INVALID_SUBJECT, _render(
        "credential_invalid", username_tail=username[-4:] if username else ""))
    log_event("mail.credential_invalid_sent", email=email, message_id=result["id"])
    return result


def send_schedule_reset_notice(email: str, username: str, not_before: str, start: str, end: str) -> dict:
    if not mailer_enabled():
        return {"sent": False}
    result = _send(email, SCHEDULE_RESET_SUBJECT, _render(
        "schedule_reset", username_tail=username[-4:] if username else "",
        not_before=not_before, start=start, end=end))
    log_event("mail.schedule_reset_sent", email=email, message_id=result["id"])
    return result
