"""Africa's Talking SMS: outbound messages (replies from the same shortcode farmers text).

Implemented from Africa's Talking's public SMS API:

* POST https://api.africastalking.com/version1/messaging
  (sandbox: https://api.sandbox.africastalking.com/version1/messaging)
* Headers: apiKey: <API key>, Accept: application/json,
  Content-Type: application/x-www-form-urlencoded
* Body: username, to (E.164), message, from (shortcode or registered sender ID, optional)
* Success: HTTP 201 with SMSMessageData.Recipients[].statusCode 100 (Processed),
  101 (Sent) or 102 (Queued), and a messageId per recipient.

Plain text, no templates. Premium (on-demand) shortcodes, which require replying with the
inbound message's linkId, are not supported: use a standard two-way shortcode.

STATUS: not yet verified against a live Africa's Talking account (needs credentials).
"""

from __future__ import annotations

import httpx

from app.integrations.huawei_sms.client import SmsResult

LIVE_URL = "https://api.africastalking.com/version1/messaging"
SANDBOX_URL = "https://api.sandbox.africastalking.com/version1/messaging"
SUCCESS_CODES = {100, 101, 102}


class AfricasTalkingClient:
    def __init__(
        self,
        *,
        username: str,
        api_key: str,
        sender: str | None = None,
        sandbox: bool = False,
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.url = SANDBOX_URL if sandbox else LIVE_URL
        self.username = username
        self.api_key = api_key
        self.sender = sender
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def send(self, to: str, message: str) -> SmsResult:
        form = {"username": self.username, "to": to, "message": message}
        if self.sender:
            form["from"] = self.sender
        resp = self._client.post(
            self.url,
            data=form,
            headers={"apiKey": self.api_key, "Accept": "application/json"},
        )
        try:
            body = resp.json()
        except ValueError:
            return SmsResult(False, code=f"http_{resp.status_code}", description=resp.text[:200])
        data = body.get("SMSMessageData") or {}
        recipients = data.get("Recipients") or []
        first = recipients[0] if recipients else {}
        code = first.get("statusCode")
        ok = resp.status_code in (200, 201) and code in SUCCESS_CODES
        return SmsResult(
            ok=ok,
            message_id=first.get("messageId"),
            code=str(code) if code is not None else f"http_{resp.status_code}",
            description=first.get("status") or data.get("Message"),
        )
