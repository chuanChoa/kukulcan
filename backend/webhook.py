"""Procesamiento y verificación criptográfica de Standard Webhooks de Pey.

Cumple con la especificación oficial Standard Webhooks usada por Pey (`docs.pey.mx`):
- Cabeceras: `webhook-id`, `webhook-timestamp`, `webhook-signature` (`v1,<base64_hmac_sha256>`)
- Secreto: `whsec_<base64>` configurado en `PEY_WEBHOOK_SECRET`
- Eventos soportados:
  * `codi.qr.payment_received` -> Acredita automáticamente el pago al apartado/suscripción correspondiente.
  * `codi.pn.payment_received` -> Acredita automáticamente pagos por Notificación Push CoDi.
  * `bank.account.updated` -> Actualiza el estatus CoDi (`ACTIVE`, etc.) de cuentas CLABE registradas.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

from backend.fondos import FondosManager


def _decode_webhook_secret(secret: str) -> bytes:
    """Decodifica un secreto Standard Webhooks (`whsec_...`)."""
    clean = secret.strip()
    if clean.startswith("whsec_"):
        clean = clean[len("whsec_") :]
    try:
        # Asegurar padding Base64 válido
        padded = clean + "=" * (-len(clean) % 4)
        return base64.b64decode(padded, validate=True)
    except Exception:
        return clean.encode("utf-8")


def _get_header_ci(headers: Mapping[str, str], name: str) -> Optional[str]:
    target = name.lower()
    for k, v in headers.items():
        if k.lower() == target:
            return v
    return None


def sign_standard_webhook(
    raw_body: bytes,
    secret: str,
    webhook_id: Optional[str] = None,
    timestamp: Optional[int] = None,
) -> dict[str, str]:
    """Firma un cuerpo JSON siguiendo el estándar Standard Webhooks (útil para pruebas locales y unitarias)."""
    msg_id = webhook_id or f"msg_{uuid.uuid4().hex[:20]}"
    ts = str(timestamp if timestamp is not None else int(time.time()))
    secret_bytes = _decode_webhook_secret(secret)
    to_sign = f"{msg_id}.{ts}.{raw_body.decode('utf-8')}".encode("utf-8")
    digest = hmac.new(secret_bytes, to_sign, hashlib.sha256).digest()
    sig_b64 = base64.b64encode(digest).decode("utf-8")
    return {
        "webhook-id": msg_id,
        "webhook-timestamp": ts,
        "webhook-signature": f"v1,{sig_b64}",
    }


def verify_standard_webhook(
    raw_body: bytes,
    headers: Mapping[str, str],
    secret: str,
    tolerance_seconds: int = 300,
) -> tuple[bool, str]:
    """Verifica la autenticidad y frescura de un mensaje Standard Webhooks de Pey."""
    msg_id = _get_header_ci(headers, "webhook-id") or _get_header_ci(headers, "svix-id")
    msg_ts = _get_header_ci(headers, "webhook-timestamp") or _get_header_ci(headers, "svix-timestamp")
    msg_sig = _get_header_ci(headers, "webhook-signature") or _get_header_ci(headers, "svix-signature")

    if not msg_id or not msg_ts or not msg_sig:
        return False, "Faltan cabeceras obligatorias Standard Webhooks (webhook-id, webhook-timestamp, webhook-signature)."

    try:
        ts_int = int(msg_ts)
    except ValueError:
        return False, "webhook-timestamp no es un entero UNIX válido."

    now = int(time.time())
    if tolerance_seconds > 0 and abs(now - ts_int) > tolerance_seconds:
        return False, "webhook-timestamp fuera de la ventana de tolerancia permitida."

    secret_bytes = _decode_webhook_secret(secret)
    signed_payload = f"{msg_id}.{msg_ts}.{raw_body.decode('utf-8')}".encode("utf-8")
    expected_b64 = base64.b64encode(
        hmac.new(secret_bytes, signed_payload, hashlib.sha256).digest()
    ).decode("utf-8")

    for part in msg_sig.strip().split():
        if "," not in part:
            continue
        version, candidate = part.split(",", 1)
        if version == "v1" and hmac.compare_digest(expected_b64, candidate):
            return True, "Firma Standard Webhooks verificada."

    return False, "La firma criptográfica webhook-signature no coincide."


def _epoch_to_iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    try:
        ts = float(value)
        if ts > 1e12:
            ts = ts / 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError, OSError):
        return None


def process_pey_webhook(
    raw_body: bytes,
    headers: Mapping[str, str],
    fondos: FondosManager,
    webhook_secret: Optional[str] = None,
    source_override: Optional[str] = None,
) -> tuple[int, dict[str, Any]]:
    """Procesa un evento Webhook de Pey y actualiza automáticamente ahorros o cuentas."""
    webhook_id = (
        _get_header_ci(headers, "webhook-id")
        or _get_header_ci(headers, "svix-id")
        or f"evt_{uuid.uuid4().hex[:12]}"
    )

    signature_valid = False
    if webhook_secret:
        ok_sig, sig_msg = verify_standard_webhook(raw_body, headers, webhook_secret)
        if not ok_sig:
            fondos.log_webhook_event(
                webhook_id=webhook_id,
                event_type="invalid_signature",
                signature_valid=False,
                payload={"error": sig_msg},
                result_summary=f"Rechazado (401): {sig_msg}",
            )
            return 401, {"ok": False, "error": sig_msg}
        signature_valid = True

    try:
        payload = json.loads(raw_body.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("El cuerpo JSON debe ser un objeto.")
    except Exception as exc:
        return 400, {"ok": False, "error": f"JSON inválido en webhook: {exc}"}

    event_type = str(payload.get("type") or "unknown")
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}

    # 1. Pago recibido en QR CoDi o Notificación Push CoDi
    if event_type in ("codi.qr.payment_received", "codi.pn.payment_received"):
        codi_qr_id = payload.get("codiQrId") or payload.get("codiPnId") or payload.get("id")
        transaction_id = (
            payload.get("transactionId")
            or payload.get("id")
            or f"pey_txn_{webhook_id}"
        )
        num_ref = payload.get("numRef")
        try:
            amount = float(payload.get("amount") or 0.0)
        except (TypeError, ValueError):
            amount = 0.0
        if not math.isfinite(amount) or amount <= 0:
            return 400, {"ok": False, "error": "Monto inválido en el evento webhook."}
        paid_at = _epoch_to_iso(payload.get("datePaid"))

        meta_req_id = metadata.get("codi_request_id")
        meta_sub_id = metadata.get("subscription_id")
        contributor = (
            payload.get("payerName")
            or metadata.get("contributor_label")
            or ("Pago CoDi Push" if event_type == "codi.pn.payment_received" else "Pago QR CoDi")
        )

        matched_req = fondos.find_codi_request_for_webhook(
            pey_codi_qr_id=str(codi_qr_id) if codi_qr_id else None,
            codi_request_id=int(meta_req_id) if meta_req_id else None,
            num_ref=str(num_ref) if num_ref else None,
        )

        subscription_id: Optional[int] = None
        codi_request_id: Optional[int] = None
        if matched_req:
            subscription_id = int(matched_req["subscription_id"])
            codi_request_id = int(matched_req["id"])
        elif meta_sub_id is not None:
            subscription_id = int(meta_sub_id)

        if subscription_id is None:
            summary = f"Evento {event_type} recibido (txn={transaction_id}), sin solicitud local asociada."
            fondos.log_webhook_event(
                webhook_id=webhook_id,
                event_type=event_type,
                signature_valid=signature_valid,
                payload=payload,
                result_summary=summary,
            )
            return 200, {"ok": True, "matched": False, "message": summary}

        default_src = (
            "WEBHOOK_CODI_PUSH"
            if event_type == "codi.pn.payment_received"
            else "WEBHOOK_CODI_QR"
        )
        rec = fondos.record_contribution(
            subscription_id=subscription_id,
            codi_request_id=codi_request_id,
            amount=amount,
            pey_transaction_id=str(transaction_id),
            contributor_label=str(contributor),
            source=source_override or default_src,
            paid_at=paid_at,
        )

        if rec.get("duplicate"):
            summary = f"Transacción {transaction_id} ya había sido acreditada previamente (idempotente)."
        elif rec.get("recorded"):
            summary = f"Acreditados ${amount:,.2f} MXN a suscripción #{subscription_id} (txn={transaction_id})."
        else:
            summary = f"No acreditado: {rec.get('reason', 'error desconocido')}"

        fondos.log_webhook_event(
            webhook_id=webhook_id,
            event_type=event_type,
            signature_valid=signature_valid,
            payload=payload,
            result_summary=summary,
        )
        return 200, {
            "ok": True,
            "matched": True,
            "event_type": event_type,
            "result": rec,
            "message": summary,
        }

    # 2. Actualización de estatus de cuenta bancaria registrada en Pey / Banxico
    if event_type == "bank.account.updated":
        if source_override == "WEBHOOK_LOCAL_TEST":
            return 403, {"ok": False, "error": "El modo de prueba local no puede modificar cuentas bancarias."}
        bank_account_id = payload.get("bankAccountId") or payload.get("id")
        clabe = payload.get("clabe")
        codi_status = str(payload.get("codiStatus") or "ACTIVE")
        updated = fondos.update_account_codi_status(
            codi_status=codi_status,
            pey_bank_account_id=str(bank_account_id) if bank_account_id else None,
            clabe=str(clabe) if clabe else None,
        )
        summary = (
            f"Cuenta bancaria actualizada a estatus CoDi={codi_status} (registros afectados={updated})."
        )
        fondos.log_webhook_event(
            webhook_id=webhook_id,
            event_type=event_type,
            signature_valid=signature_valid,
            payload=payload,
            result_summary=summary,
        )
        return 200, {"ok": True, "event_type": event_type, "updated": updated, "message": summary}

    # Otros eventos informativos
    summary = f"Evento informativo recibido: {event_type}"
    fondos.log_webhook_event(
        webhook_id=webhook_id,
        event_type=event_type,
        signature_valid=signature_valid,
        payload=payload,
        result_summary=summary,
    )
    return 200, {"ok": True, "event_type": event_type, "message": summary}
