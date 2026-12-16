"""Gestión persistente (SQLite) de cuentas separadas (Individual y Grupal), pagos, perfil y semilla Serpiente.

Garantiza:
- Dos cuentas diferenciadas de base: `Cuenta Individual` y `Cuenta Grupal`.
- Migración automática segura sobre bases `kukulcan.db` existentes.
- Semilla aleatoria persistida (`serpiente_seed`) regenerable por el usuario.
- Emblemas geométricos sin emojis y registro idempotente por `pey_transaction_id`.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import math
import re
import secrets
import sqlite3
import threading
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from backend.calculadora import (
    CATEGORIES,
    MEXICO_SERVICE_TEMPLATES,
    PLAN_MODES,
    advance_due_date,
    calculate_global_summary,
    calculate_subscription_metrics,
    rank_subscriptions,
)
from backend.crypto import FieldCipher

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "kukulcan.db"

DAY_NAMES_SHORT = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
VALID_EMBLEMS = {"kukulcan", "jaguar", "tlaloc", "custom"}
VALID_COLORS = {"jade", "emerald", "terracotta", "obsidian", "slate", "violet", "gold", "sky", "cream"}
_AVATAR_DATA_RE = re.compile(r"^data:image/(?:jpeg|jpg|png|webp);base64,[A-Za-z0-9+/=]+$")
_MAX_AVATAR_DATA_CHARS = 420_000
_USER_ID_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


class GroupCapacityLimitError(ValueError):
    """Se lanza cuando un pago grupal alcanzó el límite de personas configurado."""

    def __init__(self, message: str, current_count: int, max_participants: int, subscription_name: str) -> None:
        super().__init__(message)
        self.current_count = current_count
        self.max_participants = max_participants
        self.subscription_name = subscription_name

COMMUNITY_PEERS: list[dict[str, Any]] = [
    {"public_user_id": "KK-20419M", "name": "Ixchel M.", "initials": "IM", "avatar_emoji": "kukulcan", "streak_days": 12, "progress": 92.0, "score": 428, "bio_goal": "Ahorro diario sin recargos"},
    {"public_user_id": "KK-38172R", "name": "Mateo R.", "initials": "MR", "avatar_emoji": "jaguar", "streak_days": 8, "progress": 81.0, "score": 313, "bio_goal": "Suscripciones y servicios al día"},
    {"public_user_id": "KK-51904T", "name": "Sofía T.", "initials": "ST", "avatar_emoji": "tlaloc", "streak_days": 5, "progress": 68.0, "score": 220, "bio_goal": "Renta y gastos compartidos"},
    {"public_user_id": "KK-64728C", "name": "Diego C.", "initials": "DC", "avatar_emoji": "kukulcan", "streak_days": 3, "progress": 45.0, "score": 138, "bio_goal": "Fondo mensual de streaming y luz"},
    {"public_user_id": "KK-79315G", "name": "Valeria G.", "initials": "VG", "avatar_emoji": "jaguar", "streak_days": 1, "progress": 24.0, "score": 58, "bio_goal": "Empezando mi racha diaria"},
]


def generate_public_user_id() -> str:
    """Genera un ID público legible para localizar usuarios (ej. KK-7M4P9X)."""
    suffix = "".join(secrets.choice(_USER_ID_ALPHABET) for _ in range(6))
    return f"KK-{suffix}"


def validate_avatar_data_url(raw: Any) -> str:
    """Valida estrictamente una imagen base64 segura (JPEG/PNG/WebP; sin SVG ni scripts)."""
    text = str(raw or "").strip()
    if not text:
        return ""
    if len(text) > _MAX_AVATAR_DATA_CHARS:
        raise ValueError("La imagen de perfil es demasiado grande. Intenta con una foto más ligera.")
    if not _AVATAR_DATA_RE.match(text):
        raise ValueError("Formato de foto inválido. Usa únicamente imágenes JPG, PNG o WebP.")
    return text


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def generate_new_seed() -> int:
    """Genera una nueva semilla criptográficamente impredecible entre 1000 y 999999."""
    return 1000 + secrets.randbelow(998999)


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def hash_password(password: str) -> str:
    """Genera hash PBKDF2-HMAC-SHA256 con salt aleatorio de 16 bytes."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000, dklen=32)
    return (
        "pbkdf2_sha256$"
        + base64.urlsafe_b64encode(salt).decode("ascii")
        + "$"
        + base64.urlsafe_b64encode(digest).decode("ascii")
    )


def verify_password(password: str, stored_hash: str) -> bool:
    """Verifica una contraseña contra su hash PBKDF2-HMAC-SHA256 en tiempo constante."""
    if not password or not stored_hash or not stored_hash.startswith("pbkdf2_sha256$"):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3:
        return False
    try:
        salt = base64.urlsafe_b64decode(parts[1].encode("ascii"))
        expected = base64.urlsafe_b64decode(parts[2].encode("ascii"))
    except Exception:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000, dklen=32)
    return hmac.compare_digest(expected, candidate)


def _hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class FondosManager:
    """Repositorio SQLite thread-safe para Kukulcán App Móvil."""

    def __init__(
        self,
        db_path: Path | str = DEFAULT_DB_PATH,
        cipher: Optional[FieldCipher] = None,
    ) -> None:
        self.db_path = Path(db_path)
        self._cipher = cipher or FieldCipher()
        self._lock = threading.RLock()
        self._init_db()

    def _decrypt_account_row(self, row_dict: dict[str, Any]) -> dict[str, Any]:
        if row_dict.get("clabe"):
            row_dict["clabe"] = self._cipher.decrypt(row_dict["clabe"])
        if row_dict.get("tax_id"):
            row_dict["tax_id"] = self._cipher.decrypt(row_dict["tax_id"])
        row_dict["is_bank_linked"] = bool(
            row_dict.get("is_bank_linked")
            or row_dict.get("clabe")
            or row_dict.get("card_last4")
        )
        return row_dict

    def _migrate_sensitive_fields(self, conn: sqlite3.Connection) -> None:
        for row in conn.execute("SELECT id, clabe, tax_id FROM destination_accounts").fetchall():
            clabe_val = row["clabe"] or ""
            tax_val = row["tax_id"] or ""
            new_clabe = self._cipher.encrypt(clabe_val) if (clabe_val and not self._cipher.is_encrypted(clabe_val)) else clabe_val
            new_tax = self._cipher.encrypt(tax_val) if (tax_val and not self._cipher.is_encrypted(tax_val)) else tax_val
            if new_clabe != clabe_val or new_tax != tax_val:
                conn.execute(
                    "UPDATE destination_accounts SET clabe = ?, tax_id = ? WHERE id = ?",
                    (new_clabe, new_tax, row["id"]),
                )

        for row in conn.execute("SELECT id, phone FROM user_profile").fetchall():
            phone_val = row["phone"] or ""
            if phone_val and not self._cipher.is_encrypted(phone_val):
                conn.execute(
                    "UPDATE user_profile SET phone = ? WHERE id = ?",
                    (self._cipher.encrypt(phone_val), row["id"]),
                )

        for row in conn.execute("SELECT id, phone FROM codi_requests").fetchall():
            phone_val = row["phone"] or ""
            if phone_val and not self._cipher.is_encrypted(phone_val):
                conn.execute(
                    "UPDATE codi_requests SET phone = ? WHERE id = ?",
                    (self._cipher.encrypt(phone_val), row["id"]),
                )

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON;")
            yield conn
        finally:
            conn.close()

    def _ensure_column(
        self, conn: sqlite3.Connection, table: str, column: str, definition: str
    ) -> None:
        cols = {
            row["name"]
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS destination_accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    alias TEXT NOT NULL,
                    account_scope TEXT NOT NULL DEFAULT 'individual',
                    holder_name TEXT NOT NULL,
                    bank_name TEXT NOT NULL DEFAULT 'Pey CoDi',
                    card_type TEXT NOT NULL DEFAULT 'fondo_codi',
                    card_last4 TEXT NOT NULL DEFAULT '',
                    card_color TEXT NOT NULL DEFAULT 'jade',
                    clabe TEXT DEFAULT '',
                    entity TEXT NOT NULL DEFAULT 'PERSON',
                    tax_id TEXT DEFAULT '',
                    pey_bank_account_id TEXT DEFAULT '',
                    use_default_pey INTEGER NOT NULL DEFAULT 1,
                    codi_status TEXT NOT NULL DEFAULT 'ACTIVE',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS subscriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'suscripcion',
                    subscription_group TEXT NOT NULL DEFAULT 'individual',
                    service_subtype TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    review_status TEXT NOT NULL DEFAULT 'CONFIRMADO',
                    total_amount REAL NOT NULL,
                    billing_cycle TEXT NOT NULL DEFAULT 'mensual',
                    saving_frequency TEXT NOT NULL DEFAULT 'diario',
                    next_due_date TEXT NOT NULL,
                    participants_count INTEGER NOT NULL DEFAULT 1,
                    destination_account_id INTEGER NOT NULL,
                    saved_amount REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (destination_account_id) REFERENCES destination_accounts(id)
                );

                CREATE TABLE IF NOT EXISTS codi_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    subscription_id INTEGER NOT NULL,
                    destination_account_id INTEGER NOT NULL,
                    pey_codi_qr_id TEXT DEFAULT '',
                    request_type TEXT NOT NULL,
                    qr_string TEXT DEFAULT '',
                    amount REAL NOT NULL DEFAULT 0.0,
                    concept TEXT NOT NULL,
                    num_ref TEXT NOT NULL,
                    phone TEXT DEFAULT '',
                    expiration_seconds INTEGER NOT NULL DEFAULT 3600,
                    expected_payers INTEGER NOT NULL DEFAULT 1,
                    paid_count INTEGER NOT NULL DEFAULT 0,
                    total_collected REAL NOT NULL DEFAULT 0.0,
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    raw_pey_response TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (subscription_id) REFERENCES subscriptions(id) ON DELETE CASCADE,
                    FOREIGN KEY (destination_account_id) REFERENCES destination_accounts(id)
                );

                CREATE TABLE IF NOT EXISTS contributions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    subscription_id INTEGER NOT NULL,
                    codi_request_id INTEGER,
                    pey_transaction_id TEXT NOT NULL UNIQUE,
                    contributor_label TEXT NOT NULL DEFAULT 'Participante CoDi',
                    amount REAL NOT NULL,
                    source TEXT NOT NULL DEFAULT 'WEBHOOK_CODI_QR',
                    paid_at TEXT NOT NULL,
                    FOREIGN KEY (subscription_id) REFERENCES subscriptions(id) ON DELETE CASCADE,
                    FOREIGN KEY (codi_request_id) REFERENCES codi_requests(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS webhook_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    webhook_id TEXT DEFAULT '',
                    event_type TEXT NOT NULL,
                    signature_valid INTEGER NOT NULL DEFAULT 0,
                    payload_json TEXT NOT NULL,
                    result_summary TEXT NOT NULL,
                    received_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS user_profile (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    display_name TEXT NOT NULL DEFAULT 'Viajero Kukulcán',
                    avatar_emoji TEXT NOT NULL DEFAULT 'kukulcan',
                    avatar_custom_data TEXT NOT NULL DEFAULT '',
                    public_user_id TEXT NOT NULL DEFAULT '',
                    bio_goal TEXT NOT NULL DEFAULT 'Ahorro diario sin recargos',
                    phone TEXT NOT NULL DEFAULT '',
                    plan_mode TEXT NOT NULL DEFAULT 'pluma',
                    serpiente_seed INTEGER NOT NULL DEFAULT 4207,
                    serpiente_invert INTEGER NOT NULL DEFAULT 0,
                    hide_balance INTEGER NOT NULL DEFAULT 0,
                    sound_enabled INTEGER NOT NULL DEFAULT 1,
                    ranking_criterion TEXT NOT NULL DEFAULT 'mas_caras',
                    streak_days INTEGER NOT NULL DEFAULT 0,
                    best_streak_days INTEGER NOT NULL DEFAULT 0,
                    last_payment_date TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    public_user_id TEXT NOT NULL DEFAULT '',
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    onboarding_completed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS friends (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    public_user_id TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    avatar_emoji TEXT NOT NULL DEFAULT 'kukulcan',
                    avatar_custom_data TEXT NOT NULL DEFAULT '',
                    streak_days INTEGER NOT NULL DEFAULT 0,
                    best_streak_days INTEGER NOT NULL DEFAULT 0,
                    progress_percent REAL NOT NULL DEFAULT 0,
                    bio_goal TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'AMIGO',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS subscription_members (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    subscription_id INTEGER NOT NULL,
                    member_user_id TEXT NOT NULL,
                    member_name TEXT NOT NULL,
                    avatar_emoji TEXT NOT NULL DEFAULT 'kukulcan',
                    avatar_custom_data TEXT NOT NULL DEFAULT '',
                    streak_days INTEGER NOT NULL DEFAULT 0,
                    invite_status TEXT NOT NULL DEFAULT 'INVITADO',
                    invited_at TEXT NOT NULL,
                    UNIQUE(subscription_id, member_user_id),
                    FOREIGN KEY (subscription_id) REFERENCES subscriptions(id) ON DELETE CASCADE
                );
                """
            )

            # Migraciones seguras si la BD provenía de una versión anterior
            self._ensure_column(conn, "destination_accounts", "account_scope", "TEXT NOT NULL DEFAULT 'individual'")
            self._ensure_column(conn, "destination_accounts", "bank_name", "TEXT NOT NULL DEFAULT 'Sin banco vinculado'")
            self._ensure_column(conn, "destination_accounts", "card_type", "TEXT NOT NULL DEFAULT 'fondo_codi'")
            self._ensure_column(conn, "destination_accounts", "card_last4", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "destination_accounts", "card_color", "TEXT NOT NULL DEFAULT 'jade'")
            self._ensure_column(conn, "destination_accounts", "is_bank_linked", "INTEGER NOT NULL DEFAULT 0")

            self._ensure_column(conn, "subscriptions", "subscription_group", "TEXT NOT NULL DEFAULT 'individual'")
            self._ensure_column(conn, "subscriptions", "service_subtype", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "subscriptions", "notes", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "subscriptions", "review_status", "TEXT NOT NULL DEFAULT 'CONFIRMADO'")

            self._ensure_column(conn, "codi_requests", "allocations_json", "TEXT NOT NULL DEFAULT '[]'")

            self._ensure_column(conn, "user_profile", "serpiente_seed", "INTEGER NOT NULL DEFAULT 4207")
            self._ensure_column(conn, "user_profile", "sound_enabled", "INTEGER NOT NULL DEFAULT 1")
            self._ensure_column(conn, "user_profile", "avatar_custom_data", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "user_profile", "public_user_id", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "users", "public_user_id", "TEXT NOT NULL DEFAULT ''")

            # Limpiar etiquetas técnicas heredadas para usuarios comunes
            conn.execute(
                """
                UPDATE destination_accounts
                SET alias = 'Fondo Personal'
                WHERE alias LIKE '%Pey .env%' OR alias LIKE '%API Key%'
                """
            )
            conn.execute(
                """
                UPDATE destination_accounts
                SET holder_name = 'Sin titular vinculado'
                WHERE holder_name LIKE '%API Key%' OR holder_name = 'Titular Kukulcán'
                """
            )
            conn.execute(
                """
                UPDATE destination_accounts
                SET bank_name = 'Sin banco vinculado'
                WHERE bank_name = 'Pey CoDi' AND (clabe = '' OR clabe IS NULL) AND (card_last4 = '' OR card_last4 IS NULL)
                """
            )
            conn.execute(
                """
                UPDATE destination_accounts
                SET is_bank_linked = 1
                WHERE (clabe IS NOT NULL AND clabe != '') OR (card_last4 IS NOT NULL AND card_last4 != '')
                """
            )

            # Garantizar dos fondos base separados: Fondo Personal y Fondo Grupal
            indiv_exists = conn.execute(
                "SELECT id FROM destination_accounts WHERE account_scope = 'individual' LIMIT 1"
            ).fetchone()
            if not indiv_exists:
                conn.execute(
                    """
                    INSERT INTO destination_accounts (
                        alias, account_scope, holder_name, bank_name, card_type, card_last4,
                        card_color, clabe, entity, tax_id, pey_bank_account_id,
                        use_default_pey, codi_status, is_bank_linked, created_at
                    ) VALUES (?, 'individual', ?, 'Sin banco vinculado', 'fondo_codi', '', 'jade', '', 'PERSON', '', '', 1, 'PENDING_LINK', 0, ?)
                    """,
                    ("Fondo Personal", "Sin titular vinculado", utc_now_iso()),
                )

            group_exists = conn.execute(
                "SELECT id FROM destination_accounts WHERE account_scope = 'grupal' LIMIT 1"
            ).fetchone()
            if not group_exists:
                conn.execute(
                    """
                    INSERT INTO destination_accounts (
                        alias, account_scope, holder_name, bank_name, card_type, card_last4,
                        card_color, clabe, entity, tax_id, pey_bank_account_id,
                        use_default_pey, codi_status, is_bank_linked, created_at
                    ) VALUES (?, 'grupal', ?, 'Sin banco vinculado', 'fondo_codi', '', 'terracotta', '', 'PERSON', '', '', 1, 'PENDING_LINK', 0, ?)
                    """,
                    ("Fondo Grupal", "Sin titular vinculado", utc_now_iso()),
                )

            p_cur = conn.execute("SELECT id, avatar_emoji, public_user_id FROM user_profile WHERE id = 1").fetchone()
            if not p_cur:
                init_uid = self._unique_public_user_id(conn)
                conn.execute(
                    """
                    INSERT INTO user_profile (
                        id, display_name, avatar_emoji, avatar_custom_data, public_user_id, bio_goal, phone,
                        plan_mode, serpiente_seed, serpiente_invert, hide_balance, sound_enabled,
                        ranking_criterion, streak_days, best_streak_days, last_payment_date, updated_at
                    ) VALUES (1, ?, 'kukulcan', '', ?, ?, '', 'pluma', 4207, 0, 0, 1, 'mas_caras', 0, 0, '', ?)
                    """,
                    ("Viajero Kukulcán", init_uid, "Ahorro diario sin recargos", utc_now_iso()),
                )
            else:
                if p_cur["avatar_emoji"] not in VALID_EMBLEMS:
                    conn.execute(
                        "UPDATE user_profile SET avatar_emoji = 'kukulcan' WHERE id = 1"
                    )
                if not str(p_cur["public_user_id"] or "").strip():
                    conn.execute(
                        "UPDATE user_profile SET public_user_id = ? WHERE id = 1",
                        (self._unique_public_user_id(conn),),
                    )

            # Garantizar que todos los usuarios existentes tengan public_user_id único
            missing_users = conn.execute(
                "SELECT id FROM users WHERE public_user_id IS NULL OR public_user_id = ''"
            ).fetchall()
            for u_row in missing_users:
                conn.execute(
                    "UPDATE users SET public_user_id = ? WHERE id = ?",
                    (self._unique_public_user_id(conn), int(u_row["id"])),
                )

            # Sembrar 3 amigos iniciales de la comunidad si aún no existen amigos
            friends_count_row = conn.execute("SELECT COUNT(*) AS cnt FROM friends").fetchone()
            if not friends_count_row or int(friends_count_row["cnt"] or 0) == 0:
                now_f = utc_now_iso()
                for peer in COMMUNITY_PEERS[:3]:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO friends (
                            public_user_id, display_name, avatar_emoji, avatar_custom_data,
                            streak_days, best_streak_days, progress_percent, bio_goal, status, created_at
                        ) VALUES (?, ?, ?, '', ?, ?, ?, ?, 'AMIGO', ?)
                        """,
                        (
                            peer["public_user_id"],
                            peer["name"],
                            peer["avatar_emoji"],
                            int(peer["streak_days"]),
                            max(int(peer["streak_days"]) + 3, int(peer["streak_days"])),
                            float(peer["progress"]),
                            peer["bio_goal"],
                            now_f,
                        ),
                    )

            # Sincronizar suscripciones antiguas con participantes > 1 a etiqueta grupal
            conn.execute(
                "UPDATE subscriptions SET subscription_group = 'grupal' WHERE participants_count > 1 AND subscription_group = 'individual'"
            )
            self._migrate_sensitive_fields(conn)
            conn.commit()

    # ------------------------------------------------------------------
    # Autenticación, Usuarios, Sesiones HttpOnly y Tutorial (Onboarding)
    # ------------------------------------------------------------------
    @staticmethod
    def _unique_public_user_id(conn: sqlite3.Connection) -> str:
        reserved = {p["public_user_id"] for p in COMMUNITY_PEERS}
        for _ in range(30):
            cand = generate_public_user_id()
            if cand in reserved:
                continue
            hit_u = conn.execute(
                "SELECT 1 FROM users WHERE public_user_id = ? LIMIT 1", (cand,)
            ).fetchone()
            hit_p = conn.execute(
                "SELECT 1 FROM user_profile WHERE public_user_id = ? LIMIT 1", (cand,)
            ).fetchone()
            if not hit_u and not hit_p:
                return cand
        return generate_public_user_id()

    @staticmethod
    def _public_user(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "public_user_id": str(row["public_user_id"] or ""),
            "email": str(row["email"]),
            "display_name": str(row["display_name"]),
            "is_demo": bool(row["is_demo"]),
            "onboarding_completed": bool(row["onboarding_completed"]),
            "created_at": str(row["created_at"]),
        }

    def register_user(self, email: str, password: str, display_name: str) -> dict[str, Any]:
        clean_email = (email or "").strip().lower()
        clean_name = (display_name or "").strip()[:45]
        if not clean_name:
            raise ValueError("Ingresa tu nombre para crear tu cuenta.")
        if not _EMAIL_RE.match(clean_email) or len(clean_email) > 120:
            raise ValueError("Ingresa un correo electrónico válido.")
        if not password or len(password) < 6:
            raise ValueError("La contraseña debe tener al menos 6 caracteres.")

        pw_hash = hash_password(password)
        now_iso = utc_now_iso()
        with self._lock, self._connect() as conn:
            exists = conn.execute(
                "SELECT id FROM users WHERE email = ?", (clean_email,)
            ).fetchone()
            if exists:
                raise ValueError("Ya existe una cuenta registrada con ese correo.")
            pub_uid = self._unique_public_user_id(conn)
            cur = conn.execute(
                """
                INSERT INTO users (email, password_hash, display_name, public_user_id, is_demo, onboarding_completed, created_at)
                VALUES (?, ?, ?, ?, 0, 0, ?)
                """,
                (clean_email, pw_hash, clean_name, pub_uid, now_iso),
            )
            conn.execute(
                "UPDATE user_profile SET display_name = ?, public_user_id = ?, updated_at = ? WHERE id = 1",
                (clean_name, pub_uid, now_iso),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE id = ?", (int(cur.lastrowid),)).fetchone()
            return self._public_user(row)

    def authenticate_user(self, email: str, password: str) -> Optional[dict[str, Any]]:
        clean_email = (email or "").strip().lower()
        if not clean_email or not password:
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
            if not row or not verify_password(password, str(row["password_hash"])):
                return None
            pub_uid = str(row["public_user_id"] or "").strip() or self._unique_public_user_id(conn)
            if not row["public_user_id"]:
                conn.execute("UPDATE users SET public_user_id = ? WHERE id = ?", (pub_uid, int(row["id"])))
            conn.execute(
                "UPDATE user_profile SET display_name = ?, public_user_id = ?, updated_at = ? WHERE id = 1",
                (str(row["display_name"]), pub_uid, utc_now_iso()),
            )
            conn.commit()
            refreshed = conn.execute("SELECT * FROM users WHERE id = ?", (int(row["id"]),)).fetchone()
            return self._public_user(refreshed)

    def get_or_create_demo_user(self) -> dict[str, Any]:
        demo_email = "prueba@kukulcan.app"
        now_iso = utc_now_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (demo_email,)).fetchone()
            if not row:
                demo_pw = hash_password(secrets.token_urlsafe(24))
                pub_uid = self._unique_public_user_id(conn)
                cur = conn.execute(
                    """
                    INSERT INTO users (email, password_hash, display_name, public_user_id, is_demo, onboarding_completed, created_at)
                    VALUES (?, ?, 'Usuario de prueba', ?, 1, 0, ?)
                    """,
                    (demo_email, demo_pw, pub_uid, now_iso),
                )
                row = conn.execute("SELECT * FROM users WHERE id = ?", (int(cur.lastrowid),)).fetchone()
            pub_uid = str(row["public_user_id"] or "").strip() or self._unique_public_user_id(conn)
            if not row["public_user_id"]:
                conn.execute("UPDATE users SET public_user_id = ? WHERE id = ?", (pub_uid, int(row["id"])))
            conn.execute(
                "UPDATE user_profile SET display_name = ?, public_user_id = ?, updated_at = ? WHERE id = 1",
                (str(row["display_name"]), pub_uid, now_iso),
            )
            conn.commit()
            refreshed = conn.execute("SELECT * FROM users WHERE id = ?", (int(row["id"]),)).fetchone()
            user = self._public_user(refreshed)

        if not self.list_subscriptions():
            self.seed_demo_data()
        return user

    def create_session(self, user_id: int, ttl_days: int = 7) -> str:
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_session_token(raw_token)
        now_dt = datetime.now(timezone.utc)
        expires_iso = (now_dt + timedelta(days=ttl_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (utc_now_iso(),))
            conn.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                (token_hash, int(user_id), expires_iso, now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")),
            )
            conn.commit()
        return raw_token

    def get_session_user(self, raw_token: Optional[str]) -> Optional[dict[str, Any]]:
        if not raw_token:
            return None
        token_hash = _hash_session_token(raw_token.strip())
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.*
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ? AND s.expires_at > ?
                """,
                (token_hash, utc_now_iso()),
            ).fetchone()
            return self._public_user(row) if row else None

    def delete_session(self, raw_token: Optional[str]) -> None:
        if not raw_token:
            return
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_session_token(raw_token.strip()),))
            conn.commit()

    def set_onboarding_completed(self, user_id: int, completed: bool = True) -> Optional[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE users SET onboarding_completed = ? WHERE id = ?",
                (1 if completed else 0, int(user_id)),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
            return self._public_user(row) if row else None

    def update_user_display_name(self, user_id: int, display_name: str) -> None:
        clean = (display_name or "").strip()[:45]
        if not clean:
            return
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE users SET display_name = ? WHERE id = ?", (clean, int(user_id)))
            conn.commit()

    # ------------------------------------------------------------------
    # Perfil, Plan (Forma Pluma / Serpiente con semilla), Racha y Ranking
    # ------------------------------------------------------------------
    def get_profile(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM user_profile WHERE id = 1").fetchone()
            data = dict(row)
            if data.get("phone"):
                data["phone"] = self._cipher.decrypt(data["phone"])
            data["hide_balance"] = bool(data.get("hide_balance"))
            data["sound_enabled"] = bool(data.get("sound_enabled", 1))
            data["serpiente_seed"] = int(data.get("serpiente_seed") or 4207)
            data["avatar_custom_data"] = str(data.get("avatar_custom_data") or "")
            data["public_user_id"] = str(data.get("public_user_id") or "")
            if data.get("avatar_emoji") not in VALID_EMBLEMS:
                data["avatar_emoji"] = "kukulcan"
            if data["avatar_emoji"] == "custom" and not data["avatar_custom_data"]:
                data["avatar_emoji"] = "kukulcan"
            return data

    def update_profile(self, updates: dict[str, Any]) -> dict[str, Any]:
        current = self.get_profile()

        display_name = str(updates.get("display_name", current["display_name"])).strip() or current["display_name"]
        avatar_raw = str(updates.get("avatar_emoji", current["avatar_emoji"])).strip().lower()
        avatar_emblem = avatar_raw if avatar_raw in VALID_EMBLEMS else current["avatar_emoji"]

        if "avatar_custom_data" in updates:
            avatar_custom_data = validate_avatar_data_url(updates.get("avatar_custom_data"))
            if avatar_custom_data:
                avatar_emblem = "custom"
            elif avatar_emblem == "custom":
                avatar_emblem = "kukulcan"
        else:
            avatar_custom_data = current.get("avatar_custom_data", "")
            if avatar_emblem in ("kukulcan", "jaguar", "tlaloc"):
                avatar_custom_data = ""
            elif avatar_emblem == "custom" and not avatar_custom_data:
                avatar_emblem = "kukulcan"

        bio_goal = str(updates.get("bio_goal", current["bio_goal"])).strip()
        phone = "".join(ch for ch in str(updates.get("phone", current["phone"])) if ch.isdigit())[:10]

        plan_mode = str(updates.get("plan_mode", current["plan_mode"])).strip().lower()
        if plan_mode not in PLAN_MODES:
            plan_mode = current["plan_mode"]

        if updates.get("regenerate_seed"):
            serpiente_seed = generate_new_seed()
        elif "serpiente_seed" in updates:
            try:
                serpiente_seed = max(1, min(9999999, int(updates["serpiente_seed"])))
            except (TypeError, ValueError):
                serpiente_seed = current["serpiente_seed"]
        else:
            serpiente_seed = current["serpiente_seed"]

        hide_balance = 1 if bool(updates.get("hide_balance", current["hide_balance"])) else 0
        sound_enabled = 1 if bool(updates.get("sound_enabled", current["sound_enabled"])) else 0

        ranking_criterion = str(
            updates.get("ranking_criterion", current["ranking_criterion"])
        ).strip().lower()
        if ranking_criterion not in ("mas_caras", "mas_frecuentes", "mas_proximas", "menor_avance"):
            ranking_criterion = "mas_caras"

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE user_profile
                SET display_name = ?,
                    avatar_emoji = ?,
                    avatar_custom_data = ?,
                    bio_goal = ?,
                    phone = ?,
                    plan_mode = ?,
                    serpiente_seed = ?,
                    hide_balance = ?,
                    sound_enabled = ?,
                    ranking_criterion = ?,
                    updated_at = ?
                WHERE id = 1
                """,
                (
                    display_name[:45],
                    avatar_emblem,
                    avatar_custom_data,
                    bio_goal[:80],
                    self._cipher.encrypt(phone),
                    plan_mode,
                    serpiente_seed,
                    hide_balance,
                    sound_enabled,
                    ranking_criterion,
                    utc_now_iso(),
                ),
            )
            conn.commit()
        return self.get_profile()

    def search_users(self, query: str) -> list[dict[str, Any]]:
        """Busca usuarios por ID público (KK-XXXXXX) o nombre devolviendo solo datos públicos."""
        q = (query or "").strip().lower()
        if not q:
            return []

        profile = self.get_profile()
        results: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        def _matches(uid: str, name: str) -> bool:
            return q in uid.lower() or q in name.lower()

        # 1. Perfil activo
        my_uid = str(profile.get("public_user_id") or "")
        my_name = str(profile.get("display_name") or "")
        if my_uid and _matches(my_uid, my_name):
            seen_ids.add(my_uid)
            results.append(
                {
                    "public_user_id": my_uid,
                    "display_name": my_name,
                    "avatar_emoji": profile.get("avatar_emoji", "kukulcan"),
                    "avatar_custom_data": profile.get("avatar_custom_data", ""),
                    "streak_days": int(profile.get("streak_days") or 0),
                    "bio_goal": str(profile.get("bio_goal") or ""),
                    "is_self": True,
                }
            )

        # 2. Usuarios registrados en SQLite (solo campos públicos)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT public_user_id, display_name FROM users ORDER BY id DESC LIMIT 50"
            ).fetchall()
        for r in rows:
            uid = str(r["public_user_id"] or "")
            name = str(r["display_name"] or "")
            if not uid or uid in seen_ids:
                continue
            if _matches(uid, name):
                seen_ids.add(uid)
                results.append(
                    {
                        "public_user_id": uid,
                        "display_name": name,
                        "avatar_emoji": "kukulcan",
                        "avatar_custom_data": "",
                        "streak_days": 0,
                        "bio_goal": "Miembro de Kukulcán",
                        "is_self": False,
                    }
                )

        # 3. Comunidad Kukulcán
        for p in COMMUNITY_PEERS:
            uid = p["public_user_id"]
            if uid in seen_ids:
                continue
            if _matches(uid, p["name"]):
                seen_ids.add(uid)
                results.append(
                    {
                        "public_user_id": uid,
                        "display_name": p["name"],
                        "avatar_emoji": p["avatar_emoji"],
                        "avatar_custom_data": "",
                        "streak_days": p["streak_days"],
                        "bio_goal": p["bio_goal"],
                        "is_self": False,
                    }
                )

        # Priorizar coincidencia exacta de ID primero
        results.sort(key=lambda item: (0 if item["public_user_id"].lower() == q else 1, item["display_name"].lower()))
        return results[:12]

    # ------------------------------------------------------------------
    # Sección Amigos e Invitaciones a Pagos Grupales
    # ------------------------------------------------------------------
    def _build_friend_week_strip(self, streak_days: int, ref_today: Optional[date] = None) -> list[dict[str, Any]]:
        today = ref_today or date.today()
        active = max(0, min(7, int(streak_days or 0)))
        strip: list[dict[str, Any]] = []
        for offset in range(6, -1, -1):
            d_obj = today - timedelta(days=offset)
            strip.append(
                {
                    "date": d_obj.isoformat(),
                    "day_name": "Hoy" if offset == 0 else DAY_NAMES_SHORT[d_obj.weekday()],
                    "day_num": d_obj.day,
                    "completed": offset < active,
                }
            )
        return strip

    def _resolve_public_user_record(self, conn: sqlite3.Connection, public_user_id: str) -> Optional[dict[str, Any]]:
        target_uid = (public_user_id or "").strip().upper()
        if not target_uid:
            return None

        # 1. Buscar en tabla friends
        f_row = conn.execute(
            "SELECT * FROM friends WHERE UPPER(public_user_id) = ? LIMIT 1", (target_uid,)
        ).fetchone()
        if f_row:
            return {
                "public_user_id": str(f_row["public_user_id"]),
                "display_name": str(f_row["display_name"]),
                "avatar_emoji": str(f_row["avatar_emoji"] or "kukulcan"),
                "avatar_custom_data": str(f_row["avatar_custom_data"] or ""),
                "streak_days": int(f_row["streak_days"] or 0),
                "best_streak_days": int(f_row["best_streak_days"] or 0),
                "progress_percent": float(f_row["progress_percent"] or 0.0),
                "bio_goal": str(f_row["bio_goal"] or "Miembro de Kukulcán"),
            }

        # 2. Buscar en COMMUNITY_PEERS
        for p in COMMUNITY_PEERS:
            if p["public_user_id"].upper() == target_uid:
                return {
                    "public_user_id": p["public_user_id"],
                    "display_name": p["name"],
                    "avatar_emoji": p["avatar_emoji"],
                    "avatar_custom_data": "",
                    "streak_days": int(p["streak_days"]),
                    "best_streak_days": int(p["streak_days"]) + 2,
                    "progress_percent": float(p["progress"]),
                    "bio_goal": p["bio_goal"],
                }

        # 3. Buscar en tabla users (otros usuarios registrados)
        u_row = conn.execute(
            "SELECT public_user_id, display_name FROM users WHERE UPPER(public_user_id) = ? LIMIT 1",
            (target_uid,),
        ).fetchone()
        if u_row:
            return {
                "public_user_id": str(u_row["public_user_id"]),
                "display_name": str(u_row["display_name"]),
                "avatar_emoji": "kukulcan",
                "avatar_custom_data": "",
                "streak_days": 0,
                "best_streak_days": 0,
                "progress_percent": 0.0,
                "bio_goal": "Miembro de Kukulcán",
            }
        return None

    def list_friends(self, ref_today: Optional[date] = None) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM friends ORDER BY streak_days DESC, id ASC"
            ).fetchall()
            members_rows = conn.execute(
                """
                SELECT m.*, s.name AS subscription_name, s.total_amount AS subscription_amount
                FROM subscription_members m
                JOIN subscriptions s ON s.id = m.subscription_id
                ORDER BY m.id DESC
                """
            ).fetchall()

        groups_by_uid: dict[str, list[dict[str, Any]]] = {}
        for m in members_rows:
            uid = str(m["member_user_id"])
            groups_by_uid.setdefault(uid, []).append(
                {
                    "member_id": int(m["id"]),
                    "subscription_id": int(m["subscription_id"]),
                    "subscription_name": str(m["subscription_name"]),
                    "subscription_amount": float(m["subscription_amount"] or 0.0),
                    "invite_status": str(m["invite_status"]),
                    "invited_at": str(m["invited_at"]),
                }
            )

        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            uid = str(d["public_user_id"])
            d["streak_days"] = int(d.get("streak_days") or 0)
            d["best_streak_days"] = max(int(d.get("best_streak_days") or 0), d["streak_days"])
            d["progress_percent"] = round(float(d.get("progress_percent") or 0.0), 1)
            d["week_strip"] = self._build_friend_week_strip(d["streak_days"], ref_today=ref_today)
            d["shared_groups"] = groups_by_uid.get(uid, [])
            out.append(d)
        return out

    def add_friend(self, public_user_id: str) -> dict[str, Any]:
        target_uid = (public_user_id or "").strip().upper()
        if not target_uid:
            raise ValueError("Ingresa un ID de usuario válido (ej. KK-64728C).")

        profile = self.get_profile()
        if target_uid == str(profile.get("public_user_id") or "").upper():
            raise ValueError("No puedes agregarte a ti mismo como amigo.")

        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM friends WHERE UPPER(public_user_id) = ? LIMIT 1", (target_uid,)
            ).fetchone()
            if existing:
                return dict(existing)

            resolved = self._resolve_public_user_record(conn, target_uid)
            if not resolved:
                raise ValueError(f"No se encontró ningún usuario con el ID {target_uid}.")

            cur = conn.execute(
                """
                INSERT INTO friends (
                    public_user_id, display_name, avatar_emoji, avatar_custom_data,
                    streak_days, best_streak_days, progress_percent, bio_goal, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'AMIGO', ?)
                """,
                (
                    resolved["public_user_id"],
                    resolved["display_name"],
                    resolved["avatar_emoji"],
                    resolved["avatar_custom_data"],
                    resolved["streak_days"],
                    resolved["best_streak_days"],
                    resolved["progress_percent"],
                    resolved["bio_goal"],
                    utc_now_iso(),
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM friends WHERE id = ?", (int(cur.lastrowid),)).fetchone()
            return dict(row)

    def remove_friend(self, friend_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM friends WHERE id = ?", (int(friend_id),))
            conn.commit()
            return cur.rowcount > 0

    def invite_friend_to_group(
        self,
        subscription_id: int,
        friend_user_id: str,
        invite_status: str = "INVITADO",
        allow_expand: bool = False,
    ) -> dict[str, Any]:
        target_uid = (friend_user_id or "").strip().upper()
        if not target_uid:
            raise ValueError("Selecciona un amigo o ID válido para invitar.")

        profile = self.get_profile()
        if target_uid == str(profile.get("public_user_id") or "").upper():
            raise ValueError("Ya formas parte de este pago grupal como titular.")

        status_clean = "ACEPTADO" if str(invite_status).upper() == "ACEPTADO" else "INVITADO"

        with self._lock, self._connect() as conn:
            sub = conn.execute(
                "SELECT id, name, subscription_group, participants_count FROM subscriptions WHERE id = ?",
                (int(subscription_id),),
            ).fetchone()
            if not sub:
                raise ValueError("El pago grupal seleccionado no existe.")
            if str(sub["subscription_group"]) != "grupal":
                raise ValueError("Solo puedes enviar invitaciones a pagos en modalidad Suscripción grupal.")

            resolved = self._resolve_public_user_record(conn, target_uid)
            if not resolved:
                raise ValueError(f"No se encontró al usuario {target_uid}.")

            existing = conn.execute(
                """
                SELECT * FROM subscription_members
                WHERE subscription_id = ? AND UPPER(member_user_id) = ?
                """,
                (int(subscription_id), target_uid),
            ).fetchone()
            if existing:
                return dict(existing)

            cnt_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM subscription_members WHERE subscription_id = ?",
                (int(subscription_id),),
            ).fetchone()
            current_total = 1 + int(cnt_row["cnt"] or 0)  # Titular + miembros/invitados
            max_allowed = max(2, int(sub["participants_count"] or 2))

            if current_total >= max_allowed:
                if not allow_expand:
                    raise GroupCapacityLimitError(
                        f"Este pago es para {max_allowed} personas y ya alcanzó su límite.",
                        current_count=current_total,
                        max_participants=max_allowed,
                        subscription_name=str(sub["name"]),
                    )
                if max_allowed >= 10:
                    raise ValueError("El límite máximo permitido por grupo es de 10 personas.")
                new_cap = min(10, current_total + 1)
                conn.execute(
                    "UPDATE subscriptions SET participants_count = ? WHERE id = ?",
                    (new_cap, int(subscription_id)),
                )

            cur = conn.execute(
                """
                INSERT INTO subscription_members (
                    subscription_id, member_user_id, member_name, avatar_emoji,
                    avatar_custom_data, streak_days, invite_status, invited_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(subscription_id),
                    resolved["public_user_id"],
                    resolved["display_name"],
                    resolved["avatar_emoji"],
                    resolved["avatar_custom_data"],
                    resolved["streak_days"],
                    status_clean,
                    utc_now_iso(),
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM subscription_members WHERE id = ?", (int(cur.lastrowid),)
            ).fetchone()
            return dict(row)

    def expand_group_participants(
        self, subscription_id: int, new_count: Optional[int] = None
    ) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            sub = conn.execute(
                "SELECT id, name, subscription_group, participants_count FROM subscriptions WHERE id = ?",
                (int(subscription_id),),
            ).fetchone()
            if not sub:
                raise ValueError("Pago no encontrado.")
            if str(sub["subscription_group"]) != "grupal":
                raise ValueError("Solo los pagos grupales admiten ampliar el número de personas.")
            curr = max(2, int(sub["participants_count"] or 2))
            target = (curr + 1) if new_count is None else int(new_count)
            if target > 10:
                raise ValueError("El límite máximo permitido por grupo es de 10 personas.")
            if target < 2:
                raise ValueError("Un pago grupal requiere al menos 2 personas.")
            conn.execute(
                "UPDATE subscriptions SET participants_count = ? WHERE id = ?",
                (target, int(subscription_id)),
            )
            conn.commit()
            return {"subscription_id": int(subscription_id), "participants_count": target}

    def accept_group_invite(self, member_id: int) -> Optional[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE subscription_members SET invite_status = 'ACEPTADO' WHERE id = ?",
                (int(member_id),),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM subscription_members WHERE id = ?", (int(member_id),)
            ).fetchone()
            return dict(row) if row else None

    def remove_group_member(self, member_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM subscription_members WHERE id = ?", (int(member_id),))
            conn.commit()
            return cur.rowcount > 0

    def _register_payment_streak_in_tx(
        self, conn: sqlite3.Connection, payment_day: date
    ) -> None:
        row = conn.execute(
            "SELECT streak_days, best_streak_days, last_payment_date FROM user_profile WHERE id = 1"
        ).fetchone()
        if not row:
            return
        streak = int(row["streak_days"] or 0)
        best = int(row["best_streak_days"] or 0)
        last_str = str(row["last_payment_date"] or "").strip()
        today_iso = payment_day.isoformat()

        if last_str == today_iso:
            new_streak = max(1, streak)
        elif last_str:
            try:
                last_date = datetime.strptime(last_str[:10], "%Y-%m-%d").date()
                delta = (payment_day - last_date).days
                if delta == 1:
                    new_streak = streak + 1
                elif delta > 1:
                    new_streak = 1
                else:
                    new_streak = max(1, streak)
            except ValueError:
                new_streak = 1
        else:
            new_streak = 1

        new_best = max(best, new_streak)
        conn.execute(
            """
            UPDATE user_profile
            SET streak_days = ?, best_streak_days = ?, last_payment_date = ?, updated_at = ?
            WHERE id = 1
            """,
            (new_streak, new_best, today_iso, utc_now_iso()),
        )

    def _build_streak_and_community(
        self,
        profile: dict[str, Any],
        global_progress: float,
        paid_days_set: set[str],
        contributions_count: int,
        ref_today: date,
    ) -> dict[str, Any]:
        week_strip: list[dict[str, Any]] = []
        for offset in range(6, -1, -1):
            d_obj = ref_today - timedelta(days=offset)
            iso = d_obj.isoformat()
            week_strip.append(
                {
                    "date": iso,
                    "day_name": "Hoy" if offset == 0 else DAY_NAMES_SHORT[d_obj.weekday()],
                    "day_num": d_obj.day,
                    "completed": iso in paid_days_set,
                }
            )

        user_streak = int(profile.get("streak_days") or 0)
        user_score = int(
            round(user_streak * 25 + global_progress * 1.4 + min(contributions_count, 20) * 12)
        )

        peers = [
            {
                "public_user_id": p["public_user_id"],
                "name": p["name"],
                "initials": p["initials"],
                "streak_days": p["streak_days"],
                "progress": p["progress"],
                "score": p["score"],
                "is_user": False,
            }
            for p in COMMUNITY_PEERS
        ]
        peers.append(
            {
                "public_user_id": str(profile.get("public_user_id") or ""),
                "name": f"{profile['display_name']} (Tú)",
                "initials": "".join(w[0] for w in profile["display_name"].split()[:2]).upper() or "KU",
                "streak_days": user_streak,
                "progress": global_progress,
                "score": user_score,
                "is_user": True,
            }
        )
        peers.sort(key=lambda p: (-p["score"], -p["streak_days"]))
        user_rank = 1
        for idx, p in enumerate(peers, start=1):
            p["rank"] = idx
            if p["is_user"]:
                user_rank = idx

        percentile = max(5, min(99, int(round((1 - (user_rank - 1) / len(peers)) * 100))))

        return {
            "streak_days": user_streak,
            "best_streak_days": int(profile.get("best_streak_days") or 0),
            "paid_today": ref_today.isoformat() in paid_days_set,
            "week_strip": week_strip,
            "user_rank": user_rank,
            "total_peers": len(peers),
            "top_percentile": percentile,
            "user_score": user_score,
            "leaderboard": peers,
        }

    # ------------------------------------------------------------------
    # Sección 3: Tarjetas y Fondos (Separación Individual y Grupal)
    # ------------------------------------------------------------------
    def list_accounts(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM destination_accounts ORDER BY id ASC"
            ).fetchall()
            return [self._decrypt_account_row(dict(r)) for r in rows]

    def get_account(self, account_id: int) -> Optional[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM destination_accounts WHERE id = ?", (account_id,)
            ).fetchone()
            return self._decrypt_account_row(dict(row)) if row else None

    def get_default_account_for_scope(self, scope: str = "individual") -> Optional[dict[str, Any]]:
        sc = "grupal" if str(scope).strip().lower() == "grupal" else "individual"
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM destination_accounts WHERE account_scope = ? ORDER BY id ASC LIMIT 1",
                (sc,),
            ).fetchone()
            if not row:
                row = conn.execute(
                    "SELECT * FROM destination_accounts ORDER BY id ASC LIMIT 1"
                ).fetchone()
            return self._decrypt_account_row(dict(row)) if row else None

    def create_account(
        self,
        alias: str,
        holder_name: str,
        clabe: str = "",
        entity: str = "PERSON",
        tax_id: str = "",
        pey_bank_account_id: str = "",
        use_default_pey: bool = True,
        codi_status: str = "ACTIVE",
        bank_name: str = "Pey CoDi",
        card_type: str = "fondo_codi",
        card_last4: str = "",
        card_color: str = "jade",
        account_scope: str = "individual",
    ) -> dict[str, Any]:
        scope_norm = "grupal" if str(account_scope).strip().lower() == "grupal" else "individual"
        clean_last4 = "".join(ch for ch in (card_last4 or "") if ch.isdigit())[-4:]
        if not clean_last4 and len(clabe.strip()) >= 4:
            clean_last4 = clabe.strip()[-4:]

        color_norm = card_color.strip().lower() if card_color else ("terracotta" if scope_norm == "grupal" else "jade")
        if color_norm not in VALID_COLORS:
            color_norm = "terracotta" if scope_norm == "grupal" else "jade"

        bank_linked = 1 if (clabe.strip() or clean_last4) else 0

        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO destination_accounts (
                    alias, account_scope, holder_name, bank_name, card_type, card_last4,
                    card_color, clabe, entity, tax_id, pey_bank_account_id,
                    use_default_pey, codi_status, is_bank_linked, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    alias.strip()[:50],
                    scope_norm,
                    holder_name.strip()[:50],
                    (bank_name or "Cuenta bancaria").strip()[:35],
                    (card_type or "fondo_codi").strip().lower(),
                    clean_last4,
                    color_norm,
                    self._cipher.encrypt(clabe.strip()),
                    entity.strip().upper() or "PERSON",
                    self._cipher.encrypt(tax_id.strip().upper()[:13]),
                    pey_bank_account_id.strip(),
                    1 if use_default_pey else 0,
                    codi_status.strip().upper() or "ACTIVE",
                    bank_linked,
                    utc_now_iso(),
                ),
            )
            conn.commit()
            new_acc_id = int(cur.lastrowid)
        return self.get_account(new_acc_id)  # type: ignore[return-value]

    def link_bank_to_account(
        self,
        account_id: int,
        bank_name: str,
        holder_name: str,
        clabe: str = "",
        card_last4: str = "",
        alias: Optional[str] = None,
        entity: str = "PERSON",
        tax_id: str = "",
        pey_bank_account_id: Optional[str] = None,
        use_default_pey: Optional[bool] = None,
        codi_status: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """Vincula una cuenta bancaria (CLABE/tarjeta) a un fondo monetario existente."""
        existing = self.get_account(account_id)
        if not existing:
            return None

        clean_clabe = clabe.strip().replace(" ", "")
        clean_last4 = "".join(ch for ch in (card_last4 or "") if ch.isdigit())[-4:]
        if not clean_last4 and len(clean_clabe) >= 4:
            clean_last4 = clean_clabe[-4:]
        if not clean_last4 and not clean_clabe:
            clean_last4 = str(existing.get("card_last4") or "")

        new_alias = (alias or existing["alias"]).strip()[:50] or existing["alias"]
        new_bank = (bank_name or existing.get("bank_name") or "Banco México").strip()[:35]
        new_holder = (holder_name or existing.get("holder_name") or "").strip()[:50]
        new_pey_id = pey_bank_account_id if pey_bank_account_id is not None else str(existing.get("pey_bank_account_id") or "")
        new_use_def = (1 if use_default_pey else 0) if use_default_pey is not None else int(existing.get("use_default_pey", 1))
        new_status = (codi_status or ("ACTIVE" if (clean_clabe or clean_last4) else existing.get("codi_status") or "ACTIVE")).strip().upper()
        bank_linked = 1 if (clean_clabe or clean_last4) else int(bool(existing.get("is_bank_linked")))

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE destination_accounts
                SET alias = ?,
                    bank_name = ?,
                    holder_name = ?,
                    card_last4 = ?,
                    clabe = ?,
                    entity = ?,
                    tax_id = ?,
                    pey_bank_account_id = ?,
                    use_default_pey = ?,
                    codi_status = ?,
                    is_bank_linked = ?
                WHERE id = ?
                """,
                (
                    new_alias,
                    new_bank,
                    new_holder,
                    clean_last4,
                    self._cipher.encrypt(clean_clabe) if clean_clabe else (self._cipher.encrypt(existing["clabe"]) if existing.get("clabe") else ""),
                    (entity or existing.get("entity") or "PERSON").strip().upper(),
                    self._cipher.encrypt(tax_id.strip().upper()[:13]) if tax_id else (self._cipher.encrypt(existing["tax_id"]) if existing.get("tax_id") else ""),
                    new_pey_id,
                    new_use_def,
                    new_status,
                    bank_linked,
                    account_id,
                ),
            )
            conn.commit()
        return self.get_account(account_id)

    def delete_account(self, account_id: int) -> tuple[bool, str]:
        with self._lock, self._connect() as conn:
            target = conn.execute(
                "SELECT id, account_scope FROM destination_accounts WHERE id = ?",
                (account_id,),
            ).fetchone()
            if not target:
                return False, "Tarjeta o fondo no encontrado."

            scope = target["account_scope"]
            same_scope_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM destination_accounts WHERE account_scope = ?",
                (scope,),
            ).fetchone()["cnt"]
            if same_scope_count <= 1:
                label = "Grupal" if scope == "grupal" else "Individual"
                return False, f"Debes conservar al menos una Cuenta {label} activa."

            fallback = conn.execute(
                "SELECT id FROM destination_accounts WHERE account_scope = ? AND id != ? ORDER BY id ASC LIMIT 1",
                (scope, account_id),
            ).fetchone()
            fallback_id = int(fallback["id"])

            conn.execute(
                "UPDATE subscriptions SET destination_account_id = ? WHERE destination_account_id = ?",
                (fallback_id, account_id),
            )
            conn.execute(
                "UPDATE codi_requests SET destination_account_id = ? WHERE destination_account_id = ?",
                (fallback_id, account_id),
            )
            conn.execute("DELETE FROM destination_accounts WHERE id = ?", (account_id,))
            conn.commit()
            return True, "Tarjeta/fondo eliminado correctamente."

    def update_account_codi_status(
        self,
        codi_status: str,
        account_id: Optional[int] = None,
        pey_bank_account_id: Optional[str] = None,
        clabe: Optional[str] = None,
    ) -> int:
        with self._lock, self._connect() as conn:
            if account_id is not None:
                cur = conn.execute(
                    "UPDATE destination_accounts SET codi_status = ? WHERE id = ?",
                    (codi_status, account_id),
                )
            elif pey_bank_account_id:
                cur = conn.execute(
                    "UPDATE destination_accounts SET codi_status = ? WHERE pey_bank_account_id = ?",
                    (codi_status, pey_bank_account_id),
                )
            elif clabe:
                target_clabe = clabe.strip()
                matched_ids = [
                    r["id"]
                    for r in conn.execute("SELECT id, clabe FROM destination_accounts").fetchall()
                    if r["clabe"] and hmac.compare_digest(self._cipher.decrypt(r["clabe"]), target_clabe)
                ]
                updated = 0
                for mid in matched_ids:
                    cur = conn.execute(
                        "UPDATE destination_accounts SET codi_status = ? WHERE id = ?",
                        (codi_status, mid),
                    )
                    updated += cur.rowcount
                conn.commit()
                return updated
            else:
                return 0
            conn.commit()
            return cur.rowcount

    # ------------------------------------------------------------------
    # Sección 2: Suscripciones, Rentas y Servicios Periódicos
    # ------------------------------------------------------------------
    def list_subscriptions(
        self,
        today: Optional[date] = None,
        plan_mode: Optional[str] = None,
        serpiente_seed: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        profile = self.get_profile()
        active_plan = plan_mode if plan_mode in PLAN_MODES else profile["plan_mode"]
        seed_val = int(serpiente_seed if serpiente_seed is not None else profile["serpiente_seed"])

        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT s.*,
                       a.alias AS account_alias,
                       a.account_scope AS account_scope,
                       a.bank_name AS account_bank_name,
                       a.card_color AS account_card_color,
                       a.holder_name AS account_holder_name,
                       a.clabe AS account_clabe,
                       a.codi_status AS account_codi_status
                FROM subscriptions s
                JOIN destination_accounts a ON a.id = s.destination_account_id
                ORDER BY s.next_due_date ASC, s.id ASC
                """
            ).fetchall()

            enriched: list[dict[str, Any]] = []
            for r in rows:
                sub_dict = dict(r)
                if sub_dict.get("account_clabe"):
                    sub_dict["account_clabe"] = self._cipher.decrypt(sub_dict["account_clabe"])
                contribs = conn.execute(
                    """
                    SELECT * FROM contributions
                    WHERE subscription_id = ?
                    ORDER BY id DESC
                    LIMIT 20
                    """,
                    (sub_dict["id"],),
                ).fetchall()
                sub_dict["contributions"] = [dict(c) for c in contribs]

                active_qrs = conn.execute(
                    """
                    SELECT * FROM codi_requests
                    WHERE subscription_id = ?
                    ORDER BY id DESC
                    LIMIT 5
                    """,
                    (sub_dict["id"],),
                ).fetchall()
                sub_dict["recent_requests"] = [dict(q) for q in active_qrs]

                if str(sub_dict.get("subscription_group") or "individual") == "grupal":
                    mem_rows = conn.execute(
                        """
                        SELECT * FROM subscription_members
                        WHERE subscription_id = ?
                        ORDER BY id ASC
                        """,
                        (sub_dict["id"],),
                    ).fetchall()
                    group_members: list[dict[str, Any]] = [
                        {
                            "id": 0,
                            "member_user_id": str(profile.get("public_user_id") or ""),
                            "member_name": str(profile.get("display_name") or "Tú"),
                            "avatar_emoji": str(profile.get("avatar_emoji") or "kukulcan"),
                            "avatar_custom_data": str(profile.get("avatar_custom_data") or ""),
                            "streak_days": int(profile.get("streak_days") or 0),
                            "invite_status": "TITULAR",
                            "is_self": True,
                        }
                    ]
                    for m in mem_rows:
                        md = dict(m)
                        md["is_self"] = False
                        group_members.append(md)
                    sub_dict["group_members"] = group_members
                else:
                    sub_dict["group_members"] = []

                enriched.append(
                    calculate_subscription_metrics(
                        sub_dict,
                        plan_mode=active_plan,
                        today=today,
                        serpiente_seed=seed_val,
                    )
                )
            return enriched

    def get_subscription(
        self,
        subscription_id: int,
        today: Optional[date] = None,
        plan_mode: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        for sub in self.list_subscriptions(today=today, plan_mode=plan_mode):
            if sub["id"] == subscription_id:
                return sub
        return None

    def create_subscription(
        self,
        name: str,
        category: str,
        total_amount: float,
        billing_cycle: str,
        saving_frequency: str = "diario",
        next_due_date: str = "",
        participants_count: int = 1,
        destination_account_id: Optional[int] = None,
        service_subtype: str = "",
        notes: str = "",
        review_status: str = "CONFIRMADO",
        subscription_group: Optional[str] = None,
    ) -> dict[str, Any]:
        cat = category.strip().lower()
        if cat not in CATEGORIES:
            cat = "suscripcion"
        try:
            amt = float(total_amount)
        except (TypeError, ValueError) as exc:
            raise ValueError("El monto debe ser un número válido.") from exc
        if not math.isfinite(amt) or amt <= 0 or amt > 10_000_000:
            raise ValueError("El monto del pago debe ser mayor a $0 y menor a $10,000,000 MXN.")
        amt = round(amt, 2)

        parts = max(1, min(50, int(participants_count or 1)))
        group_norm = str(subscription_group or "").strip().lower()
        if group_norm not in ("individual", "grupal"):
            group_norm = "grupal" if parts > 1 else "individual"
        if group_norm == "grupal" and parts < 2:
            parts = 2
        if group_norm == "individual":
            parts = 1

        # Validar fecha ISO YYYY-MM-DD
        due_clean = (next_due_date or "").strip()[:10]
        try:
            datetime.strptime(due_clean, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("La fecha de cobro debe tener formato YYYY-MM-DD.") from exc

        with self._lock, self._connect() as conn:
            if destination_account_id is None:
                acc_row = conn.execute(
                    "SELECT id FROM destination_accounts WHERE account_scope = ? ORDER BY id ASC LIMIT 1",
                    (group_norm,),
                ).fetchone()
                if not acc_row:
                    acc_row = conn.execute(
                        "SELECT id FROM destination_accounts ORDER BY id ASC LIMIT 1"
                    ).fetchone()
                if not acc_row:
                    raise ValueError("No existe ninguna cuenta destino configurada.")
                destination_account_id = int(acc_row["id"])
            else:
                acc_exists = conn.execute(
                    "SELECT id FROM destination_accounts WHERE id = ?",
                    (int(destination_account_id),),
                ).fetchone()
                if not acc_exists:
                    raise ValueError("La cuenta destino seleccionada no existe.")

            cur = conn.execute(
                """
                INSERT INTO subscriptions (
                    name, category, subscription_group, service_subtype, notes, review_status,
                    total_amount, billing_cycle, saving_frequency,
                    next_due_date, participants_count, destination_account_id,
                    saved_amount, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?)
                """,
                (
                    name.strip()[:60],
                    cat,
                    group_norm,
                    service_subtype.strip()[:30],
                    notes.strip()[:140],
                    review_status.strip().upper() or "CONFIRMADO",
                    amt,
                    billing_cycle.strip().lower(),
                    (saving_frequency or "diario").strip().lower(),
                    due_clean,
                    parts,
                    int(destination_account_id),
                    utc_now_iso(),
                ),
            )
            conn.commit()
            new_id = int(cur.lastrowid)
        return self.get_subscription(new_id)  # type: ignore[return-value]

    def delete_subscription(self, subscription_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM subscriptions WHERE id = ?", (subscription_id,))
            conn.commit()
            return cur.rowcount > 0

    def advance_subscription_cycle(self, subscription_id: int) -> Optional[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM subscriptions WHERE id = ?", (subscription_id,)
            ).fetchone()
            if not row:
                return None
            new_due = advance_due_date(row["next_due_date"], row["billing_cycle"])
            surplus = round(max(0.0, float(row["saved_amount"]) - float(row["total_amount"])), 2)
            conn.execute(
                """
                UPDATE subscriptions
                SET next_due_date = ?, saved_amount = ?
                WHERE id = ?
                """,
                (new_due, surplus, subscription_id),
            )
            conn.commit()
        return self.get_subscription(subscription_id)

    # ------------------------------------------------------------------
    # Solicitudes de Cobro CoDi (QR Personal, QR Compartido y Push)
    # ------------------------------------------------------------------
    def next_num_ref(self, subscription_id: int) -> str:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 AS nxt FROM codi_requests").fetchone()
            seq = int(row["nxt"])
        ref = f"{subscription_id % 99:02d}{seq % 100000:05d}".lstrip("0")
        return ref or "1001"

    def save_codi_request(
        self,
        subscription_id: int,
        destination_account_id: int,
        pey_codi_qr_id: str,
        request_type: str,
        qr_string: str,
        amount: float,
        concept: str,
        num_ref: str,
        expiration_seconds: int = 3600,
        expected_payers: int = 1,
        phone: str = "",
        status: str = "ACTIVE",
        raw_pey_response: Optional[dict[str, Any]] = None,
        allocations: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        alloc_payload = allocations if isinstance(allocations, list) else []
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO codi_requests (
                    subscription_id, destination_account_id, pey_codi_qr_id,
                    request_type, qr_string, amount, concept, num_ref, phone,
                    expiration_seconds, expected_payers, paid_count, total_collected,
                    status, raw_pey_response, allocations_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0.0, ?, ?, ?, ?)
                """,
                (
                    int(subscription_id),
                    int(destination_account_id),
                    pey_codi_qr_id or "",
                    request_type,
                    qr_string or "",
                    round(float(amount), 2),
                    concept,
                    num_ref,
                    self._cipher.encrypt(phone),
                    int(expiration_seconds),
                    max(1, int(expected_payers)),
                    status,
                    json.dumps(raw_pey_response or {}, ensure_ascii=False),
                    json.dumps(alloc_payload, ensure_ascii=False),
                    utc_now_iso(),
                ),
            )
            conn.commit()
            req_id = int(cur.lastrowid)
        return self.get_codi_request(req_id)  # type: ignore[return-value]

    def get_codi_request(self, request_id: int) -> Optional[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT r.*,
                       s.name AS subscription_name,
                       s.category AS subscription_category,
                       s.subscription_group AS subscription_group,
                       s.total_amount AS subscription_total_amount,
                       s.saved_amount AS subscription_saved_amount,
                       s.participants_count AS subscription_participants,
                       a.alias AS account_alias,
                       a.account_scope AS account_scope,
                       a.bank_name AS account_bank_name,
                       a.holder_name AS account_holder_name
                FROM codi_requests r
                JOIN subscriptions s ON s.id = r.subscription_id
                JOIN destination_accounts a ON a.id = r.destination_account_id
                WHERE r.id = ?
                """,
                (request_id,),
            ).fetchone()
            if not row:
                return None
            data = dict(row)
            if data.get("phone"):
                data["phone"] = self._cipher.decrypt(data["phone"])
            try:
                data["allocations"] = json.loads(data.get("allocations_json") or "[]")
            except (ValueError, TypeError):
                data["allocations"] = []
            payments = conn.execute(
                """
                SELECT * FROM contributions
                WHERE codi_request_id = ?
                ORDER BY id DESC
                """,
                (request_id,),
            ).fetchall()
            data["payments"] = [dict(p) for p in payments]
            return data

    def find_codi_request_for_webhook(
        self,
        pey_codi_qr_id: Optional[str] = None,
        codi_request_id: Optional[int] = None,
        num_ref: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = None
            if pey_codi_qr_id:
                row = conn.execute(
                    "SELECT id FROM codi_requests WHERE pey_codi_qr_id = ? ORDER BY id DESC LIMIT 1",
                    (pey_codi_qr_id,),
                ).fetchone()
            if not row and codi_request_id:
                row = conn.execute(
                    "SELECT id FROM codi_requests WHERE id = ?",
                    (int(codi_request_id),),
                ).fetchone()
            if not row and num_ref:
                row = conn.execute(
                    "SELECT id FROM codi_requests WHERE num_ref = ? ORDER BY id DESC LIMIT 1",
                    (str(num_ref),),
                ).fetchone()
            if not row:
                return None
        return self.get_codi_request(int(row["id"]))

    # ------------------------------------------------------------------
    # Registro Idempotente de Pagos CoDi + Racha Diaria
    # ------------------------------------------------------------------
    def record_contribution(
        self,
        subscription_id: int,
        amount: float,
        pey_transaction_id: str,
        codi_request_id: Optional[int] = None,
        contributor_label: str = "Pago CoDi",
        source: str = "WEBHOOK_CODI_QR",
        paid_at: Optional[str] = None,
    ) -> dict[str, Any]:
        try:
            amt = float(amount)
        except (TypeError, ValueError):
            return {"recorded": False, "duplicate": False, "reason": "Monto inválido."}
        if not math.isfinite(amt) or amt <= 0:
            return {"recorded": False, "duplicate": False, "reason": "Monto menor o igual a 0."}
        amt = round(amt, 2)

        paid_ts = paid_at or utc_now_iso()
        try:
            pay_day = datetime.strptime(paid_ts[:10], "%Y-%m-%d").date()
        except ValueError:
            pay_day = date.today()

        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM contributions WHERE pey_transaction_id = ? OR pey_transaction_id LIKE ?",
                (pey_transaction_id, f"{pey_transaction_id}:sub:%"),
            ).fetchone()
            if existing:
                return {
                    "recorded": False,
                    "duplicate": True,
                    "contribution": dict(existing),
                }

            # Verificar si la solicitud corresponde a un Plan Diario consolidado (múltiples pagos)
            allocations: list[dict[str, Any]] = []
            if codi_request_id:
                req_alloc_row = conn.execute(
                    "SELECT allocations_json FROM codi_requests WHERE id = ?",
                    (int(codi_request_id),),
                ).fetchone()
                if req_alloc_row and req_alloc_row["allocations_json"]:
                    try:
                        parsed_allocs = json.loads(req_alloc_row["allocations_json"])
                        if isinstance(parsed_allocs, list):
                            for item in parsed_allocs:
                                if not isinstance(item, dict):
                                    continue
                                s_id = int(item.get("subscription_id") or 0)
                                s_amt = round(float(item.get("amount") or 0.0), 2)
                                if s_id > 0 and s_amt > 0:
                                    exists_sub = conn.execute(
                                        "SELECT id FROM subscriptions WHERE id = ?",
                                        (s_id,),
                                    ).fetchone()
                                    if exists_sub:
                                        allocations.append({"subscription_id": s_id, "amount": s_amt})
                    except (ValueError, TypeError):
                        allocations = []

            if len(allocations) >= 2:
                planned_sum = sum(a["amount"] for a in allocations)
                total_cents = int(round(amt * 100))
                distributed_cents: list[int] = []
                running = 0
                for idx, a in enumerate(allocations):
                    if idx == len(allocations) - 1:
                        share_c = max(0, total_cents - running)
                    else:
                        share_c = int(round(total_cents * (a["amount"] / planned_sum)))
                        running += share_c
                    distributed_cents.append(share_c)

                inserted_rows: list[dict[str, Any]] = []
                for a, share_c in zip(allocations, distributed_cents):
                    if share_c <= 0:
                        continue
                    part_amt = round(share_c / 100.0, 2)
                    part_tx_id = f"{pey_transaction_id}:sub:{a['subscription_id']}"
                    cur = conn.execute(
                        """
                        INSERT INTO contributions (
                            subscription_id, codi_request_id, pey_transaction_id,
                            contributor_label, amount, source, paid_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            int(a["subscription_id"]),
                            int(codi_request_id),
                            part_tx_id,
                            contributor_label.strip()[:60] or "Plan Diario CoDi",
                            part_amt,
                            source,
                            paid_ts,
                        ),
                    )
                    conn.execute(
                        """
                        UPDATE subscriptions
                        SET saved_amount = ROUND(saved_amount + ?, 2)
                        WHERE id = ?
                        """,
                        (part_amt, int(a["subscription_id"])),
                    )
                    row_i = conn.execute(
                        "SELECT * FROM contributions WHERE id = ?", (int(cur.lastrowid),)
                    ).fetchone()
                    if row_i:
                        inserted_rows.append(dict(row_i))

                if codi_request_id:
                    req_row = conn.execute(
                        "SELECT expected_payers, paid_count FROM codi_requests WHERE id = ?",
                        (int(codi_request_id),),
                    ).fetchone()
                    if req_row:
                        new_paid_count = int(req_row["paid_count"]) + 1
                        new_status = (
                            "COMPLETED"
                            if new_paid_count >= int(req_row["expected_payers"])
                            else "ACTIVE"
                        )
                        conn.execute(
                            """
                            UPDATE codi_requests
                            SET paid_count = ?,
                                total_collected = ROUND(total_collected + ?, 2),
                                status = ?
                            WHERE id = ?
                            """,
                            (new_paid_count, amt, new_status, int(codi_request_id)),
                        )

                self._register_payment_streak_in_tx(conn, pay_day)
                conn.commit()
                return {
                    "recorded": True,
                    "duplicate": False,
                    "distributed_count": len(inserted_rows),
                    "contribution": inserted_rows[0] if inserted_rows else None,
                    "contributions": inserted_rows,
                }

            sub_exists = conn.execute(
                "SELECT id FROM subscriptions WHERE id = ?",
                (subscription_id,),
            ).fetchone()
            if not sub_exists:
                return {
                    "recorded": False,
                    "duplicate": False,
                    "reason": f"La suscripción #{subscription_id} no existe.",
                }

            cur = conn.execute(
                """
                INSERT INTO contributions (
                    subscription_id, codi_request_id, pey_transaction_id,
                    contributor_label, amount, source, paid_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(subscription_id),
                    int(codi_request_id) if codi_request_id else None,
                    pey_transaction_id,
                    contributor_label.strip()[:60] or "Pago CoDi",
                    amt,
                    source,
                    paid_ts,
                ),
            )

            conn.execute(
                """
                UPDATE subscriptions
                SET saved_amount = ROUND(saved_amount + ?, 2)
                WHERE id = ?
                """,
                (amt, int(subscription_id)),
            )

            if codi_request_id:
                req_row = conn.execute(
                    "SELECT expected_payers, paid_count FROM codi_requests WHERE id = ?",
                    (int(codi_request_id),),
                ).fetchone()
                if req_row:
                    new_paid_count = int(req_row["paid_count"]) + 1
                    new_status = (
                        "COMPLETED"
                        if new_paid_count >= int(req_row["expected_payers"])
                        else "ACTIVE"
                    )
                    conn.execute(
                        """
                        UPDATE codi_requests
                        SET paid_count = ?,
                            total_collected = ROUND(total_collected + ?, 2),
                            status = ?
                        WHERE id = ?
                        """,
                        (new_paid_count, amt, new_status, int(codi_request_id)),
                    )

            self._register_payment_streak_in_tx(conn, pay_day)

            conn.commit()
            contrib_row = conn.execute(
                "SELECT * FROM contributions WHERE id = ?", (int(cur.lastrowid),)
            ).fetchone()
            return {
                "recorded": True,
                "duplicate": False,
                "contribution": dict(contrib_row),
            }

    def log_webhook_event(
        self,
        webhook_id: str,
        event_type: str,
        signature_valid: bool,
        payload: dict[str, Any],
        result_summary: str,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO webhook_events (
                    webhook_id, event_type, signature_valid,
                    payload_json, result_summary, received_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    webhook_id or "",
                    event_type or "unknown",
                    1 if signature_valid else 0,
                    json.dumps(payload, ensure_ascii=False),
                    result_summary,
                    utc_now_iso(),
                ),
            )
            conn.commit()

    def get_dashboard_snapshot(
        self,
        today: Optional[date] = None,
        plan_override: Optional[str] = None,
        ranking_override: Optional[str] = None,
    ) -> dict[str, Any]:
        ref_today = today or date.today()
        profile = self.get_profile()
        active_plan = plan_override if plan_override in PLAN_MODES else profile["plan_mode"]
        active_rank = ranking_override or profile.get("ranking_criterion", "mas_caras")
        seed_val = int(profile.get("serpiente_seed") or 4207)

        accounts = self.list_accounts()
        subscriptions = self.list_subscriptions(
            today=ref_today,
            plan_mode=active_plan,
            serpiente_seed=seed_val,
        )
        ranked_carousel = rank_subscriptions(subscriptions, criterion=active_rank)

        today_iso = ref_today.isoformat()
        with self._lock, self._connect() as conn:
            hist_row = conn.execute(
                "SELECT COALESCE(SUM(amount), 0.0) AS total, COUNT(*) AS cnt FROM contributions"
            ).fetchone()
            historical_total = float(hist_row["total"] or 0.0)
            contributions_count = int(hist_row["cnt"] or 0)

            today_row = conn.execute(
                "SELECT COALESCE(SUM(amount), 0.0) AS paid_today FROM contributions WHERE substr(paid_at, 1, 10) = ?",
                (today_iso,),
            ).fetchone()
            paid_today_total = float(today_row["paid_today"] or 0.0)

            day_rows = conn.execute(
                "SELECT DISTINCT substr(paid_at, 1, 10) AS pday FROM contributions ORDER BY pday DESC LIMIT 30"
            ).fetchall()
            paid_days_set = {str(r["pday"]) for r in day_rows if r["pday"]}

            recent_contribs = conn.execute(
                """
                SELECT c.*, s.name AS subscription_name, s.category AS subscription_category,
                       s.subscription_group AS subscription_group
                FROM contributions c
                JOIN subscriptions s ON s.id = c.subscription_id
                ORDER BY c.id DESC
                LIMIT 30
                """
            ).fetchall()

            recent_webhooks = conn.execute(
                "SELECT * FROM webhook_events ORDER BY id DESC LIMIT 15"
            ).fetchall()

        summary = calculate_global_summary(
            enriched_subscriptions=subscriptions,
            accounts=accounts,
            historical_deposits_total=historical_total,
            plan_mode=active_plan,
            paid_today_total=paid_today_total,
            serpiente_seed=seed_val,
        )

        social_and_streak = self._build_streak_and_community(
            profile=profile,
            global_progress=summary["global_progress_percent"],
            paid_days_set=paid_days_set,
            contributions_count=contributions_count,
            ref_today=ref_today,
        )

        return {
            "profile": profile,
            "social": social_and_streak,
            "friends": self.list_friends(ref_today=ref_today),
            "summary": summary,
            "accounts": accounts,
            "subscriptions": subscriptions,
            "carousel_subscriptions": ranked_carousel,
            "templates": MEXICO_SERVICE_TEMPLATES,
            "recent_contributions": [dict(c) for c in recent_contribs],
            "recent_webhooks": [dict(w) for w in recent_webhooks],
            "encryption_status": {
                "active": True,
                "scheme": "HMAC-SHA256-CTR-EtM-v1",
                "protected_fields": ["clabe", "tax_id", "phone"],
            },
        }

    def seed_demo_data(self, today: Optional[date] = None) -> list[dict[str, Any]]:
        """Carga ejemplos con precios reales de México separados entre Cuenta Individual y Cuenta Grupal."""
        ref_today = today or date.today()
        indiv_acc = self.get_default_account_for_scope("individual")
        group_acc = self.get_default_account_for_scope("grupal")
        indiv_id = indiv_acc["id"] if indiv_acc else 1
        group_id = group_acc["id"] if group_acc else indiv_id

        samples = [
            {
                "name": "Música Dúo",
                "category": "suscripcion",
                "subscription_group": "grupal",
                "service_subtype": "Música",
                "total_amount": 189.0,
                "billing_cycle": "mensual",
                "saving_frequency": "diario",
                "next_due_date": (ref_today + timedelta(days=11)).isoformat(),
                "participants_count": 2,
                "destination_account_id": group_id,
            },
            {
                "name": "Streaming Familiar",
                "category": "suscripcion",
                "subscription_group": "grupal",
                "service_subtype": "Streaming",
                "total_amount": 369.0,
                "billing_cycle": "mensual",
                "saving_frequency": "diario",
                "next_due_date": (ref_today + timedelta(days=13)).isoformat(),
                "participants_count": 4,
                "destination_account_id": group_id,
            },
            {
                "name": "Renta Departamento",
                "category": "renta",
                "subscription_group": "grupal",
                "service_subtype": "Vivienda",
                "total_amount": 9000.0,
                "billing_cycle": "mensual",
                "saving_frequency": "diario",
                "next_due_date": (ref_today + timedelta(days=17)).isoformat(),
                "participants_count": 3,
                "destination_account_id": group_id,
            },
            {
                "name": "Música Individual",
                "category": "suscripcion",
                "subscription_group": "individual",
                "service_subtype": "Música",
                "total_amount": 139.0,
                "billing_cycle": "mensual",
                "saving_frequency": "diario",
                "next_due_date": (ref_today + timedelta(days=9)).isoformat(),
                "participants_count": 1,
                "destination_account_id": indiv_id,
            },
            {
                "name": "Internet Hogar",
                "category": "servicio",
                "subscription_group": "individual",
                "service_subtype": "Internet",
                "total_amount": 599.0,
                "billing_cycle": "mensual",
                "saving_frequency": "diario",
                "next_due_date": (ref_today + timedelta(days=12)).isoformat(),
                "participants_count": 1,
                "destination_account_id": indiv_id,
            },
        ]

        created: list[dict[str, Any]] = []
        existing_names = {s["name"].lower() for s in self.list_subscriptions(today=ref_today)}
        for item in samples:
            if item["name"].lower() not in existing_names:
                created.append(self.create_subscription(**item))

        # Asignar amigos de ejemplo a los pagos grupales iniciales para mostrarlos en chiquita
        all_subs = self.list_subscriptions(today=ref_today)
        demo_members_map = {
            "música dúo": [("KK-20419M", "ACEPTADO")],
            "streaming familiar": [("KK-20419M", "ACEPTADO"), ("KK-38172R", "INVITADO")],
            "renta departamento": [("KK-38172R", "ACEPTADO"), ("KK-51904T", "ACEPTADO")],
        }
        for sub in all_subs:
            if sub.get("subscription_group") != "grupal":
                continue
            key = str(sub.get("name") or "").lower()
            if key in demo_members_map and len(sub.get("group_members") or []) <= 1:
                for uid, st in demo_members_map[key]:
                    try:
                        self.invite_friend_to_group(int(sub["id"]), uid, invite_status=st)
                    except ValueError:
                        pass
        return created
