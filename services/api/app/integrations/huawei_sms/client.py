"""Huawei Cloud Message & SMS (MSGSMS): template SMS via the batchSendSms API.

Implemented from the official documentation (international site, API reference
"Sending SMS Messages" sms_05_0001 and "WSSE authentication" sms_05_0046):

* POST {access_address}/sms/batchSendSms/v1, Content-Type application/x-www-form-urlencoded
* Authorization: WSSE realm="SDP",profile="UsernameToken",type="Appkey"
* X-WSSE: UsernameToken Username="<app_key>",PasswordDigest="<d>",Nonce="<n>",Created="<c>"
  where d = Base64(SHA256(Nonce + Created + AppSecret) as lowercase hex string)
* Body fields: from (channel number), to (+255...), templateId, templateParas (JSON array
  string), statusCallback (optional)
* Success: HTTP 200 with code "000000" (and per-recipient result[].status "000000")

STATUS: not yet verified against a live Huawei Cloud SMS application (needs credentials).
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

SUCCESS = "000000"
AUTHORIZATION = 'WSSE realm="SDP",profile="UsernameToken",type="Appkey"'


@dataclass(frozen=True)
class SmsResult:
    ok: bool
    message_id: str | None = None
    code: str | None = None
    description: str | None = None


def password_digest(nonce: str, created: str, app_secret: str) -> str:
    hex_digest = hashlib.sha256((nonce + created + app_secret).encode()).hexdigest()
    return base64.b64encode(hex_digest.encode()).decode()


def wsse_header(
    app_key: str, app_secret: str, nonce: str | None = None, created: str | None = None
) -> str:
    nonce = nonce or secrets.token_hex(16)
    created = created or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = password_digest(nonce, created, app_secret)
    return (
        f'UsernameToken Username="{app_key}",PasswordDigest="{digest}",'
        f'Nonce="{nonce}",Created="{created}"'
    )


class HuaweiSmsClient:
    def __init__(
        self,
        *,
        access_url: str,
        app_key: str,
        app_secret: str,
        sender: str,
        template_id: str,
        status_callback: str | None = None,
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.url = access_url.rstrip("/") + "/sms/batchSendSms/v1"
        self.app_key = app_key
        self.app_secret = app_secret
        self.sender = sender
        self.template_id = template_id
        self.status_callback = status_callback
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def send(self, to: str, params: list[str], template_id: str | None = None) -> SmsResult:
        form = {
            "from": self.sender,
            "to": to,
            "templateId": template_id or self.template_id,
            "templateParas": json.dumps(params, ensure_ascii=False),
        }
        if self.status_callback:
            form["statusCallback"] = self.status_callback
        resp = self._client.post(
            self.url,
            data=form,
            headers={
                "Authorization": AUTHORIZATION,
                "X-WSSE": wsse_header(self.app_key, self.app_secret),
                "Accept": "application/json",
            },
        )
        try:
            body = resp.json()
        except ValueError:
            return SmsResult(False, code=f"http_{resp.status_code}", description=resp.text[:200])
        code = body.get("code")
        results = body.get("result") or []
        first = results[0] if results else {}
        ok = resp.status_code == 200 and code == SUCCESS and first.get("status", SUCCESS) == SUCCESS
        return SmsResult(
            ok=ok,
            message_id=first.get("smsMsgId"),
            code=first.get("status") if code == SUCCESS else code,
            description=body.get("description"),
        )
