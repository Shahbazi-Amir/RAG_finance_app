"""Payment adapters with explicit isolation of real and sandbox orders."""

from dataclasses import dataclass
import os
from secrets import token_urlsafe
from typing import Protocol
from urllib.parse import urlsplit, urlencode

import httpx


class GatewayUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Checkout:
    authority: str
    checkout_url: str | None


@dataclass(frozen=True)
class Verification:
    status: str
    reference: str | None = None


class PaymentGatewayAdapter(Protocol):
    mode: str
    provider: str

    def request_payment(self, order) -> Checkout: ...
    def verify_payment(self, order, authority, outcome) -> Verification: ...


class SandboxGateway:
    mode = "sandbox"
    provider = "offline_sandbox"

    def request_payment(self, order):
        return Checkout(token_urlsafe(32), None)

    def verify_payment(self, order, authority, outcome):
        if authority != order["authority"] or outcome not in ("verified", "failed", "cancelled"):
            raise ValueError("Invalid sandbox callback")
        return Verification(outcome, "sandbox-" + order["id"] if outcome == "verified" else None)


class ZarinpalGateway:
    def __init__(self, merchant, callback_url, *, sandbox, timeout=10, transport=None):
        parsed = urlsplit(callback_url or "")
        if (not merchant or parsed.scheme != "https" or not parsed.hostname
                or parsed.username or parsed.password or parsed.fragment or not 0 < timeout <= 60):
            raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
        self.merchant = merchant
        self.callback_url = callback_url
        self.mode = "sandbox" if sandbox else "gateway"
        self.provider = "zarinpal_sandbox" if sandbox else "zarinpal_production"
        self.base = "https://sandbox.zarinpal.com" if sandbox else "https://payment.zarinpal.com"
        self.timeout = timeout
        self.transport = transport

    def _request(self, operation, order, **fields):
        amount = order["amount_toman"]
        if type(amount) is not int or amount <= 0:
            raise ValueError("Invalid payment amount")
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport, follow_redirects=False) as client:
                response = client.post(self.base + "/pg/v4/payment/" + operation + ".json", json={
                    "merchant_id": self.merchant, "amount": amount, **fields,
                })
                # Zarinpal returns business errors in JSON, including HTTP 4xx.
                if response.status_code >= 500 or response.is_redirect:
                    raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
                data = response.json()
            result = data.get("data")
            if isinstance(result, dict) and type(result.get("code")) is int:
                return result
            errors = data.get("errors")
            if isinstance(errors, dict) and type(errors.get("code")) is int:
                return errors
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            pass
        raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")

    def request_payment(self, order):
        separator = "&" if urlsplit(self.callback_url).query else "?"
        result = self._request("request", order, currency="IRT",
                               description="Finance subscription " + order["plan_code"],
                               callback_url=self.callback_url + separator + urlencode({"order_id": order["id"]}))
        authority = result.get("authority")
        if (result["code"] != 100 or not isinstance(authority, str)
                or not authority.isascii() or not authority.isalnum() or len(authority) > 256):
            raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
        return Checkout(authority, self.base + "/pg/StartPay/" + authority)

    def verify_payment(self, order, authority, outcome):
        if authority != order["authority"]:
            raise ValueError("Invalid authority")
        if outcome == "cancelled":
            return Verification("cancelled")
        # Only the gateway can confirm success. The amount is the locked order amount.
        result = self._request("verify", order, authority=authority)
        if result["code"] not in (100, 101):
            return Verification("failed")
        if "amount" in result and result["amount"] != order["amount_toman"]:
            raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
        reference = result.get("ref_id")
        if type(reference) is not int or reference <= 0:
            raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
        return Verification("verified", str(reference))


def payment_provider():
    explicit = os.getenv("PHASE4_PAYMENT_MODE")
    provider = os.getenv("PHASE4_PAYMENT_PROVIDER", "zarinpal")
    if explicit is None:
        explicit = "zarinpal_production" if os.getenv("PHASE4_PAYMENT_MERCHANT_CODE") else "offline_sandbox"
    if explicit not in {"offline_sandbox", "zarinpal_sandbox", "zarinpal_production"} or provider not in {"zarinpal", "offline_sandbox"}:
        raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
    return explicit


def configured_gateway(*, transport=None):
    provider = payment_provider()
    if provider == "offline_sandbox":
        return SandboxGateway()
    try:
        return ZarinpalGateway(os.getenv("PHASE4_PAYMENT_MERCHANT_CODE"), os.getenv("PHASE4_PAYMENT_CALLBACK_URL"),
                               sandbox=provider == "zarinpal_sandbox",
                               timeout=float(os.getenv("PHASE4_PAYMENT_TIMEOUT", "10")), transport=transport)
    except ValueError:
        raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE") from None
