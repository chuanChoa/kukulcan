"""Servidor HTTP endurecido para Kukulcán App Móvil (API REST + Standard Webhooks + PWA).

Controles de seguridad e integridad incorporados:
- Cabeceras HTTP de seguridad (CSP, X-Content-Type-Options, X-Frame-Options, Referrer-Policy).
- Límite estricto de tamaño de cuerpo HTTP (`MAX_BODY_BYTES = 1 MB` -> HTTP 413).
- Protección contra Path Traversal al servir activos estáticos del frontend.
- Validación estricta de montos finitos, fechas ISO, CLABE Banxico y firma HMAC Standard Webhooks.
- Cero exposición de secretos (.env / PEY.API.KEY / PEY_WEBHOOK_SECRET) al cliente.
"""

from __future__ import annotations

import json
import math
import mimetypes
import os
import re
import secrets
import threading
import time
import uuid
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, unquote, urlparse

from backend.calculadora import MEXICO_SERVICE_TEMPLATES
from backend.fondos import FondosManager, GroupCapacityLimitError
from backend.pey_client import (
    PeyClient,
    compute_clabe_check_digit,
    sanitize_codi_concept,
    validate_clabe,
)
from backend.webhook import process_pey_webhook, sign_standard_webhook

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
MAX_BODY_BYTES = 1_048_576  # 1 MB
SESSION_COOKIE_NAME = "kukulcan_session"

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")


class PayloadTooLargeError(Exception):
    """Se lanza cuando una petición supera MAX_BODY_BYTES."""


class KukulcanApp:
    """Contenedor de dependencias de aplicación."""

    def __init__(
        self,
        fondos: Optional[FondosManager] = None,
        pey_client: Optional[PeyClient] = None,
    ) -> None:
        self.fondos = fondos or FondosManager()
        self.pey = pey_client or PeyClient()
        self._rate_lock = threading.Lock()
        self._auth_attempts: dict[str, list[float]] = {}

    def check_auth_rate_limit(self, key: str, limit: int = 20, window_seconds: int = 300) -> bool:
        """Devuelve True si el intento está permitido; False si excede el límite."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._rate_lock:
            hits = [ts for ts in self._auth_attempts.get(key, []) if ts > cutoff]
            if len(hits) >= limit:
                self._auth_attempts[key] = hits
                return False
            hits.append(now)
            self._auth_attempts[key] = hits
            return True


def _mask_clabe(clabe: Any) -> str:
    digits = re.sub(r"\D", "", str(clabe or ""))
    if len(digits) < 4:
        return ""
    return ("•" * 14) + digits[-4:]


def _mask_phone(phone: Any) -> str:
    digits = re.sub(r"\D", "", str(phone or ""))
    if len(digits) < 4:
        return ""
    return ("•" * 6) + digits[-4:]


def _sanitize_account_http(acc: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not isinstance(acc, dict):
        return acc
    clean = dict(acc)
    raw_clabe = clean.pop("clabe", None)
    raw_tax_id = clean.pop("tax_id", None)
    clean["has_clabe"] = bool(raw_clabe)
    clean["clabe_masked"] = _mask_clabe(raw_clabe)
    clean["has_tax_id"] = bool(raw_tax_id)
    if not clean.get("masked_clabe") and clean["clabe_masked"]:
        clean["masked_clabe"] = clean["clabe_masked"]
    return clean


def _sanitize_subscription_http(sub: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not isinstance(sub, dict):
        return sub
    clean = dict(sub)
    clean.pop("account_clabe", None)
    return clean


def _strip_sensitive_recursive(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: _strip_sensitive_recursive(v)
            for k, v in obj.items()
            if k not in ("clabe", "account_clabe", "tax_id")
        }
    if isinstance(obj, list):
        return [_strip_sensitive_recursive(item) for item in obj]
    return obj


def _sanitize_snapshot_http(snapshot: dict[str, Any]) -> dict[str, Any]:
    clean = dict(snapshot)
    if isinstance(clean.get("accounts"), list):
        clean["accounts"] = [_sanitize_account_http(a) for a in clean["accounts"]]
    if isinstance(clean.get("subscriptions"), list):
        clean["subscriptions"] = [_sanitize_subscription_http(s) for s in clean["subscriptions"]]
    return _strip_sensitive_recursive(clean)


def _sanitize_codi_request_http(
    req: Optional[dict[str, Any]],
    *,
    public_only: bool = False,
) -> Optional[dict[str, Any]]:
    if not isinstance(req, dict):
        return req
    if public_only:
        payments_raw = req.get("payments") if isinstance(req.get("payments"), list) else []
        safe_payments = [
            {
                "contributor_label": str(p.get("contributor_label") or "Participante CoDi"),
                "amount": p.get("amount"),
                "paid_at": p.get("paid_at"),
            }
            for p in payments_raw
            if isinstance(p, dict)
        ]
        return {
            "id": req.get("id"),
            "concept": req.get("concept"),
            "amount": req.get("amount"),
            "status": req.get("status"),
            "request_type": req.get("request_type"),
            "qr_string": req.get("qr_string"),
            "paid_count": req.get("paid_count", 0),
            "expected_payers": req.get("expected_payers", 1),
            "total_collected": req.get("total_collected", 0.0),
            "num_ref": req.get("num_ref"),
            "expiration_seconds": req.get("expiration_seconds"),
            "account_alias": req.get("account_alias"),
            "account_holder_name": req.get("account_holder_name"),
            "subscription_name": req.get("subscription_name"),
            "payments": safe_payments,
        }
    clean = dict(req)
    clean.pop("raw_pey_response", None)
    clean.pop("allocations_json", None)
    if clean.get("phone"):
        clean["phone"] = _mask_phone(clean["phone"])
    return clean


def _parse_finite_float(value: Any, field_name: str, allow_zero: bool = False) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"El campo '{field_name}' debe ser numérico.") from exc
    if not math.isfinite(num):
        raise ValueError(f"El campo '{field_name}' contiene un valor numérico inválido.")
    if allow_zero:
        if num < 0 or num > 10_000_000:
            raise ValueError(f"El campo '{field_name}' debe estar entre $0 y $10,000,000 MXN.")
    else:
        if num <= 0 or num > 10_000_000:
            raise ValueError(f"El campo '{field_name}' debe ser mayor a $0 y menor a $10,000,000 MXN.")
    return round(num, 2)


def create_handler_class(app_ctx: KukulcanApp) -> type[BaseHTTPRequestHandler]:
    frontend_root = FRONTEND_DIR.resolve()

    class KukulcanRequestHandler(BaseHTTPRequestHandler):
        server_version = "KukulcanMobile/3.0"

        def log_message(self, fmt: str, *args: Any) -> None:
            print(f"[Kukulcan] {self.address_string()} - {fmt % args}")

        def _send_security_headers(self, is_html: bool = False) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            if is_html:
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; "
                    "script-src 'self' https://cdnjs.cloudflare.com; "
                    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                    "font-src 'self' https://fonts.gstatic.com data:; "
                    "img-src 'self' data:; "
                    "connect-src 'self'; "
                    "frame-ancestors 'none'; "
                    "base-uri 'self'",
                )

        def _get_session_token(self) -> Optional[str]:
            raw_cookie = self.headers.get("Cookie", "")
            if not raw_cookie:
                return None
            cookie = SimpleCookie()
            try:
                cookie.load(raw_cookie)
            except Exception:
                return None
            morsel = cookie.get(SESSION_COOKIE_NAME)
            return morsel.value if morsel and morsel.value else None

        def _current_user(self) -> Optional[dict[str, Any]]:
            return app_ctx.fondos.get_session_user(self._get_session_token())

        def _require_auth(self) -> Optional[dict[str, Any]]:
            user = self._current_user()
            if not user:
                self._send_json(401, {"ok": False, "error": "Inicia sesión para continuar."})
                return None
            return user

        def _is_https_request(self) -> bool:
            proto = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
            return proto == "https"

        def _check_same_origin(self) -> bool:
            origin = (self.headers.get("Origin") or "").strip()
            if not origin:
                return True
            parsed_origin = urlparse(origin)
            host_header = (
                self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
            ).split(",")[0].strip()
            if parsed_origin.scheme not in ("http", "https"):
                self._send_json(403, {"ok": False, "error": "Origen de solicitud no autorizado."})
                return False
            if host_header and parsed_origin.netloc.lower() != host_header.lower():
                self._send_json(403, {"ok": False, "error": "Origen de solicitud no autorizado."})
                return False
            return True

        def _session_cookie_header(self, token: str) -> tuple[str, str]:
            secure_attr = "; Secure" if self._is_https_request() else ""
            return (
                "Set-Cookie",
                f"{SESSION_COOKIE_NAME}={token}; HttpOnly; SameSite=Lax{secure_attr}; Path=/; Max-Age=604800",
            )

        def _clear_session_cookie_header(self) -> tuple[str, str]:
            secure_attr = "; Secure" if self._is_https_request() else ""
            return (
                "Set-Cookie",
                f"{SESSION_COOKIE_NAME}=; HttpOnly; SameSite=Lax{secure_attr}; Path=/; Max-Age=0",
            )

        def _send_json(
            self,
            status_code: int,
            payload: dict[str, Any],
            extra_headers: Optional[list[tuple[str, str]]] = None,
        ) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status_code)
            self._send_security_headers(is_html=False)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for hdr_name, hdr_val in extra_headers:
                    self.send_header(hdr_name, hdr_val)
            self.end_headers()
            self.wfile.write(body)

        def _read_raw_body(self) -> bytes:
            raw_len = self.headers.get("Content-Length", "0") or "0"
            try:
                length = int(raw_len)
            except ValueError as exc:
                raise ValueError("Cabecera Content-Length inválida.") from exc
            if length < 0:
                raise ValueError("Content-Length negativo.")
            if length > MAX_BODY_BYTES:
                raise PayloadTooLargeError("La solicitud excede el límite máximo permitido (1 MB).")
            if length == 0:
                return b""
            return self.rfile.read(length)

        def _read_json_body(self) -> dict[str, Any]:
            raw = self._read_raw_body()
            if not raw:
                return {}
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("El cuerpo de la solicitud debe ser un objeto JSON.")
            return data

        def _serve_static(self, raw_path: str) -> None:
            decoded = unquote(raw_path)
            if "\x00" in decoded or "\\" in decoded:
                self._send_json(400, {"ok": False, "error": "Ruta inválida."})
                return
            clean_rel = decoded.lstrip("/") or "index.html"
            # Bloquear archivos ocultos o saltos de directorio
            parts = Path(clean_rel).parts
            if any(p in ("..", ".") or p.startswith(".") for p in parts):
                self._send_json(403, {"ok": False, "error": "Acceso denegado."})
                return

            target = (frontend_root / clean_rel).resolve()
            if not target.is_relative_to(frontend_root) or not target.is_file():
                self._send_json(404, {"ok": False, "error": "Recurso no encontrado."})
                return

            is_html = target.suffix.lower() == ".html"
            if target.name == "manifest.json":
                content_type = "application/manifest+json; charset=utf-8"
            else:
                mime_type, _ = mimetypes.guess_type(str(target))
                content_type = mime_type or "application/octet-stream"
                if content_type.startswith("text/") or content_type in (
                    "application/javascript",
                    "application/json",
                ):
                    content_type += "; charset=utf-8"

            data = target.read_bytes()
            self.send_response(200)
            self._send_security_headers(is_html=is_html)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        # --------------------------------------------------------------
        # Rutas GET
        # --------------------------------------------------------------
        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            try:
                if path == "/api/auth/me":
                    user = self._current_user()
                    self._send_json(
                        200,
                        {"ok": True, "authenticated": bool(user), "user": user},
                    )
                    return

                m_qr = re.fullmatch(r"/api/codi/qr/(\d+)", path)
                if m_qr:
                    req_id = int(m_qr.group(1))
                    codi_req = app_ctx.fondos.get_codi_request(req_id)
                    if not codi_req:
                        self._send_json(404, {"ok": False, "error": "Solicitud CoDi no encontrada."})
                        return
                    user = self._current_user()
                    req_type_upper = str(codi_req.get("request_type") or "").upper()
                    if not user:
                        if not req_type_upper.startswith("QR_"):
                            self._send_json(404, {"ok": False, "error": "Solicitud CoDi no encontrada."})
                            return
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "codi_request": _sanitize_codi_request_http(codi_req, public_only=True),
                            },
                        )
                        return
                    sub = app_ctx.fondos.get_subscription(int(codi_req["subscription_id"]))
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "codi_request": _sanitize_codi_request_http(codi_req, public_only=False),
                            "subscription": _sanitize_subscription_http(sub),
                        },
                    )
                    return

                if path in ("/", "/index.html"):
                    self._serve_static("index.html")
                    return
                if not path.startswith("/api/") and not path.startswith("/webhooks/"):
                    self._serve_static(path)
                    return

                if not self._require_auth():
                    return

                if path == "/api/dashboard":
                    plan_q = qs.get("plan", [None])[0]
                    rank_q = qs.get("rank", [None])[0]
                    snapshot = _sanitize_snapshot_http(
                        app_ctx.fondos.get_dashboard_snapshot(
                            plan_override=plan_q,
                            ranking_override=rank_q,
                        )
                    )
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "pey_status": app_ctx.pey.get_status(),
                            **snapshot,
                        },
                    )
                    return

                if path == "/api/templates":
                    self._send_json(200, {"ok": True, "templates": MEXICO_SERVICE_TEMPLATES})
                    return

                if path == "/api/profile":
                    self._send_json(200, {"ok": True, "profile": app_ctx.fondos.get_profile()})
                    return

                if path == "/api/users/search":
                    q = (qs.get("q", [""])[0] or "").strip()[:60]
                    users = app_ctx.fondos.search_users(q)
                    self._send_json(200, {"ok": True, "query": q, "users": users})
                    return

                if path == "/api/friends":
                    self._send_json(200, {"ok": True, "friends": app_ctx.fondos.list_friends()})
                    return

                if path == "/api/accounts/generate-valid-clabe":
                    bank_code = "012"
                    plaza = "180"
                    acct_11 = "".join(str(secrets.randbelow(10)) for _ in range(11))
                    first_17 = f"{bank_code}{plaza}{acct_11}"
                    clabe = first_17 + compute_clabe_check_digit(first_17)
                    self._send_json(200, {"ok": True, "clabe": clabe})
                    return

                self._send_json(404, {"ok": False, "error": f"Endpoint GET no encontrado: {path}"})
            except Exception:
                self._send_json(500, {"ok": False, "error": "Error interno del servidor."})

        # --------------------------------------------------------------
        # Rutas POST / PUT
        # --------------------------------------------------------------
        def do_PUT(self) -> None:
            self.do_POST()

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            # 1. Endpoint oficial de Standard Webhooks para Pey (fail-closed sin secreto)
            if path in ("/webhooks/pey", "/webhook", "/api/webhooks/pey"):
                if (
                    not app_ctx.pey.webhook_secret
                    and os.getenv("KUKULCAN_ALLOW_UNSIGNED_WEBHOOKS") != "1"
                ):
                    self._send_json(
                        503,
                        {
                            "ok": False,
                            "error": "Webhook no habilitado: configura PEY_WEBHOOK_SECRET en .env para verificar firmas.",
                        },
                    )
                    return
                try:
                    raw_body = self._read_raw_body()
                except PayloadTooLargeError as exc:
                    self._send_json(413, {"ok": False, "error": str(exc)})
                    return
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                    return
                headers_dict = {k: v for k, v in self.headers.items()}
                status_code, resp_payload = process_pey_webhook(
                    raw_body=raw_body,
                    headers=headers_dict,
                    fondos=app_ctx.fondos,
                    webhook_secret=app_ctx.pey.webhook_secret,
                )
                self._send_json(status_code, resp_payload)
                return

            if not self._check_same_origin():
                return

            try:
                body = self._read_json_body()
            except PayloadTooLargeError as exc:
                self._send_json(413, {"ok": False, "error": str(exc)})
                return
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": f"JSON inválido: {exc}"})
                return

            try:
                # 1b. Autenticación (Registro, Login, Usuario de prueba, Logout)
                if path == "/api/auth/register":
                    client_ip = (self.client_address[0] if self.client_address else "local") or "local"
                    if not app_ctx.check_auth_rate_limit(f"{client_ip}:register", limit=15, window_seconds=300):
                        self._send_json(
                            429,
                            {"ok": False, "error": "Demasiados intentos de registro. Espera unos minutos."},
                        )
                        return
                    user = app_ctx.fondos.register_user(
                        email=str(body.get("email") or ""),
                        password=str(body.get("password") or ""),
                        display_name=str(body.get("display_name") or ""),
                    )
                    token = app_ctx.fondos.create_session(user["id"])
                    self._send_json(
                        201,
                        {"ok": True, "authenticated": True, "user": user},
                        extra_headers=[self._session_cookie_header(token)],
                    )
                    return

                if path == "/api/auth/login":
                    client_ip = (self.client_address[0] if self.client_address else "local") or "local"
                    if not app_ctx.check_auth_rate_limit(f"{client_ip}:login", limit=20, window_seconds=300):
                        self._send_json(
                            429,
                            {"ok": False, "error": "Demasiados intentos fallidos. Espera 5 minutos."},
                        )
                        return
                    user = app_ctx.fondos.authenticate_user(
                        email=str(body.get("email") or ""),
                        password=str(body.get("password") or ""),
                    )
                    if not user:
                        self._send_json(401, {"ok": False, "error": "Correo o contraseña incorrectos."})
                        return
                    token = app_ctx.fondos.create_session(user["id"])
                    self._send_json(
                        200,
                        {"ok": True, "authenticated": True, "user": user},
                        extra_headers=[self._session_cookie_header(token)],
                    )
                    return

                if path == "/api/auth/demo":
                    user = app_ctx.fondos.get_or_create_demo_user()
                    token = app_ctx.fondos.create_session(user["id"])
                    self._send_json(
                        200,
                        {"ok": True, "authenticated": True, "user": user},
                        extra_headers=[self._session_cookie_header(token)],
                    )
                    return

                if path == "/api/auth/logout":
                    app_ctx.fondos.delete_session(self._get_session_token())
                    self._send_json(
                        200,
                        {"ok": True, "authenticated": False, "user": None},
                        extra_headers=[self._clear_session_cookie_header()],
                    )
                    return

                # Excepción pública controlada para validar cobro desde enlace compartido /?qr=ID
                is_public_qr_sync = bool(re.fullmatch(r"/api/codi/qr/\d+/sync", path))
                current_user: Optional[dict[str, Any]] = self._current_user()
                if not is_public_qr_sync and not current_user:
                    self._send_json(401, {"ok": False, "error": "Inicia sesión para continuar."})
                    return

                if path == "/api/onboarding/complete" and current_user:
                    updated_u = app_ctx.fondos.set_onboarding_completed(current_user["id"], True)
                    self._send_json(200, {"ok": True, "user": updated_u})
                    return

                if path == "/api/onboarding/reset" and current_user:
                    updated_u = app_ctx.fondos.set_onboarding_completed(current_user["id"], False)
                    self._send_json(200, {"ok": True, "user": updated_u})
                    return

                # 2. Actualizar Perfil, Plan (Pluma/Serpiente), Semilla aleatoria, Sonido y Privacidad
                if path == "/api/profile":
                    app_ctx.fondos.update_profile(body)
                    if current_user and "display_name" in body:
                        app_ctx.fondos.update_user_display_name(
                            current_user["id"], str(body.get("display_name") or "")
                        )
                    snapshot = _sanitize_snapshot_http(app_ctx.fondos.get_dashboard_snapshot())
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "pey_status": app_ctx.pey.get_status(),
                            **snapshot,
                        },
                    )
                    return

                # 3. Cargar ejemplos de demostración
                if path == "/api/demo/seed":
                    created = app_ctx.fondos.seed_demo_data()
                    snapshot = _sanitize_snapshot_http(app_ctx.fondos.get_dashboard_snapshot())
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "created_count": len(created),
                            "pey_status": app_ctx.pey.get_status(),
                            **snapshot,
                        },
                    )
                    return

                # 4. Crear una Tarjeta / Fondo Destino CoDi (Individual o Grupal)
                if path == "/api/accounts":
                    alias = str(body.get("alias") or "").strip()
                    holder_name = str(body.get("holder_name") or "").strip()
                    account_scope = str(body.get("account_scope") or "individual").strip().lower()
                    bank_name = str(body.get("bank_name") or "Pey CoDi").strip()
                    card_type = str(body.get("card_type") or "fondo_codi").strip()
                    card_last4 = str(body.get("card_last4") or "").strip()
                    card_color = str(body.get("card_color") or "").strip()
                    clabe = str(body.get("clabe") or "").strip().replace(" ", "")
                    entity = str(body.get("entity") or "PERSON").strip().upper()
                    tax_id = str(body.get("tax_id") or "").strip().upper()
                    register_in_pey = bool(body.get("register_in_pey", False))

                    if not alias or not holder_name:
                        self._send_json(
                            400,
                            {"ok": False, "error": "El alias de la tarjeta/fondo y el titular son obligatorios."},
                        )
                        return

                    if clabe:
                        valid_clabe, clabe_msg = validate_clabe(clabe)
                        if not valid_clabe:
                            self._send_json(400, {"ok": False, "error": clabe_msg})
                            return
                    elif register_in_pey:
                        self._send_json(
                            400,
                            {
                                "ok": False,
                                "error": "Para registrar en Pey/Banxico ingresa una CLABE válida de 18 dígitos.",
                            },
                        )
                        return

                    pey_bank_account_id = ""
                    codi_status = "ACTIVE"
                    use_default_pey = True
                    pey_notice = None

                    if register_in_pey:
                        pey_res = app_ctx.pey.register_bank_account(
                            clabe=clabe,
                            name=holder_name,
                            alias=alias,
                            entity=entity,
                            tax_id=tax_id or None,
                        )
                        if not pey_res["ok"]:
                            self._send_json(
                                400,
                                {
                                    "ok": False,
                                    "error": f"Pey API rechazó el registro de CLABE: {pey_res.get('error')}",
                                },
                            )
                            return
                        pey_bank_account_id = str(pey_res.get("bank_account_id") or "")
                        codi_status = str(pey_res.get("codi_status") or "PENDING")
                        use_default_pey = False
                        pey_notice = f"CLABE registrada en Pey ({pey_bank_account_id} — estatus: {codi_status})."

                    account = app_ctx.fondos.create_account(
                        alias=alias,
                        account_scope=account_scope,
                        holder_name=holder_name,
                        bank_name=bank_name,
                        card_type=card_type,
                        card_last4=card_last4,
                        card_color=card_color,
                        clabe=clabe,
                        entity=entity,
                        tax_id=tax_id,
                        pey_bank_account_id=pey_bank_account_id,
                        use_default_pey=use_default_pey,
                        codi_status=codi_status,
                    )
                    self._send_json(
                        201,
                        {"ok": True, "account": _sanitize_account_http(account), "notice": pey_notice},
                    )
                    return

                # 5. Vincular cuenta bancaria (CLABE / tarjeta) a un fondo existente
                m_acc_link = re.fullmatch(r"/api/accounts/(\d+)/link-bank", path)
                if m_acc_link:
                    acc_id = int(m_acc_link.group(1))
                    acc = app_ctx.fondos.get_account(acc_id)
                    if not acc:
                        self._send_json(404, {"ok": False, "error": "Fondo o tarjeta no encontrado."})
                        return

                    bank_name = str(body.get("bank_name") or "").strip()
                    holder_name = str(body.get("holder_name") or "").strip()
                    alias = str(body.get("alias") or "").strip() or acc["alias"]
                    clabe = str(body.get("clabe") or "").strip().replace(" ", "")
                    card_last4 = str(body.get("card_last4") or "").strip()
                    entity = str(body.get("entity") or "PERSON").strip().upper()
                    tax_id = str(body.get("tax_id") or "").strip().upper()
                    register_in_pey = bool(body.get("register_in_pey", False))

                    if not bank_name or not holder_name:
                        self._send_json(
                            400,
                            {"ok": False, "error": "Selecciona tu banco e ingresa el nombre del titular."},
                        )
                        return

                    has_existing_clabe = bool(acc.get("clabe"))
                    has_existing_last4 = bool(acc.get("card_last4"))
                    if (
                        not clabe
                        and not re.fullmatch(r"\d{4}", card_last4)
                        and not has_existing_clabe
                        and not has_existing_last4
                    ):
                        self._send_json(
                            400,
                            {"ok": False, "error": "Ingresa tu CLABE de 18 dígitos o los últimos 4 dígitos de tu tarjeta."},
                        )
                        return

                    if clabe:
                        valid_clabe, clabe_msg = validate_clabe(clabe)
                        if not valid_clabe:
                            self._send_json(400, {"ok": False, "error": clabe_msg})
                            return
                    elif register_in_pey and not has_existing_clabe:
                        self._send_json(
                            400,
                            {"ok": False, "error": "Para activar recepción directa por CLABE ingresa los 18 dígitos."},
                        )
                        return

                    effective_clabe = clabe or str(acc.get("clabe") or "")
                    effective_tax_id = tax_id or str(acc.get("tax_id") or "")
                    clabe_changed = bool(clabe and clabe != str(acc.get("clabe") or ""))

                    pey_bank_account_id: Optional[str] = None
                    codi_status: Optional[str] = None
                    use_default_pey: Optional[bool] = None
                    if clabe_changed and not register_in_pey:
                        pey_bank_account_id = ""
                        codi_status = "ACTIVE"
                        use_default_pey = True
                    elif not acc.get("pey_bank_account_id") and not register_in_pey:
                        codi_status = "ACTIVE"
                        use_default_pey = True
                    notice = "Cuenta bancaria vinculada y protegida en tu fondo."

                    if register_in_pey and effective_clabe:
                        pey_res = app_ctx.pey.register_bank_account(
                            clabe=effective_clabe,
                            name=holder_name,
                            alias=alias,
                            entity=entity,
                            tax_id=effective_tax_id or None,
                        )
                        if not pey_res["ok"]:
                            self._send_json(
                                400,
                                {"ok": False, "error": f"No se pudo activar la CLABE en CoDi: {pey_res.get('error')}"},
                            )
                            return
                        pey_bank_account_id = str(pey_res.get("bank_account_id") or "")
                        codi_status = str(pey_res.get("codi_status") or "PENDING")
                        use_default_pey = False
                        notice = "Cuenta bancaria vinculada y enviada a validación CoDi."

                    updated_acc = app_ctx.fondos.link_bank_to_account(
                        account_id=acc_id,
                        bank_name=bank_name,
                        holder_name=holder_name,
                        clabe=clabe,
                        card_last4=card_last4,
                        alias=alias,
                        entity=entity,
                        tax_id=tax_id,
                        pey_bank_account_id=pey_bank_account_id,
                        use_default_pey=use_default_pey,
                        codi_status=codi_status,
                    )
                    self._send_json(
                        200,
                        {"ok": True, "account": _sanitize_account_http(updated_acc), "notice": notice},
                    )
                    return

                # 5b. Actualizar estatus de cuenta en Pey
                m_acc_refresh = re.fullmatch(r"/api/accounts/(\d+)/refresh", path)
                if m_acc_refresh:
                    acc_id = int(m_acc_refresh.group(1))
                    acc = app_ctx.fondos.get_account(acc_id)
                    if not acc:
                        self._send_json(404, {"ok": False, "error": "Tarjeta o fondo no encontrado."})
                        return
                    if not acc.get("pey_bank_account_id"):
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "account": _sanitize_account_http(acc),
                                "message": "Tu fondo está listo para recibir pagos con CoDi.",
                            },
                        )
                        return
                    pey_res = app_ctx.pey.get_bank_account(acc["pey_bank_account_id"])
                    if not pey_res["ok"]:
                        self._send_json(400, {"ok": False, "error": pey_res.get("error")})
                        return
                    new_status = str(pey_res.get("codi_status") or acc["codi_status"])
                    app_ctx.fondos.update_account_codi_status(new_status, account_id=acc_id)
                    self._send_json(
                        200,
                        {"ok": True, "account": _sanitize_account_http(app_ctx.fondos.get_account(acc_id))},
                    )
                    return

                # 6. Crear Suscripción, Renta o Servicio Periódico
                if path == "/api/subscriptions":
                    name = str(body.get("name") or "").strip()
                    if not name:
                        self._send_json(400, {"ok": False, "error": "El nombre del pago es obligatorio."})
                        return
                    total_amt = _parse_finite_float(body.get("total_amount"), "total_amount", allow_zero=False)
                    sub = app_ctx.fondos.create_subscription(
                        name=name,
                        category=str(body.get("category") or "suscripcion"),
                        subscription_group=(
                            str(body["subscription_group"])
                            if body.get("subscription_group") is not None
                            else None
                        ),
                        service_subtype=str(body.get("service_subtype") or ""),
                        notes=str(body.get("notes") or ""),
                        review_status=str(body.get("review_status") or "CONFIRMADO"),
                        total_amount=total_amt,
                        billing_cycle=str(body.get("billing_cycle") or "mensual"),
                        saving_frequency=str(body.get("saving_frequency") or "diario"),
                        next_due_date=str(body.get("next_due_date") or ""),
                        participants_count=int(body.get("participants_count") or 1),
                        destination_account_id=(
                            int(body["destination_account_id"])
                            if body.get("destination_account_id")
                            else None
                        ),
                    )
                    self._send_json(201, {"ok": True, "subscription": _sanitize_subscription_http(sub)})
                    return

                # 7. Avanzar ciclo de un pago periódico
                m_sub_adv = re.fullmatch(r"/api/subscriptions/(\d+)/advance-cycle", path)
                if m_sub_adv:
                    sub_id = int(m_sub_adv.group(1))
                    updated = app_ctx.fondos.advance_subscription_cycle(sub_id)
                    if not updated:
                        self._send_json(404, {"ok": False, "error": "Pago periódico no encontrado."})
                        return
                    self._send_json(200, {"ok": True, "subscription": _sanitize_subscription_http(updated)})
                    return

                # 8. Generar Código QR CoDi real en Pey (Individual, Grupal o Plan Diario Completo)
                if path == "/api/codi/qr":
                    request_type = str(body.get("request_type") or "QR_PERSONAL").upper()
                    if request_type not in ("QR_PERSONAL", "QR_COMPARTIDO", "QR_PLAN_DIARIO"):
                        request_type = "QR_PERSONAL"

                    raw_allocs = body.get("allocations") if isinstance(body.get("allocations"), list) else []
                    clean_allocs: list[dict[str, Any]] = []
                    if request_type == "QR_PLAN_DIARIO":
                        if raw_allocs:
                            for item in raw_allocs:
                                if not isinstance(item, dict):
                                    continue
                                s_id = int(item.get("subscription_id") or 0)
                                s_amt = _parse_finite_float(item.get("amount"), "allocations.amount", allow_zero=False)
                                if s_id > 0 and s_amt > 0:
                                    s_obj = app_ctx.fondos.get_subscription(s_id)
                                    if s_obj:
                                        clean_allocs.append({
                                            "subscription_id": s_id,
                                            "name": s_obj["name"],
                                            "amount": s_amt,
                                        })
                        else:
                            scope_q = str(body.get("scope") or "all").strip().lower()
                            for s_obj in app_ctx.fondos.list_subscriptions():
                                if scope_q in ("individual", "grupal") and s_obj.get("subscription_group") != scope_q:
                                    continue
                                if float(s_obj.get("recommended_today") or 0.0) > 0:
                                    clean_allocs.append({
                                        "subscription_id": int(s_obj["id"]),
                                        "name": s_obj["name"],
                                        "amount": round(float(s_obj["recommended_today"]), 2),
                                    })

                    sub_id = int(body.get("subscription_id") or (clean_allocs[0]["subscription_id"] if clean_allocs else 0))
                    sub = app_ctx.fondos.get_subscription(sub_id) if sub_id else None
                    if not sub:
                        all_subs = app_ctx.fondos.list_subscriptions()
                        sub = all_subs[0] if all_subs else None
                        if sub:
                            sub_id = int(sub["id"])
                    if not sub:
                        self._send_json(404, {"ok": False, "error": "Agrega al menos un pago periódico antes de generar un cobro CoDi."})
                        return

                    acc_id = int(body.get("destination_account_id") or sub["destination_account_id"])
                    acc = app_ctx.fondos.get_account(acc_id)
                    if not acc:
                        self._send_json(404, {"ok": False, "error": "Tarjeta o fondo destino no encontrado."})
                        return

                    default_amt = round(sum(a["amount"] for a in clean_allocs), 2) if clean_allocs else 0.0
                    amount = _parse_finite_float(body.get("amount", default_amt), "amount", allow_zero=True)
                    expected_payers = max(
                        1,
                        min(
                            50,
                            int(
                                body.get("expected_payers")
                                or (sub["participants_count"] if request_type == "QR_COMPARTIDO" else 1)
                            ),
                        ),
                    )
                    raw_exp = body.get("expiration_seconds")
                    exp_int = 3600 if raw_exp is None or raw_exp == "" else int(raw_exp)
                    expiration = 0 if exp_int == 0 else max(360, min(604800, exp_int))
                    raw_concept = str(body.get("concept") or "").strip()
                    if not raw_concept:
                        if request_type == "QR_PLAN_DIARIO":
                            raw_concept = f"Plan diario Kukulcan ({len(clean_allocs) or 1} pagos)"
                        elif request_type == "QR_COMPARTIDO":
                            raw_concept = f"Cuota {sub['name']}"
                        else:
                            raw_concept = f"Aporte {sub['name']}"
                    concept = sanitize_codi_concept(raw_concept)
                    num_ref = app_ctx.fondos.next_num_ref(sub_id)

                    pey_bank_id: Optional[str] = None
                    routing_mode = "default_pey_account"
                    routing_note: Optional[str] = None
                    if (
                        not acc.get("use_default_pey")
                        and acc.get("pey_bank_account_id")
                        and acc.get("codi_status") == "ACTIVE"
                    ):
                        pey_bank_id = str(acc["pey_bank_account_id"])
                        routing_mode = "registered_account"
                    elif not acc.get("use_default_pey") and acc.get("pey_bank_account_id"):
                        routing_note = (
                            "Tu CLABE aún está en validación CoDi; este cobro se emitirá en tu cuenta receptora CoDi predeterminada."
                        )

                    metadata = {
                        "app": "kukulcan",
                        "subscription_id": sub_id,
                        "destination_account_id": acc_id,
                        "request_type": request_type,
                    }

                    pey_res = app_ctx.pey.create_codi_qr(
                        amount=amount,
                        concept=concept,
                        expiration=expiration,
                        num_ref=num_ref,
                        bank_account_id=pey_bank_id,
                        metadata=metadata,
                    )

                    if not pey_res["ok"]:
                        self._send_json(
                            502,
                            {
                                "ok": False,
                                "error": f"No se pudo generar el código QR CoDi: {pey_res.get('error')}",
                                "pey_status_code": pey_res.get("status_code"),
                            },
                        )
                        return

                    saved_req = app_ctx.fondos.save_codi_request(
                        subscription_id=sub_id,
                        destination_account_id=acc_id,
                        pey_codi_qr_id=str(pey_res.get("codi_qr_id") or ""),
                        request_type=request_type,
                        qr_string=str(pey_res.get("qr_string") or ""),
                        amount=amount,
                        concept=concept,
                        num_ref=num_ref,
                        expiration_seconds=expiration,
                        expected_payers=expected_payers,
                        status=str(pey_res.get("status") or "ACTIVE"),
                        raw_pey_response=pey_res.get("data") if isinstance(pey_res.get("data"), dict) else {},
                        allocations=clean_allocs,
                    )
                    safe_saved = _sanitize_codi_request_http(saved_req, public_only=False)
                    if isinstance(safe_saved, dict):
                        safe_saved["routing_mode"] = routing_mode
                        if routing_note:
                            safe_saved["routing_note"] = routing_note
                    self._send_json(
                        201,
                        {
                            "ok": True,
                            "codi_request": safe_saved,
                            "routing_mode": routing_mode,
                            "routing_note": routing_note,
                        },
                    )
                    return

                # 9. Enviar Notificación Push CoDi a celular de 10 dígitos
                if path == "/api/codi/push":
                    request_type = str(body.get("request_type") or "PUSH_PERSONAL").upper()
                    if request_type not in ("PUSH_PERSONAL", "PUSH_PLAN_DIARIO"):
                        request_type = "PUSH_PERSONAL"

                    raw_allocs = body.get("allocations") if isinstance(body.get("allocations"), list) else []
                    clean_allocs: list[dict[str, Any]] = []
                    if request_type == "PUSH_PLAN_DIARIO":
                        for item in raw_allocs:
                            if not isinstance(item, dict):
                                continue
                            s_id = int(item.get("subscription_id") or 0)
                            s_amt = _parse_finite_float(item.get("amount"), "allocations.amount", allow_zero=False)
                            if s_id > 0 and s_amt > 0:
                                s_obj = app_ctx.fondos.get_subscription(s_id)
                                if s_obj:
                                    clean_allocs.append({
                                        "subscription_id": s_id,
                                        "name": s_obj["name"],
                                        "amount": s_amt,
                                    })

                    sub_id = int(body.get("subscription_id") or (clean_allocs[0]["subscription_id"] if clean_allocs else 0))
                    sub = app_ctx.fondos.get_subscription(sub_id) if sub_id else None
                    if not sub:
                        all_subs = app_ctx.fondos.list_subscriptions()
                        sub = all_subs[0] if all_subs else None
                        if sub:
                            sub_id = int(sub["id"])
                    if not sub:
                        self._send_json(404, {"ok": False, "error": "Agrega al menos un pago periódico antes de enviar un cobro CoDi."})
                        return

                    acc_id = int(body.get("destination_account_id") or sub["destination_account_id"])
                    acc = app_ctx.fondos.get_account(acc_id)
                    if not acc:
                        self._send_json(404, {"ok": False, "error": "Tarjeta o fondo destino no encontrado."})
                        return

                    phone = str(body.get("phone") or "").strip()
                    amount = _parse_finite_float(body.get("amount"), "amount", allow_zero=False)
                    concept = sanitize_codi_concept(
                        str(body.get("concept") or (f"Plan diario Kukulcan" if request_type == "PUSH_PLAN_DIARIO" else f"Aporte {sub['name']}"))
                    )
                    num_ref = app_ctx.fondos.next_num_ref(sub_id)

                    pey_bank_id = None
                    routing_mode = "default_pey_account"
                    routing_note = None
                    if (
                        not acc.get("use_default_pey")
                        and acc.get("pey_bank_account_id")
                        and acc.get("codi_status") == "ACTIVE"
                    ):
                        pey_bank_id = str(acc["pey_bank_account_id"])
                        routing_mode = "registered_account"
                    elif not acc.get("use_default_pey") and acc.get("pey_bank_account_id"):
                        routing_note = (
                            "Tu CLABE aún está en validación CoDi; esta notificación se emitirá en tu cuenta receptora CoDi predeterminada."
                        )

                    metadata = {
                        "app": "kukulcan",
                        "subscription_id": sub_id,
                        "destination_account_id": acc_id,
                        "request_type": request_type,
                    }

                    pey_res = app_ctx.pey.create_codi_push(
                        phone=phone,
                        amount=amount,
                        concept=concept,
                        bank_account_id=pey_bank_id,
                        num_ref=num_ref,
                        metadata=metadata,
                    )

                    if not pey_res["ok"]:
                        self._send_json(
                            502,
                            {
                                "ok": False,
                                "error": f"No se pudo enviar la notificación CoDi: {pey_res.get('error')}",
                                "pey_status_code": pey_res.get("status_code"),
                            },
                        )
                        return

                    saved_req = app_ctx.fondos.save_codi_request(
                        subscription_id=sub_id,
                        destination_account_id=acc_id,
                        pey_codi_qr_id=str(pey_res.get("codi_push_id") or ""),
                        request_type=request_type,
                        qr_string="",
                        amount=amount,
                        concept=concept,
                        num_ref=num_ref,
                        phone=re.sub(r"\D", "", phone),
                        expiration_seconds=600,
                        expected_payers=1,
                        status="ACTIVE",
                        raw_pey_response=pey_res.get("data") if isinstance(pey_res.get("data"), dict) else {},
                        allocations=clean_allocs,
                    )
                    safe_saved = _sanitize_codi_request_http(saved_req, public_only=False)
                    if isinstance(safe_saved, dict):
                        safe_saved["routing_mode"] = routing_mode
                        if routing_note:
                            safe_saved["routing_note"] = routing_note
                    self._send_json(
                        201,
                        {
                            "ok": True,
                            "codi_request": safe_saved,
                            "routing_mode": routing_mode,
                            "routing_note": routing_note,
                        },
                    )
                    return

                # 10. Sincronizar pagos reales de un QR en Pey API
                m_sync = re.fullmatch(r"/api/codi/qr/(\d+)/sync", path)
                if m_sync:
                    req_id = int(m_sync.group(1))
                    codi_req = app_ctx.fondos.get_codi_request(req_id)
                    if not codi_req:
                        self._send_json(404, {"ok": False, "error": "Solicitud CoDi no encontrada."})
                        return
                    if not current_user and not str(codi_req.get("request_type") or "").upper().startswith("QR_"):
                        self._send_json(404, {"ok": False, "error": "Solicitud CoDi no encontrada."})
                        return

                    pey_qr_id = codi_req.get("pey_codi_qr_id")
                    if not pey_qr_id:
                        self._send_json(400, {"ok": False, "error": "Sin codiQrId de Pey asociado."})
                        return

                    tx_res = app_ctx.pey.get_qr_transactions(pey_qr_id)
                    if not tx_res["ok"]:
                        self._send_json(
                            502,
                            {"ok": False, "error": f"No se pudieron consultar transacciones en Pey: {tx_res.get('error')}"},
                        )
                        return

                    newly_recorded = 0
                    for tx in tx_res.get("transactions", []):
                        if not isinstance(tx, dict):
                            continue
                        tx_status = str(tx.get("status") or "PAID").upper()
                        if tx_status not in ("PAID", "COMPLETED", "SUCCESS", "APPROVED"):
                            continue
                        tx_id = str(tx.get("transactionId") or tx.get("id") or "")
                        tx_amount = float(tx.get("amount") or codi_req.get("amount") or 0.0)
                        if not tx_id or not math.isfinite(tx_amount) or tx_amount <= 0:
                            continue
                        payer = str(
                            tx.get("payerName")
                            or (tx.get("metadata") or {}).get("payerName")
                            or "Pago verificado con CoDi"
                        )
                        rec = app_ctx.fondos.record_contribution(
                            subscription_id=int(codi_req["subscription_id"]),
                            codi_request_id=req_id,
                            amount=tx_amount,
                            pey_transaction_id=tx_id,
                            contributor_label=payer,
                            source="PEY_API_SYNC",
                        )
                        if rec.get("recorded"):
                            newly_recorded += 1

                    refreshed_req = app_ctx.fondos.get_codi_request(req_id)
                    if not current_user:
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "newly_recorded": newly_recorded,
                                "codi_request": _sanitize_codi_request_http(refreshed_req, public_only=True),
                            },
                        )
                        return
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "newly_recorded": newly_recorded,
                            "total_remote_transactions": len(tx_res.get("transactions", [])),
                            "codi_request": _sanitize_codi_request_http(refreshed_req, public_only=False),
                            "subscription": _sanitize_subscription_http(
                                app_ctx.fondos.get_subscription(int(codi_req["subscription_id"]))
                            ),
                        },
                    )
                    return

                # 11. Gestión de amigos e invitaciones a pagos grupales
                if path == "/api/friends":
                    pub_uid = str(body.get("public_user_id") or "").strip()
                    friend = app_ctx.fondos.add_friend(pub_uid)
                    snapshot = _sanitize_snapshot_http(app_ctx.fondos.get_dashboard_snapshot())
                    self._send_json(
                        201,
                        {
                            "ok": True,
                            "friend": friend,
                            "pey_status": app_ctx.pey.get_status(),
                            **snapshot,
                        },
                    )
                    return

                if path == "/api/group-invites":
                    sub_id = int(body.get("subscription_id") or 0)
                    friend_uid = str(body.get("friend_user_id") or "").strip()
                    allow_expand = bool(body.get("allow_expand", False))
                    try:
                        member = app_ctx.fondos.invite_friend_to_group(
                            sub_id, friend_uid, allow_expand=allow_expand
                        )
                    except GroupCapacityLimitError as cap_err:
                        self._send_json(
                            409,
                            {
                                "ok": False,
                                "limit_reached": True,
                                "current_count": cap_err.current_count,
                                "max_participants": cap_err.max_participants,
                                "subscription_name": cap_err.subscription_name,
                                "error": str(cap_err),
                            },
                        )
                        return
                    snapshot = _sanitize_snapshot_http(app_ctx.fondos.get_dashboard_snapshot())
                    self._send_json(
                        201,
                        {
                            "ok": True,
                            "member": member,
                            "pey_status": app_ctx.pey.get_status(),
                            **snapshot,
                        },
                    )
                    return

                m_sub_parts = re.fullmatch(r"/api/subscriptions/(\d+)/participants", path)
                if m_sub_parts:
                    sub_id = int(m_sub_parts.group(1))
                    raw_cnt = body.get("participants_count")
                    new_cnt = int(raw_cnt) if raw_cnt is not None else None
                    updated_info = app_ctx.fondos.expand_group_participants(sub_id, new_cnt)
                    snapshot = _sanitize_snapshot_http(app_ctx.fondos.get_dashboard_snapshot())
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            **updated_info,
                            "pey_status": app_ctx.pey.get_status(),
                            **snapshot,
                        },
                    )
                    return

                m_acc_inv = re.fullmatch(r"/api/group-invites/(\d+)/accept", path)
                if m_acc_inv:
                    mem_id = int(m_acc_inv.group(1))
                    updated = app_ctx.fondos.accept_group_invite(mem_id)
                    if not updated:
                        self._send_json(404, {"ok": False, "error": "Invitación no encontrada."})
                        return
                    snapshot = _sanitize_snapshot_http(app_ctx.fondos.get_dashboard_snapshot())
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "member": updated,
                            "pey_status": app_ctx.pey.get_status(),
                            **snapshot,
                        },
                    )
                    return

                # 12. Prueba local firmada del pipeline Standard Webhooks
                if path == "/api/webhooks/test":
                    if os.getenv("KUKULCAN_ENABLE_DEMO_WEBHOOK", "1") == "0":
                        self._send_json(
                            403,
                            {"ok": False, "error": "La simulación local de pagos está desactivada en este entorno."},
                        )
                        return
                    req_id = int(body.get("codi_request_id") or 0)
                    codi_req = app_ctx.fondos.get_codi_request(req_id)
                    if not codi_req:
                        self._send_json(404, {"ok": False, "error": "Solicitud CoDi no encontrada."})
                        return

                    raw_sim_amt = body.get("amount") or codi_req["amount"] or 50.0
                    sim_amount = _parse_finite_float(raw_sim_amt, "amount", allow_zero=False)
                    contributor = str(body.get("contributor_label") or "Participante CoDi").strip()[:60]

                    event_type = (
                        "codi.pn.payment_received"
                        if str(codi_req["request_type"]).startswith("PUSH_")
                        else "codi.qr.payment_received"
                    )
                    fake_payload = {
                        "type": event_type,
                        "codiQrId": codi_req["pey_codi_qr_id"],
                        "transactionId": f"test_txn_{uuid.uuid4().hex[:14]}",
                        "amount": sim_amount,
                        "concept": codi_req["concept"],
                        "numRef": codi_req["num_ref"],
                        "metadata": {
                            "subscription_id": codi_req["subscription_id"],
                            "codi_request_id": codi_req["id"],
                            "contributor_label": contributor,
                        },
                    }
                    raw_event = json.dumps(fake_payload).encode("utf-8")
                    secret_for_sig = app_ctx.pey.webhook_secret or "whsec_dGVzdF9sb2NhbF9zZWNyZXRfa3VrdWxjYW4="
                    signed_headers = sign_standard_webhook(raw_event, secret_for_sig)

                    status_code, wh_result = process_pey_webhook(
                        raw_body=raw_event,
                        headers=signed_headers,
                        fondos=app_ctx.fondos,
                        webhook_secret=secret_for_sig,
                        source_override="WEBHOOK_LOCAL_TEST",
                    )
                    self._send_json(
                        status_code,
                        {
                            **wh_result,
                            "codi_request": _sanitize_codi_request_http(
                                app_ctx.fondos.get_codi_request(req_id), public_only=False
                            ),
                            "subscription": _sanitize_subscription_http(
                                app_ctx.fondos.get_subscription(int(codi_req["subscription_id"]))
                            ),
                        },
                    )
                    return

                self._send_json(404, {"ok": False, "error": f"Endpoint POST no encontrado: {path}"})
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            except Exception:
                self._send_json(500, {"ok": False, "error": "Error interno del servidor."})

        # --------------------------------------------------------------
        # Rutas DELETE
        # --------------------------------------------------------------
        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                if not self._check_same_origin():
                    return
                if not self._require_auth():
                    return
                m_del = re.fullmatch(r"/api/subscriptions/(\d+)", path)
                if m_del:
                    sub_id = int(m_del.group(1))
                    deleted = app_ctx.fondos.delete_subscription(sub_id)
                    if not deleted:
                        self._send_json(404, {"ok": False, "error": "Pago no encontrado."})
                        return
                    self._send_json(200, {"ok": True, "deleted_id": sub_id})
                    return

                m_del_acc = re.fullmatch(r"/api/accounts/(\d+)", path)
                if m_del_acc:
                    acc_id = int(m_del_acc.group(1))
                    ok_del, msg = app_ctx.fondos.delete_account(acc_id)
                    if not ok_del:
                        self._send_json(400, {"ok": False, "error": msg})
                        return
                    self._send_json(200, {"ok": True, "deleted_id": acc_id, "message": msg})
                    return

                m_del_friend = re.fullmatch(r"/api/friends/(\d+)", path)
                if m_del_friend:
                    fid = int(m_del_friend.group(1))
                    if not app_ctx.fondos.remove_friend(fid):
                        self._send_json(404, {"ok": False, "error": "Amigo no encontrado."})
                        return
                    self._send_json(200, {"ok": True, "deleted_id": fid})
                    return

                m_del_inv = re.fullmatch(r"/api/group-invites/(\d+)", path)
                if m_del_inv:
                    mid = int(m_del_inv.group(1))
                    if not app_ctx.fondos.remove_group_member(mid):
                        self._send_json(404, {"ok": False, "error": "Miembro o invitación no encontrada."})
                        return
                    self._send_json(200, {"ok": True, "deleted_id": mid})
                    return

                self._send_json(404, {"ok": False, "error": f"Endpoint DELETE no encontrado: {path}"})
            except Exception:
                self._send_json(500, {"ok": False, "error": "Error interno del servidor."})

    return KukulcanRequestHandler


def run_server(host: str = "0.0.0.0", port: int = 8000) -> None:
    app_ctx = KukulcanApp()
    handler_cls = create_handler_class(app_ctx)
    server = ThreadingHTTPServer((host, port), handler_cls)
    pey_info = app_ctx.pey.get_status()
    print("=" * 64)
    print(f"Kukulcán App Móvil iniciada en: http://127.0.0.1:{port}")
    print(f"(Accesible desde teléfonos en tu red Wi-Fi vía puerto {port})")
    print(f"Pey API ({pey_info['base_url']}): {pey_info['masked_key']}")
    print(f"Endpoint Standard Webhooks Pey: http://127.0.0.1:{port}/webhooks/pey")
    print("=" * 64)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDeteniendo servidor Kukulcán...")
    finally:
        server.server_close()


if __name__ == "__main__":
    host_env = os.getenv("HOST", "0.0.0.0")
    port_env = int(os.getenv("PORT", "8000"))
    run_server(host=host_env, port=port_env)
