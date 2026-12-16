"""Cliente HTTP para la API oficial de CoDi® vía Pey (https://api.pey.mx).

Soporta:
- Lectura automática de PEY.API.KEY / PEY_API_KEY desde .env
- Validación de CLABE interbancaria de 18 dígitos (algoritmo Banxico)
- Registro y consulta de cuentas bancarias destino (/bank-account)
- Generación de códigos QR CoDi individuales y grupales (/codi/qr)
- Envío de notificaciones Push CoDi a celular de 10 dígitos (/codi/pn)
- Consulta de transacciones pagadas por QR (/transaction/codi/qr/:id) y por ID (/transaction/:id)
"""

from __future__ import annotations

import math
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Optional

import requests
from dotenv import dotenv_values, load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"

CLABE_WEIGHTS = (3, 7, 1) * 6


def load_pey_config(env_path: Path = ENV_PATH) -> dict[str, Optional[str]]:
    """Carga credenciales de Pey desde variables de entorno o archivo .env."""
    if env_path.exists():
        load_dotenv(dotenv_path=env_path, override=False)
        file_vals = dotenv_values(env_path)
    else:
        file_vals = {}

    api_key = (
        os.getenv("PEY.API.KEY")
        or os.getenv("PEY_API_KEY")
        or file_vals.get("PEY.API.KEY")
        or file_vals.get("PEY_API_KEY")
    )
    if api_key:
        api_key = api_key.strip()

    webhook_secret = (
        os.getenv("PEY.WEBHOOK.SECRET")
        or os.getenv("PEY_WEBHOOK_SECRET")
        or file_vals.get("PEY.WEBHOOK.SECRET")
        or file_vals.get("PEY_WEBHOOK_SECRET")
    )
    if webhook_secret:
        webhook_secret = webhook_secret.strip()

    base_url = (
        os.getenv("PEY_API_BASE_URL")
        or file_vals.get("PEY_API_BASE_URL")
        or "https://api.pey.mx"
    ).rstrip("/")

    return {
        "api_key": api_key,
        "webhook_secret": webhook_secret,
        "base_url": base_url,
    }


def compute_clabe_check_digit(first_17: str) -> str:
    """Calcula el dígito verificador oficial de Banxico para los primeros 17 dígitos de una CLABE."""
    if not re.fullmatch(r"\d{17}", first_17):
        raise ValueError("Se requieren exactamente 17 dígitos numéricos para calcular el dígito verificador.")
    total = sum((int(d) * w) % 10 for d, w in zip(first_17, CLABE_WEIGHTS))
    check_digit = (10 - (total % 10)) % 10
    return str(check_digit)


def validate_clabe(clabe: str) -> tuple[bool, str]:
    """Valida longitud (18 dígitos) y dígito verificador de una CLABE mexicana."""
    clean = (clabe or "").strip().replace(" ", "")
    if not re.fullmatch(r"\d{18}", clean):
        return False, "La CLABE debe contener exactamente 18 dígitos numéricos."
    expected = compute_clabe_check_digit(clean[:17])
    if clean[17] != expected:
        return (
            False,
            f"Dígito verificador de CLABE inválido (termina en {clean[17]}, Banxico espera {expected}).",
        )
    return True, "CLABE válida."


def sanitize_codi_concept(concept: str, max_len: int = 40) -> str:
    """Limpia el concepto para cumplir con el límite de 40 caracteres compatible con Banxico CoDi."""
    if not concept:
        return "Aporte Kukulcan"
    normalized = unicodedata.normalize("NFKD", concept)
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^A-Za-z0-9 #$%&/()=+.,:-]", " ", ascii_text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return (cleaned or "Aporte Kukulcan")[:max_len]


def sanitize_num_ref(num_ref: Optional[str | int]) -> str:
    """Normaliza la referencia numérica de CoDi (hasta 7 dígitos)."""
    if num_ref is None:
        return "1001"
    digits = re.sub(r"\D", "", str(num_ref))
    if not digits:
        return "1001"
    return digits[:7]


def mask_api_key(api_key: Optional[str]) -> str:
    """Enmascara la API Key para mostrar estado de conexión sin exponer el secreto."""
    if not api_key:
        return "No configurada"
    if len(api_key) <= 12:
        return api_key[:4] + "..."
    return f"{api_key[:8]}...{api_key[-4:]}"


class PeyClient:
    """Cliente de integración con los endpoints CoDi® de Pey."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        webhook_secret: Optional[str] = None,
        timeout: int = 20,
    ) -> None:
        cfg = load_pey_config()
        self.api_key = api_key if api_key is not None else cfg["api_key"]
        self.base_url = (base_url or cfg["base_url"] or "https://api.pey.mx").rstrip("/")
        self.webhook_secret = webhook_secret if webhook_secret is not None else cfg["webhook_secret"]
        self.timeout = timeout

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def get_status(self) -> dict[str, Any]:
        return {
            "configured": self.is_configured,
            "masked_key": mask_api_key(self.api_key),
            "base_url": self.base_url,
            "webhook_secret_configured": bool(self.webhook_secret),
        }

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError("No se encontró PEY.API.KEY ni PEY_API_KEY en el archivo .env")
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _request(
        self,
        method: str,
        path: str,
        json_body: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        if not self.is_configured:
            return {
                "ok": False,
                "status_code": 0,
                "error": "PEY.API.KEY no está configurada en .env.",
                "data": None,
            }

        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            resp = requests.request(
                method=method.upper(),
                url=url,
                headers=self._headers(),
                json=json_body,
                params=params,
                timeout=self.timeout,
            )
            try:
                body = resp.json()
            except ValueError:
                body = {"raw": resp.text}

            if 200 <= resp.status_code < 300:
                return {
                    "ok": True,
                    "status_code": resp.status_code,
                    "data": body,
                    "error": None,
                }

            err_msg = (
                body.get("message")
                or body.get("error")
                or body.get("detail")
                or resp.text
                or f"HTTP {resp.status_code}"
            ) if isinstance(body, dict) else str(body)
            return {
                "ok": False,
                "status_code": resp.status_code,
                "data": body,
                "error": str(err_msg),
            }
        except requests.RequestException as exc:
            return {
                "ok": False,
                "status_code": 0,
                "data": None,
                "error": f"Error de conexión con Pey API ({url}): {exc}",
            }

    # ------------------------------------------------------------------
    # Cuentas Bancarias Destino (CLABE)
    # ------------------------------------------------------------------
    def register_bank_account(
        self,
        clabe: str,
        name: str,
        alias: str = "",
        entity: str = "PERSON",
        tax_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Registra una cuenta CLABE en Pey (`POST /bank-account`)."""
        entity_norm = entity.upper().strip()
        if entity_norm not in ("PERSON", "BUSINESS"):
            entity_norm = "PERSON"

        payload: dict[str, Any] = {
            "clabe": clabe.strip(),
            "name": name.strip(),
            "entity": entity_norm,
        }
        if alias and alias.strip():
            payload["alias"] = alias.strip()
        if tax_id and tax_id.strip():
            payload["taxId"] = tax_id.strip().upper()

        result = self._request("POST", "/bank-account", json_body=payload)
        if result["ok"] and isinstance(result["data"], dict):
            raw = result["data"]
            inner = raw.get("data") if isinstance(raw.get("data"), dict) else raw
            result["bank_account_id"] = inner.get("id") or inner.get("bankAccountId")
            result["codi_status"] = inner.get("codiStatus") or "PENDING"
        return result

    def get_bank_account(self, bank_account_id: str) -> dict[str, Any]:
        """Consulta el estatus CoDi de una cuenta bancaria en Pey (`GET /bank-account/:id`)."""
        result = self._request("GET", f"/bank-account/{bank_account_id}")
        if result["ok"] and isinstance(result["data"], dict):
            raw = result["data"]
            inner = raw.get("data") if isinstance(raw.get("data"), dict) else raw
            result["codi_status"] = inner.get("codiStatus")
        return result

    # ------------------------------------------------------------------
    # Mensajes de Cobro CoDi: Código QR (Individual o Compartido/Grupal)
    # ------------------------------------------------------------------
    def create_codi_qr(
        self,
        amount: float,
        concept: str,
        expiration: int = 3600,
        num_ref: Optional[str | int] = None,
        bank_account_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Crea un código QR CoDi real en Banxico vía Pey (`POST /codi/qr`).

        - `amount = 0` permite monto abierto para que cada participante ingrese su aporte.
        - `amount > 0` fija la cuota exacta (ej. aporte periódico o parte de renta/suscripción).
        - Un mismo QR CoDi en Pey puede ser pagado múltiples veces antes de expirar
          (ideal para rentas entre roomies o suscripciones duales/familiares).
        """
        try:
            amt = round(float(amount), 2)
        except (TypeError, ValueError):
            return {"ok": False, "status_code": 400, "error": "El monto debe ser numérico.", "data": None}
        if not math.isfinite(amt) or amt < 0:
            return {"ok": False, "status_code": 400, "error": "El monto debe ser un número válido y no negativo.", "data": None}

        exp_raw = int(expiration)
        # Según docs.pey.mx, POST /codi/qr acepta 0 (sin expiración) o mínimo 360 segundos (6 min)
        exp_clean = 0 if exp_raw == 0 else max(360, min(604800, exp_raw))

        payload: dict[str, Any] = {
            "amount": amt if amt % 1 != 0 else int(amt),
            "concept": sanitize_codi_concept(concept),
            "expiration": exp_clean,
            "numRef": sanitize_num_ref(num_ref),
        }
        if bank_account_id:
            payload["bankAccountId"] = bank_account_id
        if metadata:
            payload["metadata"] = metadata

        result = self._request("POST", "/codi/qr", json_body=payload)
        if result["ok"] and isinstance(result["data"], dict):
            raw = result["data"]
            inner = raw.get("data") if isinstance(raw.get("data"), dict) else raw
            result["codi_qr_id"] = (
                inner.get("codiQrId")
                or inner.get("id")
                or raw.get("codiQrId")
                or raw.get("id")
            )
            result["qr_string"] = (
                inner.get("qrString")
                or inner.get("qrCode")
                or inner.get("qr")
                or raw.get("qrString")
                or raw.get("qrCode")
            )
            result["status"] = inner.get("status") or "ACTIVE"
        return result

    # ------------------------------------------------------------------
    # Mensajes de Cobro CoDi: Notificación Push a Celular (10 dígitos)
    # ------------------------------------------------------------------
    def create_codi_push(
        self,
        phone: str,
        amount: float,
        concept: str,
        bank_account_id: Optional[str] = None,
        num_ref: Optional[str | int] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Envía una solicitud de cobro CoDi Push al celular del usuario (`POST /codi/pn`)."""
        clean_phone = re.sub(r"\D", "", phone or "")
        if not re.fullmatch(r"\d{10}", clean_phone):
            return {
                "ok": False,
                "status_code": 400,
                "error": "El número celular para CoDi Push debe tener exactamente 10 dígitos.",
                "data": None,
            }

        amt = round(float(amount), 2)
        if amt <= 0:
            return {
                "ok": False,
                "status_code": 400,
                "error": "Las notificaciones Push de CoDi requieren un monto mayor a $0 MXN.",
                "data": None,
            }

        payload: dict[str, Any] = {
            "phone": clean_phone,
            "amount": amt if amt % 1 != 0 else int(amt),
            "concept": sanitize_codi_concept(concept),
        }
        if num_ref is not None:
            payload["numRef"] = sanitize_num_ref(num_ref)
        if bank_account_id:
            payload["bankAccountId"] = bank_account_id
        if metadata:
            payload["metadata"] = metadata

        result = self._request("POST", "/codi/pn", json_body=payload)
        if result["ok"] and isinstance(result["data"], dict):
            raw = result["data"]
            inner = raw.get("data") if isinstance(raw.get("data"), dict) else raw
            result["codi_push_id"] = (
                inner.get("codiPnId")
                or inner.get("transactionId")
                or inner.get("id")
                or raw.get("id")
            )
        return result

    # ------------------------------------------------------------------
    # Consulta de Transacciones de QR / Cobros
    # ------------------------------------------------------------------
    def get_qr_transactions(self, codi_qr_id: str, page: int = 1) -> dict[str, Any]:
        """Consulta las transacciones pagadas asociadas a un QR CoDi (`GET /transaction/codi/qr/:id`)."""
        result = self._request("GET", f"/transaction/codi/qr/{codi_qr_id}", params={"page": page})
        transactions: list[dict[str, Any]] = []
        if result["ok"] and result["data"] is not None:
            raw = result["data"]
            if isinstance(raw, list):
                transactions = raw
            elif isinstance(raw, dict):
                for key in ("transactions", "items", "data", "results"):
                    if isinstance(raw.get(key), list):
                        transactions = raw[key]
                        break
        result["transactions"] = transactions
        return result

    def get_transaction(self, transaction_id: str) -> dict[str, Any]:
        """Consulta el detalle de una transacción específica (`GET /transaction/:id`)."""
        return self._request("GET", f"/transaction/{transaction_id}")
