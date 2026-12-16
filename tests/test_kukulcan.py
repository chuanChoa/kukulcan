"""Suite completa de pruebas de funcionalidad, matemáticas, diseño, integridad y seguridad de Kukulcán."""

from __future__ import annotations

import http.client
import json
import re
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import date, timedelta
from http.cookiejar import CookieJar
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from backend.calculadora import (
    MEXICO_SERVICE_TEMPLATES,
    build_daily_schedule_pluma,
    build_daily_schedule_serpiente,
    calculate_subscription_metrics,
    rank_subscriptions,
)
from backend.crypto import FieldCipher
from backend.fondos import FondosManager
from backend.pey_client import (
    PeyClient,
    compute_clabe_check_digit,
    load_pey_config,
    validate_clabe,
)
from backend.server import KukulcanApp, create_handler_class
from backend.webhook import process_pey_webhook, sign_standard_webhook, verify_standard_webhook

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestKukulcanIntegrityAndSecurity(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Matemáticas: Forma Pluma y Forma Serpiente aleatoria por semilla
    # ------------------------------------------------------------------
    def test_serpiente_seeded_random_bounded_range_and_exact_sum(self) -> None:
        # Ejemplo del rango ~45-70 MXN: $575 MXN en 10 días (promedio $57.50)
        sched_a = build_daily_schedule_serpiente(575.0, 10, seed=4207, item_salt=1)
        sched_a_repeat = build_daily_schedule_serpiente(575.0, 10, seed=4207, item_salt=1)
        sched_b = build_daily_schedule_serpiente(575.0, 10, seed=91823, item_salt=1)

        # Determinismo con la misma semilla y cambio al cambiar semilla
        self.assertEqual(sched_a, sched_a_repeat)
        self.assertNotEqual(sched_a, sched_b)

        # Suma exacta y rango acotado (~$44-$71)
        for sched in (sched_a, sched_b):
            self.assertEqual(len(sched), 10)
            self.assertAlmostEqual(sum(sched), 575.0, places=2)
            for amt in sched:
                self.assertGreaterEqual(amt, 44.0)
                self.assertLessEqual(amt, 71.0)
            # Debe tener variación real (no todos los días idénticos)
            self.assertGreater(len(set(sched)), 1)

        # Verificar invariante de suma exacta en múltiples combinaciones pares, impares y con centavos
        for rem, days in [(100.0, 5), (100.01, 3), (369.0, 12), (9000.0, 18), (45.50, 1)]:
            pluma = build_daily_schedule_pluma(rem, days)
            serp = build_daily_schedule_serpiente(rem, days, seed=777, item_salt=3)
            self.assertEqual(len(pluma), days)
            self.assertEqual(len(serp), days)
            self.assertAlmostEqual(sum(pluma), rem, places=2)
            self.assertAlmostEqual(sum(serp), rem, places=2)

    def test_minus_one_day_cutoff_and_days_carousel(self) -> None:
        ref_today = date(2026, 12, 10)
        sub = {
            "id": 7,
            "name": "Netflix Premium 4K",
            "category": "suscripcion",
            "subscription_group": "grupal",
            "total_amount": 369.0,
            "saved_amount": 0.0,
            "billing_cycle": "mensual",
            "next_due_date": "2026-12-21",  # 11 días calendario -> -1 día = 10 días efectivos
            "participants_count": 4,
            "destination_account_id": 2,
        }
        m_pluma = calculate_subscription_metrics(sub, plan_mode="pluma", today=ref_today)
        self.assertEqual(m_pluma["calendar_days_until_due"], 11)
        self.assertEqual(m_pluma["effective_days_remaining"], 10)
        self.assertEqual(m_pluma["effective_cutoff_date"], "2026-12-20")
        self.assertEqual(m_pluma["schedule_preview"][0]["label"], "Hoy")
        self.assertEqual(m_pluma["schedule_preview"][1]["label"], "Mañana")
        self.assertEqual(m_pluma["schedule_total_check"], 369.0)

    # ------------------------------------------------------------------
    # 2. Plantillas genéricas sin marcas + Auto-etiqueta Suscripción Grupal
    # ------------------------------------------------------------------
    def test_mexico_templates_prices_and_group_tagging(self) -> None:
        by_id = {t["id"]: t for t in MEXICO_SERVICE_TEMPLATES}

        # Categorías genéricas sin marcas comerciales
        self.assertEqual(by_id["streaming_individual"]["subscription_group"], "individual")
        self.assertEqual(by_id["streaming_duo"]["subscription_group"], "grupal")
        self.assertEqual(by_id["streaming_familiar"]["subscription_group"], "grupal")

        self.assertEqual(by_id["musica_individual"]["subscription_group"], "individual")
        self.assertEqual(by_id["musica_duo"]["subscription_group"], "grupal")
        self.assertEqual(by_id["musica_familiar"]["subscription_group"], "grupal")

        # Todas las plantillas permiten que el usuario ingrese su monto real
        for tid in ("streaming_individual", "musica_duo", "srv_agua", "srv_luz", "srv_internet", "renta_mensual"):
            self.assertIn(tid, by_id)
            self.assertIsNone(by_id[tid]["amount"])

        # Sin nombres de marcas de terceros en plantillas
        all_names = " ".join(t["name"].lower() for t in MEXICO_SERVICE_TEMPLATES)
        for forbidden_brand in ("netflix", "spotify", "disney", "amazon", "apple", "youtube", "hbo"):
            self.assertNotIn(forbidden_brand, all_names)

    # ------------------------------------------------------------------
    # 3. Separación Cuenta Individual vs Cuenta Grupal + Integridad
    # ------------------------------------------------------------------
    def test_separated_individual_and_group_accounts_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fondos = FondosManager(db_path=Path(tmpdir) / "sep_accounts.db")
            accounts = fondos.list_accounts()
            scopes = {a["account_scope"] for a in accounts}
            self.assertIn("individual", scopes)
            self.assertIn("grupal", scopes)

            # No debe permitir eliminar la única cuenta individual ni la única grupal
            indiv_acc = fondos.get_default_account_for_scope("individual")
            group_acc = fondos.get_default_account_for_scope("grupal")
            self.assertFalse(fondos.delete_account(indiv_acc["id"])[0])
            self.assertFalse(fondos.delete_account(group_acc["id"])[0])

            # Crear suscripción individual y grupal sin especificar cuenta -> ruteo automático
            due = (date.today() + timedelta(days=12)).isoformat()
            s_ind = fondos.create_subscription(
                name="Spotify Individual",
                category="suscripcion",
                subscription_group="individual",
                total_amount=139.0,
                billing_cycle="mensual",
                next_due_date=due,
            )
            s_grp = fondos.create_subscription(
                name="Spotify Dúo",
                category="suscripcion",
                subscription_group="grupal",
                total_amount=189.0,
                billing_cycle="mensual",
                next_due_date=due,
                participants_count=2,
            )
            self.assertEqual(s_ind["destination_account_id"], indiv_acc["id"])
            self.assertEqual(s_grp["destination_account_id"], group_acc["id"])

            snap = fondos.get_dashboard_snapshot()
            self.assertEqual(snap["summary"]["individual_account_summary"]["target_amount"], 139.0)
            self.assertEqual(snap["summary"]["grupal_account_summary"]["target_amount"], 189.0)

    # ------------------------------------------------------------------
    # 4. Seguridad Webhooks (firma, replay attack, idempotencia)
    # ------------------------------------------------------------------
    def test_webhook_security_replay_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fondos = FondosManager(db_path=Path(tmpdir) / "wh_sec.db")
            sub = fondos.create_subscription(
                name="Spotify Dúo",
                category="suscripcion",
                subscription_group="grupal",
                total_amount=189.0,
                billing_cycle="mensual",
                next_due_date="2026-12-24",
                participants_count=2,
            )
            qr = fondos.save_codi_request(
                subscription_id=sub["id"],
                destination_account_id=sub["destination_account_id"],
                pey_codi_qr_id="01JSECQR1",
                request_type="QR_COMPARTIDO",
                qr_string="CODI_QR",
                amount=94.5,
                concept="Spotify Duo",
                num_ref="55001",
                expected_payers=2,
            )
            secret = "whsec_dGVzdF9zZWNyZXRfa3VrdWxjYW5fMjAyNg=="
            payload = json.dumps({
                "type": "codi.qr.payment_received",
                "codiQrId": "01JSECQR1",
                "transactionId": "TXN_UNIQUE_01",
                "amount": 94.5,
                "numRef": "55001",
            }).encode("utf-8")

            # Replay attack: timestamp de hace 20 minutos -> 401
            old_ts = int(time.time()) - 1200
            old_headers = sign_standard_webhook(payload, secret, timestamp=old_ts)
            self.assertFalse(verify_standard_webhook(payload, old_headers, secret)[0])
            code_old, _ = process_pey_webhook(payload, old_headers, fondos, webhook_secret=secret)
            self.assertEqual(code_old, 401)

            # Firma válida -> 200 y acredita 1 sola vez aunque se repita
            valid_headers = sign_standard_webhook(payload, secret)
            c1, r1 = process_pey_webhook(payload, valid_headers, fondos, webhook_secret=secret)
            c2, r2 = process_pey_webhook(payload, valid_headers, fondos, webhook_secret=secret)
            self.assertEqual(c1, 200)
            self.assertTrue(r1["result"]["recorded"])
            self.assertEqual(c2, 200)
            self.assertTrue(r2["result"]["duplicate"])
            self.assertEqual(fondos.get_subscription(sub["id"])["saved_amount"], 94.5)

    # ------------------------------------------------------------------
    # 5. Seguridad HTTP, CSP, Path Traversal, DoS 413, No Leak de API Key
    # ------------------------------------------------------------------
    def test_http_security_headers_validation_and_seed_api(self) -> None:
        cfg = load_pey_config()
        raw_api_key = cfg["api_key"] or ""
        self.assertTrue(bool(raw_api_key), "Debe existir PEY.API.KEY en .env")

        with tempfile.TemporaryDirectory() as tmpdir:
            fondos = FondosManager(db_path=Path(tmpdir) / "http_sec.db")
            mock_pey = MagicMock(spec=PeyClient)
            mock_pey.webhook_secret = "whsec_dGVzdF9zZWNyZXRfa3VrdWxjYW5fMjAyNg=="
            mock_pey.get_status.return_value = {
                "configured": True,
                "masked_key": "sk_live_...TD7c",
                "base_url": "https://api.pey.mx",
                "webhook_secret_configured": True,
            }

            app_ctx = KukulcanApp(fondos=fondos, pey_client=mock_pey)
            server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler_class(app_ctx))
            port = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            jar = CookieJar()
            opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(jar))

            try:
                base = f"http://127.0.0.1:{port}"

                # Sin sesión, /api/dashboard responde 401
                with self.assertRaises(HTTPError) as unauth_ctx:
                    opener.open(f"{base}/api/dashboard")
                self.assertEqual(unauth_ctx.exception.code, 401)

                # Autenticar sesión de prueba
                req_demo = Request(
                    f"{base}/api/auth/demo",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_demo) as r_demo:
                    self.assertTrue(json.loads(r_demo.read().decode())["authenticated"])

                # 5.1 Verificar cabeceras de seguridad en index.html
                with opener.open(f"{base}/") as r:
                    self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertEqual(r.headers.get("X-Frame-Options"), "DENY")
                    self.assertIn("default-src 'self'", r.headers.get("Content-Security-Policy", ""))

                # 5.2 Verificar que /api/dashboard NO expone el secreto completo del .env
                with opener.open(f"{base}/api/dashboard") as r:
                    raw_dash = r.read().decode("utf-8")
                    self.assertNotIn(raw_api_key, raw_dash)
                    dash = json.loads(raw_dash)
                    old_seed = dash["profile"]["serpiente_seed"]

                # 5.3 Cambiar semilla Serpiente desde /api/profile
                req_seed = Request(
                    f"{base}/api/profile",
                    data=json.dumps({"plan_mode": "serpiente", "regenerate_seed": True}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_seed) as r:
                    d2 = json.loads(r.read().decode())
                    self.assertEqual(d2["profile"]["plan_mode"], "serpiente")
                    self.assertNotEqual(d2["profile"]["serpiente_seed"], old_seed)

                # 5.4 Bloqueo de Path Traversal hacia .env (usando conexión directa raw)
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/../.env")
                resp_pt = conn.getresponse()
                body_pt = resp_pt.read().decode("utf-8", errors="ignore")
                conn.close()
                self.assertIn(resp_pt.status, (400, 403, 404))
                self.assertNotIn(raw_api_key, body_pt)

                # 5.5 Bloqueo de montos maliciosos (negativos / NaN)
                for bad_amt in (-100, "NaN", "Infinity"):
                    req_bad = Request(
                        f"{base}/api/subscriptions",
                        data=json.dumps({
                            "name": "Malicioso",
                            "category": "servicio",
                            "total_amount": bad_amt,
                            "billing_cycle": "mensual",
                            "next_due_date": "2026-12-25",
                        }).encode(),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(HTTPError) as ctx:
                        opener.open(req_bad)
                    self.assertEqual(ctx.exception.code, 400)

                # 5.6 Límite de tamaño de payload (HTTP 413)
                conn2 = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn2.request("POST", "/api/profile", body=b"", headers={"Content-Length": str(2_000_000)})
                resp_big = conn2.getresponse()
                resp_big.read()
                conn2.close()
                self.assertEqual(resp_big.status, 413)
                # 5.7 Crear tarjetas con nuevos colores sólidos (violet, gold, sky)
                for color_name in ("violet", "gold", "sky"):
                    req_color = Request(
                        f"{base}/api/accounts",
                        data=json.dumps({
                            "alias": f"Tarjeta {color_name}",
                            "holder_name": "Ana López",
                            "account_scope": "individual",
                            "card_color": color_name,
                        }).encode(),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with opener.open(req_color) as r_col:
                        col_resp = json.loads(r_col.read().decode())
                        self.assertEqual(col_resp["account"]["card_color"], color_name)
            finally:
                server.shutdown()
                server.server_close()

    # ------------------------------------------------------------------
    # 9. Autenticación, Sesiones HttpOnly, Usuario de Prueba y Onboarding
    # ------------------------------------------------------------------
    def test_auth_sessions_password_hashing_and_onboarding(self) -> None:
        cipher = FieldCipher(secret=b"clave-auth-test-2026")
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "auth_test.db"
            fondos = FondosManager(db_path=db_file, cipher=cipher)
            mock_pey = MagicMock(spec=PeyClient)
            mock_pey.webhook_secret = "whsec_dGVzdF9zZWNyZXRfa3VrdWxjYW5fMjAyNg=="
            mock_pey.get_status.return_value = {
                "configured": True,
                "masked_key": "sk_live_...TD7c",
                "base_url": "https://api.pey.mx",
                "webhook_secret_configured": True,
            }

            app_ctx = KukulcanApp(fondos=fondos, pey_client=mock_pey)
            server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler_class(app_ctx))
            port = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            jar = CookieJar()
            opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(jar))

            try:
                base = f"http://127.0.0.1:{port}"

                # 9.1 Sin sesión -> authenticated False y /api/dashboard -> 401
                with opener.open(f"{base}/api/auth/me") as r_me:
                    self.assertFalse(json.loads(r_me.read().decode())["authenticated"])
                with self.assertRaises(HTTPError) as ctx_unauth:
                    opener.open(f"{base}/api/dashboard")
                self.assertEqual(ctx_unauth.exception.code, 401)

                # 9.2 Registro de usuario nuevo -> cookie HttpOnly y onboarding_completed False
                secret_pw = "Kukulcan#2026!"
                req_reg = Request(
                    f"{base}/api/auth/register",
                    data=json.dumps({
                        "display_name": "María Vega",
                        "email": "maria@ejemplo.mx",
                        "password": secret_pw,
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_reg) as r_reg:
                    set_cookie = r_reg.headers.get("Set-Cookie", "")
                    self.assertIn("HttpOnly", set_cookie)
                    reg_data = json.loads(r_reg.read().decode())
                    self.assertTrue(reg_data["authenticated"])
                    self.assertFalse(reg_data["user"]["onboarding_completed"])

                # Verificar hash PBKDF2 en SQLite (nunca texto plano)
                raw_conn = sqlite3.connect(str(db_file))
                try:
                    pw_row = raw_conn.execute(
                        "SELECT password_hash FROM users WHERE email = ?",
                        ("maria@ejemplo.mx",),
                    ).fetchone()
                finally:
                    raw_conn.close()
                self.assertTrue(pw_row[0].startswith("pbkdf2_sha256$"))
                self.assertNotIn(secret_pw, pw_row[0])

                # 9.3 Cerrar sesión -> /api/dashboard vuelve a 401
                req_out = Request(
                    f"{base}/api/auth/logout",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_out) as r_out:
                    self.assertFalse(json.loads(r_out.read().decode())["authenticated"])
                with self.assertRaises(HTTPError) as ctx_after_out:
                    opener.open(f"{base}/api/dashboard")
                self.assertEqual(ctx_after_out.exception.code, 401)

                # 9.4 Contraseña incorrecta -> 401
                req_bad_login = Request(
                    f"{base}/api/auth/login",
                    data=json.dumps({"email": "maria@ejemplo.mx", "password": "wrong"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(HTTPError) as ctx_bad_pw:
                    opener.open(req_bad_login)
                self.assertEqual(ctx_bad_pw.exception.code, 401)

                # 9.5 Login válido + completar y resetear onboarding
                req_login = Request(
                    f"{base}/api/auth/login",
                    data=json.dumps({"email": "maria@ejemplo.mx", "password": secret_pw}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_login) as r_log:
                    self.assertTrue(json.loads(r_log.read().decode())["authenticated"])

                req_comp = Request(
                    f"{base}/api/onboarding/complete",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_comp) as r_comp:
                    self.assertTrue(json.loads(r_comp.read().decode())["user"]["onboarding_completed"])

                req_reset = Request(
                    f"{base}/api/onboarding/reset",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_reset) as r_reset:
                    self.assertFalse(json.loads(r_reset.read().decode())["user"]["onboarding_completed"])

                # 9.6 Entrar como usuario de prueba
                req_demo = Request(
                    f"{base}/api/auth/demo",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_demo) as r_demo:
                    demo_data = json.loads(r_demo.read().decode())
                    self.assertTrue(demo_data["user"]["is_demo"])
                    self.assertTrue(demo_data["user"]["public_user_id"].startswith("KK-"))
                    self.assertGreater(len(fondos.list_subscriptions()), 0)

                # 9.7 Subida segura de foto de perfil (rechaza SVG XSS, acepta JPEG base64)
                req_bad_svg = Request(
                    f"{base}/api/profile",
                    data=json.dumps({
                        "avatar_emoji": "custom",
                        "avatar_custom_data": "data:image/svg+xml;base64,PHN2Zz48c2NyaXB0PmFsZXJ0KDEpPC9zY3JpcHQ+PC9zdmc+",
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(HTTPError) as ctx_svg:
                    opener.open(req_bad_svg)
                self.assertEqual(ctx_svg.exception.code, 400)

                tiny_jpeg_b64 = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=="
                req_ok_img = Request(
                    f"{base}/api/profile",
                    data=json.dumps({
                        "avatar_emoji": "custom",
                        "avatar_custom_data": tiny_jpeg_b64,
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_ok_img) as r_img:
                    img_resp = json.loads(r_img.read().decode())
                    self.assertEqual(img_resp["profile"]["avatar_emoji"], "custom")
                    self.assertEqual(img_resp["profile"]["avatar_custom_data"], tiny_jpeg_b64)

                # 9.8 Búsqueda de usuarios por ID público sin filtrar datos privados
                with opener.open(f"{base}/api/users/search?q=KK-20419M") as r_search:
                    s_data = json.loads(r_search.read().decode())
                    self.assertEqual(len(s_data["users"]), 1)
                    found = s_data["users"][0]
                    self.assertEqual(found["display_name"], "Ixchel M.")
                    self.assertNotIn("email", found)
                    self.assertNotIn("phone", found)
                    self.assertNotIn("password_hash", found)

                # 9.9 Sección Amigos: listar, agregar nuevo amigo por ID e invitar a pago grupal
                with opener.open(f"{base}/api/friends") as r_fr:
                    fr_data = json.loads(r_fr.read().decode())
                    self.assertGreaterEqual(len(fr_data["friends"]), 3)

                req_add_fr = Request(
                    f"{base}/api/friends",
                    data=json.dumps({"public_user_id": "KK-64728C"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_add_fr) as r_af:
                    af_data = json.loads(r_af.read().decode())
                    self.assertEqual(af_data["friend"]["display_name"], "Diego C.")

                # Música Dúo ya tiene 2/2 personas (Titular + Ixchel): sin allow_expand debe bloquear con 409
                duo_sub = next(s for s in fondos.list_subscriptions() if s["name"] == "Música Dúo")
                req_inv_block = Request(
                    f"{base}/api/group-invites",
                    data=json.dumps({
                        "subscription_id": duo_sub["id"],
                        "friend_user_id": "KK-64728C",
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(HTTPError) as ctx_cap:
                    opener.open(req_inv_block)
                self.assertEqual(ctx_cap.exception.code, 409)

                # Confirmando allow_expand=True amplía el cupo a 3 e invita a Diego C.
                req_inv = Request(
                    f"{base}/api/group-invites",
                    data=json.dumps({
                        "subscription_id": duo_sub["id"],
                        "friend_user_id": "KK-64728C",
                        "allow_expand": True,
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_inv) as r_inv:
                    inv_data = json.loads(r_inv.read().decode())
                    self.assertEqual(inv_data["member"]["invite_status"], "INVITADO")
                    updated_sub = next(s for s in inv_data["subscriptions"] if s["id"] == duo_sub["id"])
                    self.assertEqual(updated_sub["participants_count"], 3)
                    member_uids = {m["member_user_id"] for m in updated_sub["group_members"]}
                    self.assertIn("KK-64728C", member_uids)

                # Aceptar invitación
                mem_id = inv_data["member"]["id"]
                req_acc = Request(
                    f"{base}/api/group-invites/{mem_id}/accept",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_acc) as r_acc:
                    acc_data = json.loads(r_acc.read().decode())
                    self.assertEqual(acc_data["member"]["invite_status"], "ACEPTADO")
            finally:
                server.shutdown()
                server.server_close()

    # ------------------------------------------------------------------
    # 6. Cifrado Autenticado en Reposo (SQLite Encrypt-then-MAC)
    # ------------------------------------------------------------------
    def test_at_rest_encryption_integrity_and_tamper_detection(self) -> None:
        cipher = FieldCipher(secret=b"clave-de-prueba-kukulcan-2026")
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "enc_test.db"
            fondos = FondosManager(db_path=db_file, cipher=cipher)

            sample_clabe = "01218001567891234" + compute_clabe_check_digit("01218001567891234")
            sample_tax_id = "XAXX010101000"
            sample_phone = "5512345678"

            acc = fondos.create_account(
                alias="Cuenta Cifrada",
                holder_name="Sofía Ríos",
                clabe=sample_clabe,
                tax_id=sample_tax_id,
                account_scope="individual",
            )
            self.assertEqual(acc["clabe"], sample_clabe)
            self.assertEqual(acc["tax_id"], sample_tax_id)

            prof = fondos.update_profile({"phone": sample_phone})
            self.assertEqual(prof["phone"], sample_phone)

            sub = fondos.create_subscription(
                name="Netflix Estándar",
                category="suscripcion",
                total_amount=269.0,
                billing_cycle="mensual",
                next_due_date=(date.today() + timedelta(days=10)).isoformat(),
                destination_account_id=acc["id"],
            )
            req = fondos.save_codi_request(
                subscription_id=sub["id"],
                destination_account_id=acc["id"],
                pey_codi_qr_id="01JENCTEST",
                request_type="PUSH_PERSONAL",
                qr_string="",
                amount=50.0,
                concept="Aporte Netflix",
                num_ref="12345",
                phone=sample_phone,
            )
            self.assertEqual(req["phone"], sample_phone)

            # Inspeccionar SQLite directamente: debe almacenar tokens enc:v1:... sin texto plano
            raw_conn = sqlite3.connect(str(db_file))
            try:
                raw_acc = raw_conn.execute(
                    "SELECT clabe, tax_id FROM destination_accounts WHERE id = ?",
                    (acc["id"],),
                ).fetchone()
                raw_prof = raw_conn.execute("SELECT phone FROM user_profile WHERE id = 1").fetchone()
                raw_req = raw_conn.execute(
                    "SELECT phone FROM codi_requests WHERE id = ?", (req["id"],)
                ).fetchone()
            finally:
                raw_conn.close()

            self.assertTrue(raw_acc[0].startswith("enc:v1:"))
            self.assertTrue(raw_acc[1].startswith("enc:v1:"))
            self.assertTrue(raw_prof[0].startswith("enc:v1:"))
            self.assertTrue(raw_req[0].startswith("enc:v1:"))
            self.assertNotIn(sample_clabe, raw_acc[0])
            self.assertNotIn(sample_tax_id, raw_acc[1])
            self.assertNotIn(sample_phone, raw_prof[0])

            # Detección de alteración del token cifrado (HMAC Encrypt-then-MAC)
            tampered = raw_acc[0][:-2] + ("AA" if not raw_acc[0].endswith("AA") else "BB")
            with self.assertRaises(ValueError):
                cipher.decrypt(tampered)

    # ------------------------------------------------------------------
    # 7. Fidelidad Figma: gradientes, paleta, 5 secciones, ortografía y 0 emojis
    # ------------------------------------------------------------------
    def test_figma_design_fidelity_orthography_and_zero_emojis(self) -> None:
        css = (PROJECT_ROOT / "frontend" / "style.css").read_text(encoding="utf-8")
        html = (PROJECT_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        js = (PROJECT_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

        # Paleta Figma y gradientes multi-stop presentes
        for hex_color in ("#06543E", "#1D7AFC", "#9C3D26", "#249B79", "#FFFFFF"):
            self.assertIn(hex_color, css)
        self.assertIn("linear-gradient(", css)
        self.assertIn("radial-gradient(", css)

        # Adaptable PC (>= 960px) y Tablet/Mobile (>= 640px)
        self.assertIn("@media (min-width: 640px)", css)
        self.assertIn("@media (min-width: 960px)", css)
        self.assertIn("web-app-shell", html)

        # 5 secciones Figma presentes en HTML
        for tab_id in ("tab-inicio", "tab-pagos", "tab-tarjetas", "tab-perfil", "tab-ajustes"):
            self.assertIn(tab_id, html)

        # Textos Figma y ortografía española corregida
        self.assertIn("Tu Ritmo", html)
        self.assertIn("Plan diario", html)
        self.assertIn("Tipo de pago", html)
        self.assertIn("Cuadrícula", html)
        self.assertIn("Lista", html)
        self.assertIn("Suscripciones", html)
        self.assertIn("Días de racha", html)
        self.assertIn("fecha límite", html)

        # Verificar ausencia de faltas de ortografía detectadas en el borrador Figma
        for typo in ("Subscripciones", "dìa", "lìmite", "miè", "Dìas"):
            self.assertNotIn(typo, html)
            self.assertNotIn(typo, js)

        # Verificar ausencia de jerga técnica expuesta al usuario común en HTML
        for tech_jargon in ("Pey .env", "API Key (.env)", "HMAC-SHA256-CTR-EtM-v1", "Standard Webhook", "POST /webhooks/pey"):
            self.assertNotIn(tech_jargon, html)

        # Botones claros de pago con CoDi y flujo de vinculación bancaria
        self.assertIn("Pagar con CoDi", html)
        self.assertIn("Pagar con CoDi", js)
        self.assertIn("Vincular cuenta bancaria", html)

        # Pantalla de inicio de sesión, usuario de prueba, tutorial arrastrable sin solapamiento y atajo Esc
        self.assertIn("authScreen", html)
        self.assertIn("Entrar como usuario de prueba", html)
        self.assertIn("tourOverlay", html)
        self.assertIn("tourDragHandle", html)
        self.assertIn("computeNonOverlappingTourPos", js)
        self.assertIn("initTourPopoverDrag", js)
        self.assertIn("Escape", js)
        self.assertIn("Omitir (Esc)", html)

        # Modal Nuevo pago rediseñado: Plantillas genéricas + iconos propios + orden exacto + Personas 2..10
        self.assertIn("Encuentra algunas de las categorías más comunes", html)
        self.assertIn("templateBrandCarousel", html)
        self.assertIn("btnToggleTemplates", html)
        self.assertIn("payParticipantsWrap", html)
        self.assertIn('<option value="10">10 personas</option>', html)
        idx_name = html.index('id="payNameInput"')
        idx_type = html.index('id="payTypeSelector"')
        idx_group = html.index('id="payGroupSelector"')
        idx_cycle = html.index('id="payCycleSelect"')
        idx_due = html.index('id="payDueDateInput"')
        idx_parts = html.index('id="payParticipantsWrap"')
        idx_acc = html.index('id="payAccountSelect"')
        idx_notes = html.index('id="payNotesInput"')
        self.assertLess(idx_name, idx_type)
        self.assertLess(idx_type, idx_group)
        self.assertLess(idx_group, idx_cycle)
        self.assertLess(idx_cycle, idx_due)
        self.assertLess(idx_due, idx_parts)
        self.assertLess(idx_parts, idx_acc)
        self.assertLess(idx_acc, idx_notes)

        # Fotos de perfil predeterminadas y solo iconos genéricos en frontend/assets/
        for avatar_file in ("kukulcan.jpg", "jaguar.jpg", "tlaloc.jpg"):
            self.assertTrue(
                (PROJECT_ROOT / "frontend" / "assets" / "avatars" / avatar_file).is_file(),
                f"Falta foto de perfil {avatar_file}",
            )
        for logo_file in (
            "streaming.svg", "musica.svg", "agua.svg", "luz.svg",
            "internet.svg", "gas.svg", "renta.svg", "comida.svg",
        ):
            self.assertTrue(
                (PROJECT_ROOT / "frontend" / "assets" / "logos" / logo_file).is_file(),
                f"Falta icono genérico {logo_file}",
            )
        for removed_brand in ("netflix.svg", "spotify.svg", "youtube.svg", "apple.svg", "max.svg", "disney.svg", "amazon.svg"):
            self.assertFalse(
                (PROJECT_ROOT / "frontend" / "assets" / "logos" / removed_brand).exists(),
                f"No debe existir logo de marca de terceros: {removed_brand}",
            )
        # Aviso legal y Términos y Condiciones dentro del marco legal mexicano
        self.assertIn("LFPPI y LFDA", html)
        self.assertIn("IMPI", html)
        self.assertIn("LFPDPPP", html)
        self.assertIn("LRITF", html)
        self.assertIn("LFPIORPI", html)
        self.assertIn("derechos ARCO", html)
        self.assertIn("modalTermsLegal", html)

        # Cero emojis Unicode en todo el frontend
        emoji_pattern = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
        self.assertIsNone(emoji_pattern.search(html), "index.html no debe contener emojis")
        self.assertIsNone(emoji_pattern.search(js), "app.js no debe contener emojis")
        self.assertIsNone(emoji_pattern.search(css), "style.css no debe contener emojis")

        # CLABE validation sigue intacta
        first_17 = "01218001567891234"
        self.assertTrue(validate_clabe(first_17 + compute_clabe_check_digit(first_17))[0])

    # ------------------------------------------------------------------
    # 8. Vinculación bancaria a fondos + Pago completo del Plan Diario
    # ------------------------------------------------------------------
    def test_bank_linking_and_full_daily_plan_distribution(self) -> None:
        cipher = FieldCipher(secret=b"clave-plan-diario-2026")
        with tempfile.TemporaryDirectory() as tmpdir:
            fondos = FondosManager(db_path=Path(tmpdir) / "daily_plan.db", cipher=cipher)
            mock_pey = MagicMock(spec=PeyClient)
            mock_pey.webhook_secret = "whsec_dGVzdF9zZWNyZXRfa3VrdWxjYW5fMjAyNg=="
            mock_pey.get_status.return_value = {
                "configured": True,
                "masked_key": "sk_live_...TD7c",
                "base_url": "https://api.pey.mx",
                "webhook_secret_configured": True,
            }
            mock_pey.create_codi_qr.return_value = {
                "ok": True,
                "codi_qr_id": "01JDAILYPLANQR",
                "qr_string": "CODI_DAILY_PLAN_STR",
                "status": "ACTIVE",
                "data": {"id": "01JDAILYPLANQR"},
            }

            # Inicialmente el fondo personal no tiene cuenta bancaria vinculada
            indiv = fondos.get_default_account_for_scope("individual")
            self.assertFalse(indiv["is_bank_linked"])

            # Crear 2 pagos periódicos con cuotas de hoy
            due = (date.today() + timedelta(days=11)).isoformat()
            s1 = fondos.create_subscription(
                name="Internet Hogar",
                category="servicio",
                subscription_group="individual",
                total_amount=500.0,
                billing_cycle="mensual",
                next_due_date=due,
            )
            s2 = fondos.create_subscription(
                name="Spotify Dúo",
                category="suscripcion",
                subscription_group="grupal",
                total_amount=200.0,
                billing_cycle="mensual",
                next_due_date=due,
                participants_count=2,
            )

            app_ctx = KukulcanApp(fondos=fondos, pey_client=mock_pey)
            server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler_class(app_ctx))
            port = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            jar = CookieJar()
            opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(jar))

            try:
                base = f"http://127.0.0.1:{port}"
                req_demo = Request(
                    f"{base}/api/auth/demo",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_demo) as r_demo:
                    self.assertTrue(json.loads(r_demo.read().decode())["authenticated"])

                valid_clabe = "01218001567891234" + compute_clabe_check_digit("01218001567891234")

                # 8.1 Vincular banco real al Fondo Personal vía /api/accounts/<id>/link-bank
                req_link = Request(
                    f"{base}/api/accounts/{indiv['id']}/link-bank",
                    data=json.dumps({
                        "alias": "Mi Fondo BBVA",
                        "bank_name": "BBVA México",
                        "holder_name": "Juan Solís",
                        "clabe": valid_clabe,
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_link) as r_link:
                    linked_resp = json.loads(r_link.read().decode())
                    self.assertTrue(linked_resp["ok"])
                    self.assertTrue(linked_resp["account"]["is_bank_linked"])
                    self.assertEqual(linked_resp["account"]["bank_name"], "BBVA México")
                    self.assertNotIn("clabe", linked_resp["account"])
                    self.assertNotIn("tax_id", linked_resp["account"])
                    self.assertTrue(linked_resp["account"]["has_clabe"])
                    self.assertTrue(linked_resp["account"]["clabe_masked"].endswith(valid_clabe[-4:]))
                    self.assertEqual(fondos.get_account(indiv["id"])["clabe"], valid_clabe)

                # 8.2 Crear cobro consolidado del Plan Diario completo (s1 + s2)
                total_today = round(s1["recommended_today"] + s2["recommended_today"], 2)
                req_daily = Request(
                    f"{base}/api/codi/qr",
                    data=json.dumps({
                        "request_type": "QR_PLAN_DIARIO",
                        "destination_account_id": indiv["id"],
                        "amount": total_today,
                        "allocations": [
                            {"subscription_id": s1["id"], "amount": s1["recommended_today"]},
                            {"subscription_id": s2["id"], "amount": s2["recommended_today"]},
                        ],
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_daily) as r_qr:
                    qr_data = json.loads(r_qr.read().decode())
                    self.assertTrue(qr_data["ok"])
                    codi_req_id = qr_data["codi_request"]["id"]
                    self.assertEqual(qr_data["codi_request"]["amount"], total_today)
                    self.assertEqual(len(qr_data["codi_request"]["allocations"]), 2)

                # 8.3 Acreditar pago del Plan Diario vía webhook -> debe repartirse entre s1 y s2
                req_wh = Request(
                    f"{base}/api/webhooks/test",
                    data=json.dumps({
                        "codi_request_id": codi_req_id,
                        "amount": total_today,
                        "contributor_label": "Juan Solís",
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_wh) as r_wh:
                    wh_resp = json.loads(r_wh.read().decode())
                    self.assertTrue(wh_resp["ok"])
                    self.assertEqual(wh_resp["result"]["distributed_count"], 2)

                s1_after = fondos.get_subscription(s1["id"])
                s2_after = fondos.get_subscription(s2["id"])
                self.assertAlmostEqual(s1_after["saved_amount"], s1["recommended_today"], places=2)
                self.assertAlmostEqual(s2_after["saved_amount"], s2["recommended_today"], places=2)
                self.assertAlmostEqual(
                    s1_after["saved_amount"] + s2_after["saved_amount"],
                    total_today,
                    places=2,
                )
            finally:
                server.shutdown()
                server.server_close()

    # ------------------------------------------------------------------
    # 9. Autenticación, Sesiones HttpOnly, Usuario de Prueba y Onboarding
    # ------------------------------------------------------------------
    def test_auth_sessions_password_hashing_and_onboarding(self) -> None:
        cipher = FieldCipher(secret=b"clave-auth-test-2026")
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "auth_test.db"
            fondos = FondosManager(db_path=db_file, cipher=cipher)
            mock_pey = MagicMock(spec=PeyClient)
            mock_pey.webhook_secret = "whsec_dGVzdF9zZWNyZXRfa3VrdWxjYW5fMjAyNg=="
            mock_pey.get_status.return_value = {
                "configured": True,
                "masked_key": "sk_live_...TD7c",
                "base_url": "https://api.pey.mx",
                "webhook_secret_configured": True,
            }

            app_ctx = KukulcanApp(fondos=fondos, pey_client=mock_pey)
            server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler_class(app_ctx))
            port = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            jar = CookieJar()
            opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(jar))

            try:
                base = f"http://127.0.0.1:{port}"

                # 9.1 Sin sesión -> authenticated False y /api/dashboard -> 401
                with opener.open(f"{base}/api/auth/me") as r_me:
                    self.assertFalse(json.loads(r_me.read().decode())["authenticated"])
                with self.assertRaises(HTTPError) as ctx_unauth:
                    opener.open(f"{base}/api/dashboard")
                self.assertEqual(ctx_unauth.exception.code, 401)

                # 9.2 Registro de usuario nuevo -> cookie HttpOnly y onboarding_completed False
                secret_pw = "Kukulcan#2026!"
                req_reg = Request(
                    f"{base}/api/auth/register",
                    data=json.dumps({
                        "display_name": "María Vega",
                        "email": "maria@ejemplo.mx",
                        "password": secret_pw,
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_reg) as r_reg:
                    set_cookie = r_reg.headers.get("Set-Cookie", "")
                    self.assertIn("HttpOnly", set_cookie)
                    reg_data = json.loads(r_reg.read().decode())
                    self.assertTrue(reg_data["authenticated"])
                    self.assertFalse(reg_data["user"]["onboarding_completed"])

                # Verificar hash PBKDF2 en SQLite (nunca texto plano)
                raw_conn = sqlite3.connect(str(db_file))
                try:
                    pw_row = raw_conn.execute(
                        "SELECT password_hash FROM users WHERE email = ?",
                        ("maria@ejemplo.mx",),
                    ).fetchone()
                finally:
                    raw_conn.close()
                self.assertTrue(pw_row[0].startswith("pbkdf2_sha256$"))
                self.assertNotIn(secret_pw, pw_row[0])

                # 9.3 Cerrar sesión -> /api/dashboard vuelve a 401
                req_out = Request(
                    f"{base}/api/auth/logout",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_out) as r_out:
                    self.assertFalse(json.loads(r_out.read().decode())["authenticated"])
                with self.assertRaises(HTTPError) as ctx_after_out:
                    opener.open(f"{base}/api/dashboard")
                self.assertEqual(ctx_after_out.exception.code, 401)

                # 9.4 Contraseña incorrecta -> 401
                req_bad_login = Request(
                    f"{base}/api/auth/login",
                    data=json.dumps({"email": "maria@ejemplo.mx", "password": "wrong"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(HTTPError) as ctx_bad_pw:
                    opener.open(req_bad_login)
                self.assertEqual(ctx_bad_pw.exception.code, 401)

                # 9.5 Login válido + completar y resetear onboarding
                req_login = Request(
                    f"{base}/api/auth/login",
                    data=json.dumps({"email": "maria@ejemplo.mx", "password": secret_pw}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_login) as r_log:
                    self.assertTrue(json.loads(r_log.read().decode())["authenticated"])

                req_comp = Request(
                    f"{base}/api/onboarding/complete",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_comp) as r_comp:
                    self.assertTrue(json.loads(r_comp.read().decode())["user"]["onboarding_completed"])

                req_reset = Request(
                    f"{base}/api/onboarding/reset",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_reset) as r_reset:
                    self.assertFalse(json.loads(r_reset.read().decode())["user"]["onboarding_completed"])

                # 9.6 Entrar como usuario de prueba
                req_demo = Request(
                    f"{base}/api/auth/demo",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_demo) as r_demo:
                    demo_data = json.loads(r_demo.read().decode())
                    self.assertTrue(demo_data["user"]["is_demo"])
                    self.assertTrue(demo_data["user"]["public_user_id"].startswith("KK-"))
                    self.assertGreater(len(fondos.list_subscriptions()), 0)

                # 9.7 Subida segura de foto de perfil (rechaza SVG XSS, acepta JPEG base64)
                req_bad_svg = Request(
                    f"{base}/api/profile",
                    data=json.dumps({
                        "avatar_emoji": "custom",
                        "avatar_custom_data": "data:image/svg+xml;base64,PHN2Zz48c2NyaXB0PmFsZXJ0KDEpPC9zY3JpcHQ+PC9zdmc+",
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(HTTPError) as ctx_svg:
                    opener.open(req_bad_svg)
                self.assertEqual(ctx_svg.exception.code, 400)

                tiny_jpeg_b64 = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=="
                req_ok_img = Request(
                    f"{base}/api/profile",
                    data=json.dumps({
                        "avatar_emoji": "custom",
                        "avatar_custom_data": tiny_jpeg_b64,
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_ok_img) as r_img:
                    img_resp = json.loads(r_img.read().decode())
                    self.assertEqual(img_resp["profile"]["avatar_emoji"], "custom")
                    self.assertEqual(img_resp["profile"]["avatar_custom_data"], tiny_jpeg_b64)

                # 9.8 Búsqueda de usuarios por ID público sin filtrar datos privados
                with opener.open(f"{base}/api/users/search?q=KK-20419M") as r_search:
                    s_data = json.loads(r_search.read().decode())
                    self.assertEqual(len(s_data["users"]), 1)
                    found = s_data["users"][0]
                    self.assertEqual(found["display_name"], "Ixchel M.")
                    self.assertNotIn("email", found)
                    self.assertNotIn("phone", found)
                    self.assertNotIn("password_hash", found)

                # 9.9 Sección Amigos: listar, agregar nuevo amigo por ID e invitar a pago grupal
                with opener.open(f"{base}/api/friends") as r_fr:
                    fr_data = json.loads(r_fr.read().decode())
                    self.assertGreaterEqual(len(fr_data["friends"]), 3)

                req_add_fr = Request(
                    f"{base}/api/friends",
                    data=json.dumps({"public_user_id": "KK-64728C"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_add_fr) as r_af:
                    af_data = json.loads(r_af.read().decode())
                    self.assertEqual(af_data["friend"]["display_name"], "Diego C.")

                # Música Dúo ya tiene 2/2 personas (Titular + Ixchel): sin allow_expand debe bloquear con 409
                duo_sub = next(s for s in fondos.list_subscriptions() if s["name"] == "Música Dúo")
                req_inv_block = Request(
                    f"{base}/api/group-invites",
                    data=json.dumps({
                        "subscription_id": duo_sub["id"],
                        "friend_user_id": "KK-64728C",
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(HTTPError) as ctx_cap:
                    opener.open(req_inv_block)
                self.assertEqual(ctx_cap.exception.code, 409)

                # Confirmando allow_expand=True amplía el cupo a 3 e invita a Diego C.
                req_inv = Request(
                    f"{base}/api/group-invites",
                    data=json.dumps({
                        "subscription_id": duo_sub["id"],
                        "friend_user_id": "KK-64728C",
                        "allow_expand": True,
                    }).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_inv) as r_inv:
                    inv_data = json.loads(r_inv.read().decode())
                    self.assertEqual(inv_data["member"]["invite_status"], "INVITADO")
                    updated_sub = next(s for s in inv_data["subscriptions"] if s["id"] == duo_sub["id"])
                    self.assertEqual(updated_sub["participants_count"], 3)
                    member_uids = {m["member_user_id"] for m in updated_sub["group_members"]}
                    self.assertIn("KK-64728C", member_uids)

                # Aceptar invitación
                mem_id = inv_data["member"]["id"]
                req_acc = Request(
                    f"{base}/api/group-invites/{mem_id}/accept",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req_acc) as r_acc:
                    acc_data = json.loads(r_acc.read().decode())
                    self.assertEqual(acc_data["member"]["invite_status"], "ACEPTADO")
            finally:
                server.shutdown()
                server.server_close()

    # ------------------------------------------------------------------
    # 10. Auditoría final: Privacidad HTTP, CSRF, Rate Limit, CoDi y Hackatón
    # ------------------------------------------------------------------
    def test_prelaunch_security_privacy_codi_and_hackathon_compliance(self) -> None:
        import os
        from unittest.mock import patch

        # 10.1 PeyClient.create_codi_qr: expiración mínima oficial 360s o 0 (sin expiración)
        pey = PeyClient(api_key="sk_test_dummy_key_1234", base_url="https://api.pey.mx")
        with patch.object(pey, "_request", return_value={"ok": True, "status_code": 200, "data": {}}) as m_req:
            pey.create_codi_qr(amount=10, concept="Prueba min", expiration=60)
            self.assertEqual(m_req.call_args.kwargs["json_body"]["expiration"], 360)
            pey.create_codi_qr(amount=10, concept="Prueba libre", expiration=0)
            self.assertEqual(m_req.call_args.kwargs["json_body"]["expiration"], 0)
            res_nan = pey.create_codi_qr(amount=float("nan"), concept="NaN")
            self.assertFalse(res_nan["ok"])

        with tempfile.TemporaryDirectory() as tmpdir:
            fondos = FondosManager(db_path=Path(tmpdir) / "prelaunch.db")
            fondos.seed_demo_data()
            sub = fondos.list_subscriptions()[0]
            acc = fondos.get_account(int(sub["destination_account_id"]))
            sample_clabe = "01218001567891234" + compute_clabe_check_digit("01218001567891234")
            fondos.link_bank_to_account(
                account_id=int(acc["id"]),
                bank_name="BBVA México",
                holder_name="Titular Demo",
                clabe=sample_clabe,
            )

            # Guardar un QR y un PUSH con datos sensibles
            qr_req = fondos.save_codi_request(
                subscription_id=int(sub["id"]),
                destination_account_id=int(acc["id"]),
                pey_codi_qr_id="pey_qr_pub_1",
                request_type="QR_COMPARTIDO",
                qr_string="000201CODI_SAMPLE",
                amount=1.0,
                concept="Prueba publica",
                num_ref="1234567",
                expiration_seconds=3600,
                expected_payers=2,
                raw_pey_response={"internalSecretToken": "NEVER_EXPOSE"},
            )
            push_req = fondos.save_codi_request(
                subscription_id=int(sub["id"]),
                destination_account_id=int(acc["id"]),
                pey_codi_qr_id="pey_pn_priv_1",
                request_type="PUSH_PERSONAL",
                qr_string="",
                amount=1.0,
                concept="Prueba privada",
                num_ref="7654321",
                phone="5512345678",
                expiration_seconds=600,
                expected_payers=1,
            )

            # Webhook fail-closed cuando NO hay PEY_WEBHOOK_SECRET
            mock_pey = MagicMock(spec=PeyClient)
            mock_pey.webhook_secret = None
            mock_pey.get_status.return_value = {
                "configured": True,
                "masked_key": "sk_test_...1234",
                "base_url": "https://api.pey.mx",
                "webhook_secret_configured": False,
            }

            app_ctx = KukulcanApp(fondos=fondos, pey_client=mock_pey)
            server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler_class(app_ctx))
            port = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            anon_opener = build_opener(ProxyHandler({}))
            jar = CookieJar()
            auth_opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(jar))
            base = f"http://127.0.0.1:{port}"

            try:
                # 10.2 POST /webhooks/pey sin secreto -> 503 fail-closed
                with patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("KUKULCAN_ALLOW_UNSIGNED_WEBHOOKS", None)
                    req_wh = Request(
                        f"{base}/webhooks/pey",
                        data=b'{"type":"codi.qr.payment_received","amount":9999}',
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(HTTPError) as ctx_wh:
                        anon_opener.open(req_wh)
                    self.assertEqual(ctx_wh.exception.code, 503)

                # 10.3 GET /api/codi/qr/<id> anónimo NO filtra CLABE, teléfono, raw_pey_response ni suscripción
                with anon_opener.open(f"{base}/api/codi/qr/{qr_req['id']}") as r_pub:
                    pub_raw = r_pub.read().decode("utf-8")
                    pub_data = json.loads(pub_raw)
                    self.assertNotIn(sample_clabe, pub_raw)
                    self.assertNotIn("NEVER_EXPOSE", pub_raw)
                    self.assertNotIn("subscription", pub_data)
                    self.assertNotIn("phone", pub_data["codi_request"])
                    self.assertNotIn("raw_pey_response", pub_data["codi_request"])
                    self.assertEqual(pub_data["codi_request"]["concept"], "Prueba publica")

                # 10.4 GET/POST sync de PUSH_* anónimo -> 404
                with self.assertRaises(HTTPError) as ctx_push_get:
                    anon_opener.open(f"{base}/api/codi/qr/{push_req['id']}")
                self.assertEqual(ctx_push_get.exception.code, 404)

                with self.assertRaises(HTTPError) as ctx_push_sync:
                    anon_opener.open(
                        Request(f"{base}/api/codi/qr/{push_req['id']}/sync", data=b"{}", method="POST")
                    )
                self.assertEqual(ctx_push_sync.exception.code, 404)

                # 10.5 Cookie Secure cuando X-Forwarded-Proto: https
                conn_tls = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn_tls.request(
                    "POST",
                    "/api/auth/demo",
                    body="{}",
                    headers={"Content-Type": "application/json", "X-Forwarded-Proto": "https"},
                )
                resp_tls = conn_tls.getresponse()
                set_cookie = resp_tls.getheader("Set-Cookie") or ""
                resp_tls.read()
                conn_tls.close()
                self.assertIn("HttpOnly", set_cookie)
                self.assertIn("Secure", set_cookie)

                # 10.6 Autenticar y verificar que /api/dashboard no expone CLABE ni account_clabe
                with auth_opener.open(
                    Request(f"{base}/api/auth/demo", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
                ):
                    pass
                with auth_opener.open(f"{base}/api/dashboard") as r_dash:
                    dash_raw = r_dash.read().decode("utf-8")
                    self.assertNotIn(sample_clabe, dash_raw)
                    self.assertEqual(r_dash.headers.get("Cross-Origin-Opener-Policy"), "same-origin")
                    self.assertEqual(r_dash.headers.get("Cross-Origin-Resource-Policy"), "same-origin")

                # 10.7 Editar alias de cuenta vinculada sin reenviar CLABE conserva la CLABE y last4
                with auth_opener.open(
                    Request(
                        f"{base}/api/accounts/{acc['id']}/link-bank",
                        data=json.dumps({
                            "alias": "Alias Actualizado",
                            "bank_name": "BBVA México",
                            "holder_name": "Titular Demo",
                        }).encode(),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                ) as r_upd:
                    upd_data = json.loads(r_upd.read().decode())
                    self.assertTrue(upd_data["account"]["has_clabe"])
                    self.assertNotIn("clabe", upd_data["account"])
                self.assertEqual(fondos.get_account(int(acc["id"]))["clabe"], sample_clabe)
                self.assertEqual(fondos.get_account(int(acc["id"]))["card_last4"], sample_clabe[-4:])

                # 10.8 Protección CSRF por Origin externo -> 403
                with self.assertRaises(HTTPError) as ctx_csrf:
                    auth_opener.open(
                        Request(
                            f"{base}/api/profile",
                            data=json.dumps({"display_name": "Atacante"}).encode(),
                            headers={
                                "Content-Type": "application/json",
                                "Origin": "https://evil.example",
                            },
                            method="POST",
                        )
                    )
                self.assertEqual(ctx_csrf.exception.code, 403)

                # 10.9 Simulador de webhook desactivable con KUKULCAN_ENABLE_DEMO_WEBHOOK=0
                with patch.dict(os.environ, {"KUKULCAN_ENABLE_DEMO_WEBHOOK": "0"}):
                    with self.assertRaises(HTTPError) as ctx_sim:
                        auth_opener.open(
                            Request(
                                f"{base}/api/webhooks/test",
                                data=json.dumps({"codi_request_id": qr_req["id"], "amount": 1}).encode(),
                                headers={"Content-Type": "application/json"},
                                method="POST",
                            )
                        )
                    self.assertEqual(ctx_sim.exception.code, 403)

                # 10.10 Webhook local test no puede modificar cuentas bancarias ni acreditar NaN/0
                secret_tmp = "whsec_dGVzdF9zZWNyZXRfa3VrdWxjYW4="
                raw_bank_evt = json.dumps({"type": "bank.account.updated", "codiStatus": "ACTIVE"}).encode()
                st_b, _ = process_pey_webhook(
                    raw_bank_evt,
                    sign_standard_webhook(raw_bank_evt, secret_tmp),
                    fondos,
                    webhook_secret=secret_tmp,
                    source_override="WEBHOOK_LOCAL_TEST",
                )
                self.assertEqual(st_b, 403)
                raw_zero_evt = json.dumps({"type": "codi.qr.payment_received", "amount": 0}).encode()
                st_z, _ = process_pey_webhook(
                    raw_zero_evt,
                    sign_standard_webhook(raw_zero_evt, secret_tmp),
                    fondos,
                    webhook_secret=secret_tmp,
                )
                self.assertEqual(st_z, 400)

                # 10.11 Rate limiting en /api/auth/login -> 429 al superar límite
                for _ in range(20):
                    self.assertTrue(app_ctx.check_auth_rate_limit("10.0.0.9:login", limit=20, window_seconds=300))
                self.assertFalse(app_ctx.check_auth_rate_limit("10.0.0.9:login", limit=20, window_seconds=300))

                # 10.12 Cumplimiento Hackatón México (README, Aviso de privacidad, SW)
                root = Path(__file__).resolve().parent.parent
                readme = (root / "README.md").read_text(encoding="utf-8")
                self.assertIn("Declaración de Componentes", readme)
                self.assertIn("Instrucciones de Prueba", readme)
                self.assertNotIn("Netflix", readme)
                self.assertNotIn("Spotify", readme)
                self.assertLessEqual(len(readme.split()), 1400)

                html = (root / "frontend" / "index.html").read_text(encoding="utf-8")
                self.assertIn("Aviso de privacidad (LFPDPPP)", html)
                self.assertIn("btnOpenPrivacyFromAuth", html)

                sw = (root / "frontend" / "sw.js").read_text(encoding="utf-8")
                self.assertIn("/assets/kukulcan-logo.jpg", sw)
                self.assertNotIn("/icon.svg", sw)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
