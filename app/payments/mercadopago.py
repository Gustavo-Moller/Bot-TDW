import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

import config


class MercadoPagoError(Exception):
    pass


def _api_base() -> str:
    env = str(getattr(config, "MP_ENV", "sandbox") or "sandbox").lower()
    if env == "production":
        return "https://api.mercadopago.com"
    return "https://api.mercadopago.com"


def _request(
    method: str,
    path: str,
    *,
    token: str,
    payload: dict | None = None,
    extra_headers: dict | None = None,
    timeout: float = 12.0,
):
    url = f"{_api_base()}{path}"
    data = None
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    if extra_headers:
        for key, value in extra_headers.items():
            if value is None:
                continue
            headers[str(key)] = str(value)
    req = urllib.request.Request(url=url, data=data, method=method.upper(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return json.loads(raw or "{}")
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            body = str(exc)
        raise MercadoPagoError(f"HTTP {exc.code}: {body[:300]}")
    except urllib.error.URLError as exc:
        raise MercadoPagoError(f"Erro de rede MP: {exc}")


def create_pix_payment(
    *,
    access_token: str,
    amount_brl: float,
    description: str,
    payer_name: str,
    payer_email: str,
    payer_document: str,
    payer_phone: str,
    external_reference: str,
    expires_at_ts: float,
    notification_url: str = "",
) -> dict:
    if not access_token:
        raise MercadoPagoError("MP_ACCESS_TOKEN nao configurado.")
    doc_number = "".join(ch for ch in str(payer_document or "") if ch.isdigit())
    phone_number = "".join(ch for ch in str(payer_phone or "") if ch.isdigit())
    if len(phone_number) >= 11:
        area_code = phone_number[:2]
        number = phone_number[2:]
    elif len(phone_number) >= 10:
        area_code = phone_number[:2]
        number = phone_number[2:]
    else:
        area_code = "11"
        number = phone_number or "999999999"

    full_name = str(payer_name or "").strip()
    first_name, _, last_name = full_name.partition(" ")
    # Mercado Pago expects ISO-8601 with timezone and without microseconds.
    # Example accepted format: 2026-02-08T17:35:49.000+00:00
    expires_dt = datetime.fromtimestamp(float(expires_at_ts), tz=timezone.utc).replace(microsecond=0)
    iso_exp = f"{expires_dt.strftime('%Y-%m-%dT%H:%M:%S')}.000+00:00"
    payload = {
        "transaction_amount": float(amount_brl),
        "description": str(description or "VIP"),
        "payment_method_id": "pix",
        "external_reference": str(external_reference or ""),
        "date_of_expiration": iso_exp,
        "payer": {
            "email": str(payer_email or "").strip().lower(),
            "first_name": first_name or full_name or "Cliente",
            "last_name": last_name or "",
            "identification": {
                "type": "CPF",
                "number": doc_number,
            },
            "phone": {"area_code": area_code, "number": number},
        },
    }
    idempotency_key = f"vip-{uuid.uuid4().hex}"
    notify_url = str(notification_url or "").strip()
    if notify_url:
        payload["notification_url"] = notify_url
    data = _request(
        "POST",
        "/v1/payments",
        token=access_token,
        payload=payload,
        extra_headers={"X-Idempotency-Key": idempotency_key},
    )
    tx = ((data or {}).get("point_of_interaction") or {}).get("transaction_data") or {}
    qr_base64_raw = str(tx.get("qr_code_base64") or "")
    # Normalize to pure base64 without data URL prefix.
    if "," in qr_base64_raw and qr_base64_raw.strip().lower().startswith("data:"):
        qr_base64_raw = qr_base64_raw.split(",", 1)[1].strip()
    # Validate base64 to avoid corrupt payload.
    try:
        if qr_base64_raw:
            base64.b64decode(qr_base64_raw, validate=False)
    except Exception:
        qr_base64_raw = ""
    return {
        "mp_payment_id": str(data.get("id") or ""),
        "status": str(data.get("status") or "pending").lower(),
        "external_reference": str(data.get("external_reference") or external_reference or ""),
        "qr_code_text": str(tx.get("qr_code") or ""),
        "qr_code_base64": qr_base64_raw,
        "raw": data,
    }


def get_payment(payment_id: str | int, *, access_token: str) -> dict:
    if not access_token:
        raise MercadoPagoError("MP_ACCESS_TOKEN nao configurado.")
    pid = str(payment_id or "").strip()
    if not pid:
        raise MercadoPagoError("payment_id invalido.")
    return _request("GET", f"/v1/payments/{urllib.parse.quote(pid)}", token=access_token, payload=None)


def map_mp_status(raw_status: str, status_detail: str = "") -> str:
    status = str(raw_status or "").strip().lower()
    detail = str(status_detail or "").strip().lower()
    if status == "approved":
        return "approved"
    if status in {"cancelled", "canceled"}:
        return "cancelled"
    if status in {"rejected"}:
        if "refunded" in detail or "refunder" in detail:
            return "refunded"
        if "charged_back" in detail or "charged back" in detail:
            return "charged_back"
        return "rejected"
    if status in {"refunded", "charged_back"}:
        return status
    if status in {"pending", "in_process"}:
        return "pending"
    if status in {"expired"}:
        return "expired"
    return status or "pending"


def extract_payment_from_webhook(payload: dict) -> dict:
    data = payload or {}
    event_type = str(data.get("type") or data.get("action") or "").lower()
    data_obj = data.get("data") or {}
    payment_id = str(data_obj.get("id") or "")
    if not payment_id:
        resource = str(data.get("resource") or "")
        # expected: .../v1/payments/{id}
        if "/v1/payments/" in resource:
            payment_id = resource.rsplit("/v1/payments/", 1)[-1].split("?")[0].strip()
    return {"event_type": event_type, "payment_id": payment_id, "raw": data}
