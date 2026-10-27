"""E-mail behind one interface with two implementations: SMTP (any provider) and the Resend
API (for hosts that block outbound SMTP). Other providers can be added without touching the
core."""

from __future__ import annotations

from email.message import EmailMessage
from typing import Protocol
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from sealpod_core.config import Settings


class EmailSender(Protocol):
    async def send(self, *, to: str, subject: str, text: str) -> None: ...


class SmtpSender:
    def __init__(self, url: str, sender: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in ("smtp", "smtps"):
            raise ValueError("SEALPOD_SMTP_URL must start with smtp:// or smtps://")
        self.host = parsed.hostname or "localhost"
        self.port = parsed.port or (465 if parsed.scheme == "smtps" else 587)
        self.username = unquote(parsed.username) if parsed.username else None
        self.password = unquote(parsed.password) if parsed.password else None
        query = parse_qs(parsed.query)
        self.use_tls = parsed.scheme == "smtps"
        self.start_tls = (
            query.get("starttls", ["true" if self.port == 587 else "false"])[0].lower() == "true"
        )
        self.sender = sender

    async def send(self, *, to: str, subject: str, text: str) -> None:
        import aiosmtplib

        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = to
        message["Subject"] = subject
        message.set_content(text)
        await aiosmtplib.send(
            message,
            hostname=self.host,
            port=self.port,
            username=self.username,
            password=self.password,
            use_tls=self.use_tls,
            start_tls=self.start_tls if not self.use_tls else None,
            timeout=30,
        )


class ResendSender:
    def __init__(self, api_key: str, sender: str) -> None:
        self.api_key = api_key
        self.sender = sender

    async def send(self, *, to: str, subject: str, text: str) -> None:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"from": self.sender, "to": [to], "subject": subject, "text": text},
            )
            response.raise_for_status()


class NullSender:
    async def send(self, *, to: str, subject: str, text: str) -> None:
        raise RuntimeError("e-mail is not configured")


def sender_from_settings(settings: Settings) -> EmailSender | None:
    if settings.smtp_url:
        return SmtpSender(settings.smtp_url.get_secret_value(), settings.email_from)
    if settings.resend_api_key:
        return ResendSender(settings.resend_api_key.get_secret_value(), settings.email_from)
    return None
