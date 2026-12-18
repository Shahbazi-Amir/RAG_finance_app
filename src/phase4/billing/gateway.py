"""Payment bridge adapter. Sandbox never performs network or money movement."""

from dataclasses import dataclass
import json
import os
from secrets import token_urlsafe
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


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


class SandboxGateway:
    mode = "sandbox"

    def start(self, order):
        return Checkout(token_urlsafe(32), None)

    def verify(self, order, authority, outcome):
        if authority != order["authority"] or outcome not in ("verified", "failed", "cancelled"):
            raise ValueError("Invalid sandbox callback")
        return Verification(outcome, "sandbox-" + order["id"] if outcome == "verified" else None)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _https(value):
    if not isinstance(value, str) or not value:
        raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
    try:
        parsed = urlsplit(value)
    except ValueError:
        raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE") from None
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
    return value


class HttpGateway:
    """Replaceable JSON bridge to a configured payment provider.

    Start returns authority and checkout_url. Verify returns status, order_id,
    authority, amount_toman and a unique reference for verified payments.
    The bridge is responsible for translating the chosen provider's protocol.
    """
    mode = "gateway"

    def __init__(self, merchant, start_url, verify_url, callback_url):
        self.merchant = merchant
        self.start_url = _https(start_url)
        self.verify_url = _https(verify_url)
        self.callback_url = _https(callback_url)

    def _request(self, url, payload):
        request = Request(url, method="POST", headers={"Content-Type": "application/json"},
                          data=json.dumps({**payload, "merchant_code": self.merchant}).encode())
        try:
            with build_opener(_NoRedirect()).open(request, timeout=10) as response:
                data = json.loads(response.read(32768))
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except (OSError, ValueError, TypeError):
            raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE") from None

    def start(self, order):
        result = self._request(self.start_url, {"order_id": order["id"], "amount_toman": order["amount_toman"],
                                               "callback_url": self.callback_url})
        authority = result.get("authority")
        if not isinstance(authority, str) or not 1 <= len(authority) <= 256:
            raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
        return Checkout(authority, _https(result.get("checkout_url")))

    def verify(self, order, authority, outcome):
        result = self._request(self.verify_url, {"order_id": order["id"], "amount_toman": order["amount_toman"],
                                                "authority": authority})
        status, reference = result.get("status"), result.get("reference")
        if (result.get("order_id") != order["id"] or result.get("authority") != authority
                or type(result.get("amount_toman")) is not int or result["amount_toman"] != order["amount_toman"]
                or status not in ("verified", "failed", "cancelled")
                or (status == "verified" and (not isinstance(reference, str) or not 1 <= len(reference) <= 256))):
            raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
        return Verification(status, reference if status == "verified" else None)


def configured_gateway():
    merchant = os.getenv("PHASE4_PAYMENT_MERCHANT_CODE")
    if not merchant:
        return SandboxGateway()
    return HttpGateway(merchant, os.getenv("PHASE4_PAYMENT_START_URL"), os.getenv("PHASE4_PAYMENT_VERIFY_URL"),
                       os.getenv("PHASE4_PAYMENT_CALLBACK_URL"))
