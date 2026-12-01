"""Minimal stdlib-only Telegram Bot API client (IPv4-pinned)."""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from typing import Any, Optional

# Force IPv4 DNS resolution so environments with broken IPv6 don't time out.
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(
    host: Any, port: Any, family: int = 0, type: int = 0, proto: int = 0, flags: int = 0
) -> list[Any]:
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)


socket.getaddrinfo = _ipv4_getaddrinfo  # type: ignore[assignment]


class TelegramClient:
    """Minimal synchronous Telegram Bot API client using stdlib urllib."""

    def __init__(self, token: str) -> None:
        self.base_url = f"https://api.telegram.org/bot{token}"

    def call(
        self, method: str, payload: Optional[dict[str, Any]] = None, timeout: int = 40
    ) -> Any:
        url = f"{self.base_url}/{method}"
        data = json.dumps(payload or {}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram HTTP {exc.code} on {method}: {err_body}") from exc
        if not body.get("ok"):
            raise RuntimeError(f"Telegram API error on {method}: {body}")
        return body.get("result")

    def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        parse_mode: Optional[str] = None,
        reply_markup: Optional[dict[str, Any]] = None,
    ) -> Any:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
        if parse_mode:
            payload["parse_mode"] = parse_mode
        if reply_markup:
            payload["reply_markup"] = reply_markup
        return self.call("sendMessage", payload)

    def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        *,
        parse_mode: Optional[str] = None,
        reply_markup: Optional[dict[str, Any]] = None,
    ) -> Any:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
        }
        if parse_mode:
            payload["parse_mode"] = parse_mode
        if reply_markup:
            payload["reply_markup"] = reply_markup
        try:
            return self.call("editMessageText", payload)
        except RuntimeError as exc:
            if "message is not modified" in str(exc):
                return None
            raise

    def send_document(
        self,
        chat_id: int,
        filename: str,
        file_bytes: bytes,
        *,
        caption: Optional[str] = None,
    ) -> Any:
        """Upload a file to Telegram via multipart/form-data (stdlib only)."""
        boundary = f"----BabyFeedBot{os.urandom(16).hex()}"
        parts: list[bytes] = []

        def _add_field(name: str, value: str) -> None:
            parts.append(
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                f"{value}\r\n".encode("utf-8")
            )

        _add_field("chat_id", str(chat_id))
        if caption:
            _add_field("caption", caption)

        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="document"; filename="{filename}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n".encode("utf-8")
        )
        parts.append(file_bytes)
        parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))

        body = b"".join(parts)
        req = urllib.request.Request(
            f"{self.base_url}/sendDocument",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                res = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram HTTP {exc.code} on sendDocument: {err_body}") from exc
        if not res.get("ok"):
            raise RuntimeError(f"Telegram API error on sendDocument: {res}")
        return res.get("result")

    def delete_message_safe(self, chat_id: int, message_id: Optional[int]) -> None:
        """Delete a message, ignoring errors if already deleted or lacking perms."""
        if message_id is None:
            return
        try:
            self.call(
                "deleteMessage",
                {"chat_id": chat_id, "message_id": message_id},
                timeout=10,
            )
        except Exception:
            pass

    def answer_callback_query(self, callback_query_id: str) -> None:
        try:
            self.call("answerCallbackQuery", {"callback_query_id": callback_query_id})
        except Exception:
            pass
