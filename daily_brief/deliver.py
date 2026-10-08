"""Send one digest to email and DingTalk. A failed channel can be retried alone."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import smtplib
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage


class DeliveryError(Exception):
    pass


class Channel:
    name = ""

    def configured(self) -> bool:
        return False

    def send(self, subject: str, plain: str, html: str) -> None:
        raise NotImplementedError


class EmailChannel(Channel):
    name = "email"

    def __init__(self, env: dict[str, str]):
        self.env = env

    def configured(self) -> bool:
        needed = ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM", "MAIL_TO")
        return all(self.env.get(key) for key in needed)

    def send(self, subject: str, plain: str, html: str) -> None:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.env["MAIL_FROM"]
        recipients = [part.strip() for part in self.env["MAIL_TO"].split(",") if part.strip()]
        message["To"] = ", ".join(recipients)
        message.set_content(plain)
        message.add_alternative(html, subtype="html")
        host = self.env["SMTP_HOST"]
        port = int(self.env.get("SMTP_PORT") or "465")
        security = (self.env.get("SMTP_SECURITY") or "ssl").lower()
        try:
            if security == "ssl":
                with smtplib.SMTP_SSL(host, port, timeout=30) as client:
                    client.login(self.env["SMTP_USER"], self.env["SMTP_PASSWORD"])
                    client.send_message(message)
            else:
                with smtplib.SMTP(host, port, timeout=30) as client:
                    client.ehlo()
                    client.starttls()
                    client.login(self.env["SMTP_USER"], self.env["SMTP_PASSWORD"])
                    client.send_message(message)
        except (smtplib.SMTPException, OSError, TimeoutError) as exc:
            raise DeliveryError(str(exc)) from exc


def signed_webhook(webhook: str, secret: str) -> str:
    if not secret:
        return webhook
    timestamp = str(int(time.time() * 1000))
    signed = f"{timestamp}\n{secret}".encode()
    digest = hmac.new(secret.encode(), signed, hashlib.sha256).digest()
    sign = urllib.parse.quote_plus(base64.b64encode(digest))
    sep = "&" if "?" in webhook else "?"
    return f"{webhook}{sep}timestamp={timestamp}&sign={sign}"


class DingTalkChannel(Channel):
    name = "dingtalk"

    def __init__(self, env: dict[str, str]):
        self.env = env

    def configured(self) -> bool:
        return bool(self.env.get("DINGTALK_WEBHOOK"))

    def send(self, subject: str, plain: str, html: str) -> None:
        del html
        url = signed_webhook(self.env["DINGTALK_WEBHOOK"], self.env.get("DINGTALK_SECRET") or "")
        body = json.dumps(
            {"msgtype": "markdown", "markdown": {"title": subject, "text": plain}},
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            raise DeliveryError(f"HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise DeliveryError(str(exc.reason or exc)) from exc
        except TimeoutError as exc:
            raise DeliveryError("timeout") from exc
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise DeliveryError("钉钉返回的不是 JSON") from exc
        if payload.get("errcode") not in (0, None):
            raise DeliveryError(str(payload.get("errmsg") or payload))


def channels_from_env(env: dict[str, str]) -> list[Channel]:
    return [EmailChannel(env), DingTalkChannel(env)]


def send_channels(channels: list[Channel], subject: str, plain: str, html: str) -> dict[str, str]:
    """Return channel name -> error. Missing channels are skipped, not failed."""
    failures: dict[str, str] = {}
    for channel in channels:
        if not channel.configured():
            continue
        try:
            channel.send(subject, plain, html)
        except DeliveryError as exc:
            failures[channel.name] = str(exc)
    return failures
