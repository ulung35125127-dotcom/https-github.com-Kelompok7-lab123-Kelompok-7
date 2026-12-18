"""
Logika database SQLite untuk Sistem Peminjaman & Pengembalian Buku
Perpustakaan Politeknik Negeri Semarang (studi kasus Kelompok 7).
"""

import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
import tempfile
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _resolve_db_path() -> Path:
    """Gunakan folder aplikasi, atau folder sementara bila filesystem read-only
    (misalnya saat dijalankan di Streamlit Community Cloud)."""
    if os.environ.get("PERPUSTAKAAN_DB"):
        return Path(os.environ["PERPUSTAKAAN_DB"])
    if os.access(BASE_DIR, os.W_OK):
        return BASE_DIR / "perpustakaan.db"
    return Path(tempfile.gettempdir()) / "perpustakaan.db"


DB_PATH = _resolve_db_path()

# ---------------------------------------------------------------------------
# Aturan perpustakaan (sesuai studi kasus)
# ---------------------------------------------------------------------------
MASA_PINJAM = 7                 # hari
MAKS_PINJAM = 2                 # buku dalam satu waktu
DENDA_PER_HARI = 1_000          # rupiah / buku / hari
HARGA_PENGGANTI_DEFAULT = 100_000
HARGA_PENGGANTI_CONTOH = {
    "B001": ("Algoritma dan Pemrograman", 125_000),
    "B002": ("Basis Data", 115_000),
    "B003": ("Pemrograman Python untuk Pemula", 95_000),
    "B004": ("Jaringan Komputer", 195_000),
    "B005": ("Matematika Diskrit", 210_000),
    "B006": ("Sistem Operasi", 220_000),
    "B007": ("Dasar-Dasar Akuntansi", 75_000),
    "B008": ("Perancangan Teknik Mesin", 275_000),
    "B009": ("Metodologi Penelitian", 85_000),
    "B010": ("Bahasa Indonesia Akademik", 70_000),
}
DENDA_RUSAK_RINGAN_PERSEN = 10
DENDA_RUSAK_BERAT_PERSEN = 50
DENDA_HILANG_PERSEN = 100

ROLES = {"student", "staff", "head"}
ROLE_LABELS = {
    "student": "Mahasiswa / Anggota Perpustakaan",
    "staff": "Staf Perpustakaan / Staf Admin Perpus",
    "head": "Kepala Perpustakaan",
}
ROLE_PERMISSIONS = {
    "student": {
        "view_dashboard", "view_catalog", "view_stock", "submit_loan_request",
        "view_own_member", "view_own_loans", "view_own_requests", "view_own_reports",
    },
    "staff": {
        "view_dashboard", "view_catalog", "view_stock", "submit_loan_request",
        "process_loan", "return_loan", "verify_fine", "accept_replacement",
        "manage_books", "archive_books", "change_password", "manage_users",
        "view_members", "manage_members", "view_loans", "view_loan_requests",
        "view_audit", "view_reports",
    },
    "head": {
        "view_dashboard", "view_catalog", "view_stock", "approve_special_request",
        "view_audit", "view_reports",
    },
}

KONDISI_BUKU = ["Baik", "Rusak Ringan", "Rusak Berat", "Hilang"]
BOBOT_KONDISI = {"Baik": 0, "Rusak Ringan": 1, "Rusak Berat": 2, "Hilang": 3}

JENIS_BUKU = [
    "Buku Teks",
    "Modul Praktikum",
    "Laporan Tugas Akhir",
    "Jurnal Ilmiah",
    "Referensi Umum",
]

PROGRAM_STUDI = [
    "Teknik Informatika",
    "Teknik Elektro",
    "Teknik Mesin",
    "Teknik Sipil",
    "Akuntansi",
    "Administrasi Bisnis",
    "Lainnya",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS buku (
    id_buku        TEXT PRIMARY KEY,
    judul_buku     TEXT NOT NULL,
    pengarang      TEXT,
    penerbit       TEXT,
    tahun_terbit   INTEGER,
    jenis_buku     TEXT,
    harga_pengganti INTEGER NOT NULL DEFAULT 100000,
    stok_total     INTEGER NOT NULL DEFAULT 1,
    stok_tersedia  INTEGER NOT NULL DEFAULT 1,
    archived_at    TEXT
);

CREATE TABLE IF NOT EXISTS anggota (
    id_anggota     TEXT PRIMARY KEY,
    nim            TEXT UNIQUE NOT NULL,
    nama_lengkap   TEXT NOT NULL,
    nomor_telepon  TEXT,
    email          TEXT,
    program_studi  TEXT,
    status_aktif   INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS users (
    id_user        INTEGER PRIMARY KEY AUTOINCREMENT,
    username       TEXT NOT NULL UNIQUE,
    password_hash  TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('student', 'staff', 'head')),
    member_id      TEXT UNIQUE,
    is_active      INTEGER NOT NULL DEFAULT 1,
    created_at     TEXT NOT NULL,
    FOREIGN KEY (member_id) REFERENCES anggota (id_anggota)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id_audit       INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id       INTEGER,
    actor_username TEXT NOT NULL DEFAULT 'system',
    actor_role     TEXT,
    action         TEXT NOT NULL,
    outcome        TEXT NOT NULL,
    target_type    TEXT,
    target_id      TEXT,
    details        TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS peminjaman (
    id_peminjaman             INTEGER PRIMARY KEY AUTOINCREMENT,
    id_anggota                TEXT NOT NULL,
    id_buku                   TEXT NOT NULL,
    harga_pengganti           INTEGER NOT NULL DEFAULT 100000,
    tanggal_pinjam            TEXT NOT NULL,
    tanggal_wajib_kembali     TEXT NOT NULL,
    tanggal_realisasi_kembali TEXT,
    kondisi_pinjam            TEXT NOT NULL DEFAULT 'Baik',
    kondisi_kembali           TEXT,
    denda_keterlambatan       INTEGER NOT NULL DEFAULT 0,
    denda_kerusakan           INTEGER NOT NULL DEFAULT 0,
    denda_akumulasi           INTEGER NOT NULL DEFAULT 0,
    pengganti_diterima         INTEGER NOT NULL DEFAULT 0,
    status                    TEXT NOT NULL DEFAULT 'Dipinjam',
    izin_khusus               INTEGER NOT NULL DEFAULT 0,
    catatan                   TEXT,
    FOREIGN KEY (id_anggota) REFERENCES anggota (id_anggota),
    FOREIGN KEY (id_buku) REFERENCES buku (id_buku)
);

CREATE TABLE IF NOT EXISTS loan_requests (
    id_request       INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id        TEXT NOT NULL,
    submitted_by     INTEGER NOT NULL,
    is_special       INTEGER NOT NULL DEFAULT 0,
    status           TEXT NOT NULL,
    request_note     TEXT NOT NULL DEFAULT '',
    decision_by      INTEGER,
    decision_note    TEXT,
    requested_at     TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    FOREIGN KEY (member_id) REFERENCES anggota (id_anggota),
    FOREIGN KEY (submitted_by) REFERENCES users (id_user),
    FOREIGN KEY (decision_by) REFERENCES users (id_user)
);

CREATE TABLE IF NOT EXISTS loan_request_items (
    id_item          INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id       INTEGER NOT NULL,
    book_id          TEXT NOT NULL,
    FOREIGN KEY (request_id) REFERENCES loan_requests (id_request),
    FOREIGN KEY (book_id) REFERENCES buku (id_buku),
    UNIQUE (request_id, book_id)
);

CREATE INDEX IF NOT EXISTS idx_peminjaman_anggota ON peminjaman (id_anggota);
CREATE INDEX IF NOT EXISTS idx_peminjaman_buku ON peminjaman (id_buku);
CREATE INDEX IF NOT EXISTS idx_peminjaman_status ON peminjaman (status);
CREATE INDEX IF NOT EXISTS idx_audit_created_at ON audit_log (created_at);
CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_log (actor_id);
CREATE INDEX IF NOT EXISTS idx_loan_requests_status ON loan_requests (status);
CREATE INDEX IF NOT EXISTS idx_loan_requests_member ON loan_requests (member_id);
"""


# ---------------------------------------------------------------------------
# Koneksi & inisialisasi
# ---------------------------------------------------------------------------
def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with closing(get_conn()) as conn, conn:
        conn.executescript(SCHEMA)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(buku)")}
        if "harga_pengganti" not in columns:
            conn.execute(
                "ALTER TABLE buku ADD COLUMN harga_pengganti INTEGER NOT NULL DEFAULT 100000"
            )
        if "archived_at" not in columns:
            conn.execute("ALTER TABLE buku ADD COLUMN archived_at TEXT")
        loan_columns = {row["name"] for row in conn.execute("PRAGMA table_info(peminjaman)")}
        if "pengganti_diterima" not in loan_columns:
            conn.execute(
                "ALTER TABLE peminjaman ADD COLUMN pengganti_diterima INTEGER NOT NULL DEFAULT 0"
            )
        if "harga_pengganti" not in loan_columns:
            conn.execute(
                "ALTER TABLE peminjaman ADD COLUMN harga_pengganti INTEGER NOT NULL DEFAULT 100000"
            )
            conn.execute(
                """UPDATE peminjaman SET harga_pengganti = COALESCE(
                       (SELECT harga_pengganti FROM buku WHERE buku.id_buku = peminjaman.id_buku),
                       100000)"""
            )
        for id_buku, (judul, harga) in HARGA_PENGGANTI_CONTOH.items():
            updated = conn.execute(
                """UPDATE buku SET harga_pengganti = ?
                   WHERE id_buku = ? AND judul_buku = ? AND harga_pengganti = ?""",
                (harga, id_buku, judul, HARGA_PENGGANTI_DEFAULT),
            )
            if updated.rowcount:
                samples = conn.execute(
                    """SELECT id_peminjaman, kondisi_kembali, denda_keterlambatan
                       FROM peminjaman
                       WHERE id_buku = ? AND catatan LIKE 'Data contoh sistem%'
                         AND harga_pengganti = ?""",
                    (id_buku, HARGA_PENGGANTI_DEFAULT),
                ).fetchall()
                for sample in samples:
                    denda_rusak = _hitung_denda_kondisi(harga, sample["kondisi_kembali"] or "Baik")
                    conn.execute(
                        """UPDATE peminjaman
                           SET harga_pengganti = ?, denda_kerusakan = ?,
                               denda_akumulasi = denda_keterlambatan + ?
                           WHERE id_peminjaman = ?""",
                        (harga, denda_rusak, denda_rusak, sample["id_peminjaman"]),
                    )
    _seed_if_empty()
    sync_statuses()


class PermissionDenied(PermissionError):
    """Raised when the authenticated user's role cannot perform an action."""


def hash_password(password: str) -> str:
    if len(password) < 10:
        raise ValueError("Kata sandi harus terdiri dari minimal 10 karakter.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 310_000)
    return "pbkdf2_sha256$310000${}${}".format(
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iterations, salt_text, digest_text = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_text.encode("ascii"))
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(iterations)
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _audit(conn: sqlite3.Connection, action: str, outcome: str,
           actor: sqlite3.Row | None = None, target_type: str = "",
           target_id: str = "", details: str = "") -> None:
    conn.execute(
        """INSERT INTO audit_log
           (actor_id, actor_username, actor_role, action, outcome,
            target_type, target_id, details, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            actor["id_user"] if actor else None,
            actor["username"] if actor else "system",
            actor["role"] if actor else None,
            action,
            outcome,
            target_type,
            str(target_id) if target_id else "",
            details[:1000],
            datetime.now(timezone.utc).isoformat(),
        ),
    )


def _record_bootstrap_failure(details: str) -> None:
    try:
        with closing(get_conn()) as conn:
            _audit(conn, "bootstrap_accounts", "denied", details=details)
            conn.commit()
    except sqlite3.Error:
        pass


def _bootstrap_integrity_message(error: sqlite3.IntegrityError) -> tuple[str, str]:
    message = str(error).casefold()
    if "users.username" in message:
        return "Username sudah terdaftar. Gunakan username lain.", "duplicate_username"
    if "users.member_id" in message:
        return "ID anggota sudah memiliki akun. Periksa kembali ID anggota.", "duplicate_member_id"
    if "foreign key" in message:
        return "ID anggota tidak ditemukan. Pilih ID anggota yang valid.", "invalid_member_reference"
    return "Akun tidak dapat dibuat karena data duplikat atau tidak valid.", "constraint_violation"


def bootstrap_user_accounts(provided_token: str, configured_token: str,
                            accounts: list[dict]) -> None:
    if len(configured_token) < 16 or not hmac.compare_digest(provided_token, configured_token):
        _record_bootstrap_failure("invalid_setup_token")
        raise PermissionDenied("Token penyiapan akun tidak valid.")

    try:
        if not isinstance(accounts, list) or len(accounts) != len(ROLES):
            raise ValueError("Penyiapan awal harus membuat tepat tiga akun, satu untuk setiap peran.")

        usernames: set[str] = set()
        member_ids: set[str] = set()
        prepared = []
        for account in accounts:
            if not isinstance(account, dict):
                raise ValueError("Data akun tidak valid. Periksa kembali semua field.")
            username = str(account.get("username") or "").strip()
            password = str(account.get("password") or "")
            role = account.get("role")
            member_id = str(account.get("member_id") or "").strip() or None

            if not username:
                raise ValueError("Username wajib diisi untuk setiap akun.")
            if len(username) < 3:
                raise ValueError("Username harus terdiri dari minimal 3 karakter.")
            username_key = username.casefold()
            if username_key in usernames:
                raise ValueError("Username duplikat di dalam formulir. Gunakan username berbeda.")
            usernames.add(username_key)

            if member_id:
                member_key = member_id.casefold()
                if member_key in member_ids:
                    raise ValueError("ID anggota duplikat di dalam formulir. Gunakan ID anggota berbeda.")
                member_ids.add(member_key)

            if role not in ROLES:
                raise ValueError("Peran akun tidak valid.")
            if role == "student" and not member_id:
                raise ValueError("ID anggota wajib diisi untuk akun mahasiswa.")
            if role != "student" and member_id:
                raise ValueError("Hanya akun mahasiswa yang ditautkan ke ID anggota.")

            prepared.append((username, hash_password(password), role, member_id))

        if {account[2] for account in prepared} != ROLES:
            raise ValueError("Buat tepat satu akun untuk setiap peran: mahasiswa, staf, dan kepala.")
    except ValueError as exc:
        _record_bootstrap_failure("invalid_input")
        raise

    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")

        for username, _, _, member_id in prepared:
            if conn.execute(
                "SELECT 1 FROM users WHERE username = ? COLLATE NOCASE", (username,)
            ).fetchone():
                raise ValueError("Username sudah terdaftar. Gunakan username lain.")
            if member_id and conn.execute(
                "SELECT 1 FROM users WHERE member_id = ? COLLATE NOCASE", (member_id,)
            ).fetchone():
                raise ValueError("ID anggota sudah memiliki akun. Periksa kembali ID anggota.")

        for username, _, role, member_id in prepared:
            if role == "student" and not conn.execute(
                "SELECT 1 FROM anggota WHERE id_anggota = ? AND status_aktif = 1", (member_id,)
            ).fetchone():
                raise ValueError("ID anggota tidak ditemukan atau tidak aktif.")

        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise PermissionDenied("Akun awal sudah dibuat.")

        for username, password_hash, role, member_id in prepared:
            conn.execute(
                """INSERT INTO users (username, password_hash, role, member_id, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (username, password_hash, role, member_id, datetime.now(timezone.utc).isoformat()),
            )
        _audit(conn, "bootstrap_accounts", "allowed", details="three_roles_created")
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        friendly_message, audit_detail = _bootstrap_integrity_message(exc)
        _record_bootstrap_failure(audit_detail)
        raise ValueError(friendly_message) from None
    except (PermissionDenied, ValueError) as exc:
        conn.rollback()
        _record_bootstrap_failure(
            "accounts_already_exist" if isinstance(exc, PermissionDenied) else "duplicate_or_invalid_input"
        )
        raise
    except Exception:
        conn.rollback()
        _record_bootstrap_failure("unexpected_database_error")
        raise
    finally:
        conn.close()


def authenticate_user(username: str, password: str) -> dict | None:
    normalized = username.strip()
    with closing(get_conn()) as conn, conn:
        user = conn.execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE", (normalized,)
        ).fetchone()
        if user and user["is_active"] and verify_password(password, user["password_hash"]):
            _audit(conn, "login", "allowed", user, "user", str(user["id_user"]))
            return {key: user[key] for key in ("id_user", "username", "role", "member_id")}
        _audit(
            conn, "login", "denied", user, "user",
            str(user["id_user"]) if user else normalized,
            "invalid_credentials_or_inactive",
        )
    return None


def _get_user_by_id(user_id: int) -> dict | None:
    data = _rows(
        "SELECT id_user, username, role, member_id, is_active FROM users WHERE id_user = ?",
        (user_id,),
    )
    return data[0] if data else None


def user_count() -> int:
    with closing(get_conn()) as conn:
        return int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])


def validate_session(user_id: int) -> dict | None:
    user = _get_user_by_id(user_id)
    if user is None or not user["is_active"]:
        return None
    return {key: user[key] for key in ("id_user", "username", "role", "member_id")}


def require_permission(user_id: int, permission: str) -> dict:
    with closing(get_conn()) as conn, conn:
        user = conn.execute(
            "SELECT * FROM users WHERE id_user = ?", (user_id,)
        ).fetchone()
        allowed = bool(
            user and user["is_active"] and
            permission in ROLE_PERMISSIONS.get(user["role"], set())
        )
        _audit(
            conn,
            permission,
            "allowed" if allowed else "denied",
            user,
            "user" if user is None else "",
            str(user_id) if user is None else "",
            details="" if allowed else "permission_denied",
        )
        if not allowed:
            conn.commit()
            raise PermissionDenied(f"Akses ditolak untuk aksi: {permission}.")
        return {key: user[key] for key in ("id_user", "username", "role", "member_id")}


def change_password(actor_id: int, target_user_id: int, new_password: str) -> None:
    actor = require_permission(actor_id, "change_password")
    password_hash = hash_password(new_password)
    with closing(get_conn()) as conn, conn:
        target = conn.execute(
            "SELECT id_user, username, role FROM users WHERE id_user = ?", (target_user_id,)
        ).fetchone()
        if target is None:
            _audit(conn, "change_password", "denied", target_type="user",
                   target_id=str(target_user_id), details="target_user_not_found")
            conn.commit()
            raise ValueError("Akun pengguna tidak ditemukan.")
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id_user = ?",
            (password_hash, target_user_id),
        )
        _audit(conn, "change_password", "allowed", actor, "user", str(target_user_id))


def create_student_user(actor_id: int, username: str, password: str, member_id: str) -> int:
    actor = require_permission(actor_id, "manage_users")
    username = username.strip()
    if len(username) < 3:
        raise ValueError("Username minimal 3 karakter.")
    password_hash = hash_password(password)
    with closing(get_conn()) as conn, conn:
        duplicate = conn.execute(
            "SELECT id_user FROM users WHERE username = ? COLLATE NOCASE", (username,)
        ).fetchone()
        if duplicate:
            _audit(conn, "create_student_user", "denied", actor, "user", username,
                   "username_already_exists")
            conn.commit()
            raise ValueError("Username sudah digunakan.")
        if not conn.execute(
            "SELECT 1 FROM anggota WHERE id_anggota = ? AND status_aktif = 1", (member_id,)
        ).fetchone():
            raise ValueError("Akun harus ditautkan ke anggota aktif.")
        try:
            cursor = conn.execute(
                """INSERT INTO users (username, password_hash, role, member_id, created_at)
                   VALUES (?, ?, 'student', ?, ?)""",
                (username, password_hash, member_id, datetime.now(timezone.utc).isoformat()),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("Username atau anggota sudah memiliki akun.") from exc
        user_id = int(cursor.lastrowid)
        _audit(conn, "create_student_user", "allowed", actor, "user", str(user_id))
        return user_id


def set_user_active(actor_id: int, target_user_id: int, active: bool) -> None:
    actor = require_permission(actor_id, "manage_users")
    with closing(get_conn()) as conn, conn:
        target = conn.execute(
            "SELECT id_user, role, is_active FROM users WHERE id_user = ?", (target_user_id,)
        ).fetchone()
        if target is None:
            _audit(conn, "set_user_active", "denied", actor, "user", str(target_user_id),
                   "target_user_not_found")
            conn.commit()
            raise ValueError("Akun pengguna tidak ditemukan.")
        if not active and target["role"] == "staff":
            other_staff = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'staff' AND is_active = 1 AND id_user <> ?",
                (target_user_id,),
            ).fetchone()[0]
            if other_staff == 0:
                raise ValueError("Akun staf aktif terakhir tidak dapat dinonaktifkan.")
        conn.execute("UPDATE users SET is_active = ? WHERE id_user = ?",
                     (1 if active else 0, target_user_id))
        _audit(conn, "set_user_active", "allowed", actor, "user", str(target_user_id),
               f"active={int(active)}")


def list_users(actor_id: int) -> list[dict]:
    require_permission(actor_id, "manage_users")
    return _rows(
        """SELECT u.id_user, u.username, u.role, u.member_id, u.is_active,
                  a.nama_lengkap, a.nim
           FROM users u LEFT JOIN anggota a ON a.id_anggota = u.member_id
           ORDER BY u.role, u.username"""
    )


def list_stock(actor_id: int) -> list[dict]:
    require_permission(actor_id, "view_stock")
    with closing(get_conn()) as conn, conn:
        _audit(conn, "view_stock", "allowed", _get_user_by_id(actor_id))
    return _rows(
        """SELECT id_buku, judul_buku, jenis_buku, harga_pengganti,
                  stok_total, stok_tersedia
           FROM buku WHERE archived_at IS NULL ORDER BY judul_buku"""
    )


def list_audit(actor_id: int, limit: int = 500) -> list[dict]:
    actor = require_permission(actor_id, "view_audit")
    limit = min(max(int(limit), 1), 1000)
    with closing(get_conn()) as conn, conn:
        _audit(conn, "view_audit", "allowed", actor)
    return _rows(
        """SELECT id_audit, actor_username, actor_role, action, outcome,
                  target_type, target_id, details, created_at
           FROM audit_log ORDER BY id_audit DESC LIMIT ?""",
        (limit,),
    )


def list_library_report(actor_id: int, status: str = "Semua", cari: str = "") -> list[dict]:
    return list_peminjaman(actor_id, status, cari)


def _hitung_denda_kondisi(harga_pengganti: int, kondisi: str) -> int:
    persentase = {
        "Baik": 0,
        "Rusak Ringan": DENDA_RUSAK_RINGAN_PERSEN,
        "Rusak Berat": DENDA_RUSAK_BERAT_PERSEN,
        "Hilang": DENDA_HILANG_PERSEN,
    }.get(kondisi, 0)
    return max(0, (int(harga_pengganti) * persentase + 50) // 100)


def _seed_if_empty() -> None:
    with closing(get_conn()) as conn, conn:
        jumlah = conn.execute("SELECT COUNT(*) AS n FROM buku").fetchone()["n"]
        if jumlah:
            return

        buku = [
            ("B001", "Algoritma dan Pemrograman", "Rinaldi Munir", "Informatika", 2019, "Buku Teks", 4, 125_000),
            ("B002", "Basis Data", "Fathansyah", "Informatika", 2018, "Buku Teks", 5, 115_000),
            ("B003", "Pemrograman Python untuk Pemula", "Budi Raharjo", "Andi Publisher", 2021, "Modul Praktikum", 3, 95_000),
            ("B004", "Jaringan Komputer", "Andrew S. Tanenbaum", "Pearson", 2014, "Buku Teks", 3, 195_000),
            ("B005", "Matematika Diskrit", "Kenneth H. Rosen", "McGraw-Hill", 2018, "Buku Teks", 4, 210_000),
            ("B006", "Sistem Operasi", "Abraham Silberschatz", "Wiley", 2017, "Buku Teks", 3, 220_000),
            ("B007", "Dasar-Dasar Akuntansi", "Mardiasmo", "Andi Publisher", 2016, "Referensi Umum", 2, 75_000),
            ("B008", "Perancangan Teknik Mesin", "Joseph E. Shigley", "Erlangga", 2015, "Buku Teks", 2, 275_000),
            ("B009", "Metodologi Penelitian", "Sugiyono", "Alfabeta", 2019, "Referensi Umum", 4, 85_000),
            ("B010", "Bahasa Indonesia Akademik", "Gorys Keraf", "Gramedia", 2017, "Referensi Umum", 3, 70_000),
        ]
        conn.executemany(
            """INSERT INTO buku
               (id_buku, judul_buku, pengarang, penerbit, tahun_terbit, jenis_buku,
                stok_total, stok_tersedia, harga_pengganti)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[6], b[7]) for b in buku],
        )

        anggota = [
            ("A001", "20240009", "Chandra Hernaldi", "0812-3456-0009", "chandra@student.polines.ac.id", "Teknik Informatika"),
            ("A002", "20240015", "Jauzaa Lubnaa", "0812-3456-0015", "jauzaa@student.polines.ac.id", "Teknik Informatika"),
            ("A003", "20240018", "Marahita Aldila S", "0812-3456-0018", "marahita@student.polines.ac.id", "Teknik Elektro"),
            ("A004", "20240023", "Ranum Darwari", "0812-3456-0023", "ranum@student.polines.ac.id", "Akuntansi"),
            ("A005", "20240028", "Ulung Galih", "0812-3456-0028", "ulung@student.polines.ac.id", "Teknik Mesin"),
            ("A006", "20230041", "Dimas Prakoso", "0812-3456-0041", "dimas@student.polines.ac.id", "Teknik Sipil"),
            ("A007", "20240052", "Salsabila Putri", "0812-3456-0052", "salsabila@student.polines.ac.id", "Administrasi Bisnis"),
        ]
        conn.executemany(
            """INSERT INTO anggota
               (id_anggota, nim, nama_lengkap, nomor_telepon, email, program_studi, status_aktif)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [(a[0], a[1], a[2], a[3], a[4], a[5], 0 if a[0] == "A006" else 1) for a in anggota],
        )

        today = date.today()

        def sample(id_anggota, id_buku, pinjam_selisih, kembali_selisih, kondisi_kembali, status):
            tgl_pinjam = today - timedelta(days=pinjam_selisih)
            tgl_wajib = tgl_pinjam + timedelta(days=MASA_PINJAM)
            tgl_kembali = None if kembali_selisih is None else today - timedelta(days=kembali_selisih)
            harga_pengganti = conn.execute(
                "SELECT harga_pengganti FROM buku WHERE id_buku = ?", (id_buku,)
            ).fetchone()[0]
            denda_late = 0
            if tgl_kembali:
                denda_late = max(0, (tgl_kembali - tgl_wajib).days) * DENDA_PER_HARI
            denda_rusak = 0
            if kondisi_kembali in ("Rusak Ringan", "Rusak Berat", "Hilang"):
                denda_rusak = _hitung_denda_kondisi(harga_pengganti, kondisi_kembali)
            conn.execute(
                """INSERT INTO peminjaman
                   (id_anggota, id_buku, harga_pengganti, tanggal_pinjam, tanggal_wajib_kembali,
                    tanggal_realisasi_kembali, kondisi_pinjam, kondisi_kembali,
                    denda_keterlambatan, denda_kerusakan, denda_akumulasi, status, catatan)
                   VALUES (?, ?, ?, ?, ?, ?, 'Baik', ?, ?, ?, ?, ?, ?)""",
                (
                    id_anggota, id_buku, harga_pengganti, tgl_pinjam.isoformat(), tgl_wajib.isoformat(),
                    tgl_kembali.isoformat() if tgl_kembali else None,
                    kondisi_kembali,
                    denda_late, denda_rusak, denda_late + denda_rusak, status,
                    "Data contoh sistem",
                ),
            )
            # Hanya peminjaman yang masih berjalan yang mengurangi stok tersedia.
            if status in ("Dipinjam", "Terlambat"):
                conn.execute(
                    "UPDATE buku SET stok_tersedia = stok_tersedia - 1 WHERE id_buku = ?",
                    (id_buku,),
                )

        sample("A001", "B001", 3, None, None, "Dipinjam")
        sample("A001", "B003", 10, None, None, "Terlambat")
        sample("A002", "B002", 15, 5, "Baik", "Kembali")
        sample("A003", "B004", 2, None, None, "Dipinjam")
        sample("A004", "B005", 20, 13, "Rusak Ringan", "Kembali")


def sync_statuses() -> None:
    """Selaraskan status keterlambatan dengan tanggal hari ini."""
    today = date.today().isoformat()
    with closing(get_conn()) as conn, conn:
        conn.execute(
            """UPDATE peminjaman SET status = 'Terlambat'
               WHERE status = 'Dipinjam' AND tanggal_wajib_kembali < ?""",
            (today,),
        )
        conn.execute(
            """UPDATE peminjaman SET status = 'Dipinjam'
               WHERE status = 'Terlambat' AND tanggal_wajib_kembali >= ?""",
            (today,),
        )


# ---------------------------------------------------------------------------
# Utilitas
# ---------------------------------------------------------------------------
def _rows(sql: str, params: tuple = ()) -> list[dict]:
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def _next_id(prefix: str, table: str, column: str) -> str:
    rows = _rows(f"SELECT {column} AS kode FROM {table}")
    angka = []
    for r in rows:
        kode = str(r["kode"])
        if kode.startswith(prefix) and kode[len(prefix):].isdigit():
            angka.append(int(kode[len(prefix):]))
    return f"{prefix}{max(angka, default=0) + 1:03d}"


# ---------------------------------------------------------------------------
# Buku
# ---------------------------------------------------------------------------
def list_buku(actor_id: int, cari: str = "", jenis: str = "Semua",
              include_archived: bool = False) -> list[dict]:
    user = require_permission(actor_id, "manage_books" if include_archived else "view_catalog")
    sql = "SELECT * FROM buku WHERE 1=1"
    params: list = []
    if not include_archived:
        sql += " AND archived_at IS NULL"
    if cari.strip():
        sql += " AND (judul_buku LIKE ? OR pengarang LIKE ? OR penerbit LIKE ? OR id_buku LIKE ?)"
        pola = f"%{cari.strip()}%"
        params += [pola, pola, pola, pola]
    if jenis and jenis != "Semua":
        sql += " AND jenis_buku = ?"
        params.append(jenis)
    sql += " ORDER BY id_buku"
    return _rows(sql, tuple(params))


def get_buku(actor_id: int, id_buku: str, include_archived: bool = False) -> dict | None:
    require_permission(actor_id, "manage_books" if include_archived else "view_catalog")
    sql = "SELECT * FROM buku WHERE id_buku = ?"
    params: tuple = (id_buku,)
    if not include_archived:
        sql += " AND archived_at IS NULL"
    data = _rows(sql, params)
    return data[0] if data else None


def add_buku(actor_id: int, judul: str, pengarang: str, penerbit: str, tahun: int, jenis: str,
             stok: int, harga_pengganti: int = HARGA_PENGGANTI_DEFAULT) -> str:
    actor = require_permission(actor_id, "manage_books")
    judul = judul.strip()
    if not judul:
        raise ValueError("Judul buku wajib diisi.")
    if stok < 1:
        raise ValueError("Jumlah eksemplar minimal 1.")
    if harga_pengganti < 1:
        raise ValueError("Nilai pengganti buku harus lebih dari Rp0.")
    with closing(get_conn()) as conn, conn:
        new_id = _next_id("B", "buku", "id_buku")
        conn.execute(
            """INSERT INTO buku
               (id_buku, judul_buku, pengarang, penerbit, tahun_terbit, jenis_buku,
                harga_pengganti, stok_total, stok_tersedia)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (new_id, judul, pengarang.strip(), penerbit.strip(), tahun, jenis,
             harga_pengganti, stok, stok),
        )
        _audit(conn, "add_book", "allowed", actor, "book", new_id)
        return new_id


def update_buku(actor_id: int, id_buku: str, judul: str, pengarang: str, penerbit: str,
                tahun: int, jenis: str, stok_total: int,
                harga_pengganti: int = HARGA_PENGGANTI_DEFAULT) -> None:
    actor = require_permission(actor_id, "manage_books")
    judul = judul.strip()
    if not judul:
        raise ValueError("Judul buku wajib diisi.")
    if harga_pengganti < 1:
        raise ValueError("Nilai pengganti buku harus lebih dari Rp0.")
    with closing(get_conn()) as conn, conn:
        row = conn.execute(
            "SELECT * FROM buku WHERE id_buku = ? AND archived_at IS NULL", (id_buku,)
        ).fetchone()
        if row is None:
            raise ValueError("Buku tidak ditemukan.")
        dipinjam = row["stok_total"] - row["stok_tersedia"]
        if stok_total < dipinjam:
            raise ValueError(
                f"Stok total tidak boleh kurang dari {dipinjam} eksemplar yang sedang dipinjam."
            )
        stok_tersedia = stok_total - dipinjam
        conn.execute(
            """UPDATE buku SET judul_buku = ?, pengarang = ?, penerbit = ?,
                    tahun_terbit = ?, jenis_buku = ?, stok_total = ?, stok_tersedia = ?,
                    harga_pengganti = ?
               WHERE id_buku = ?""",
            (judul, pengarang.strip(), penerbit.strip(), tahun, jenis,
                 stok_total, stok_tersedia, harga_pengganti, id_buku),
        )
        _audit(conn, "update_book", "allowed", actor, "book", id_buku)


def archive_buku(actor_id: int, id_buku: str) -> None:
    actor = require_permission(actor_id, "archive_books")
    with closing(get_conn()) as conn, conn:
        result = conn.execute(
            "UPDATE buku SET archived_at = ? WHERE id_buku = ? AND archived_at IS NULL",
            (datetime.now(timezone.utc).isoformat(), id_buku),
        )
        if not result.rowcount:
            _audit(conn, "archive_book", "denied", actor, "book", id_buku, "book_not_found_or_archived")
            conn.commit()
            raise ValueError("Buku tidak ditemukan atau sudah diarsipkan.")
        _audit(conn, "archive_book", "allowed", actor, "book", id_buku)


def restore_buku(actor_id: int, id_buku: str) -> None:
    actor = require_permission(actor_id, "manage_books")
    with closing(get_conn()) as conn, conn:
        result = conn.execute(
            "UPDATE buku SET archived_at = NULL WHERE id_buku = ? AND archived_at IS NOT NULL",
            (id_buku,),
        )
        if not result.rowcount:
            _audit(conn, "restore_book", "denied", actor, "book", id_buku,
                   "book_not_found_or_active")
            conn.commit()
            raise ValueError("Buku tidak ditemukan atau masih aktif.")
        _audit(conn, "restore_book", "allowed", actor, "book", id_buku)


def delete_buku(actor_id: int, id_buku: str) -> None:
    archive_buku(actor_id, id_buku)


# ---------------------------------------------------------------------------
# Anggota
# ---------------------------------------------------------------------------
def list_anggota(actor_id: int, cari: str = "", hanya_aktif: bool = False) -> list[dict]:
    require_permission(actor_id, "view_members")
    sql = "SELECT * FROM anggota WHERE 1=1"
    params: list = []
    if cari.strip():
        sql += " AND (nama_lengkap LIKE ? OR nim LIKE ? OR id_anggota LIKE ?)"
        pola = f"%{cari.strip()}%"
        params += [pola, pola, pola]
    if hanya_aktif:
        sql += " AND status_aktif = 1"
    sql += " ORDER BY id_anggota"
    return _rows(sql, tuple(params))


def get_anggota(actor_id: int, id_anggota: str) -> dict | None:
    require_permission(actor_id, "view_members")
    data = _rows("SELECT * FROM anggota WHERE id_anggota = ?", (id_anggota,))
    return data[0] if data else None


def get_own_member(actor_id: int) -> dict:
    user = require_permission(actor_id, "view_own_member")
    return _get_member_by_id(user["member_id"])


def _get_member_by_id(id_anggota: str) -> dict:
    data = _rows("SELECT * FROM anggota WHERE id_anggota = ?", (id_anggota,))
    if not data:
        raise ValueError("Data anggota tidak ditemukan.")
    return data[0]


def add_anggota(actor_id: int, nim: str, nama: str, telepon: str, email: str,
                prodi: str, aktif: bool) -> str:
    actor = require_permission(actor_id, "manage_members")
    nim = nim.strip()
    nama = nama.strip()
    if not nim:
        raise ValueError("NIM wajib diisi.")
    if not nama:
        raise ValueError("Nama lengkap wajib diisi.")
    with closing(get_conn()) as conn, conn:
        if conn.execute("SELECT 1 FROM anggota WHERE nim = ?", (nim,)).fetchone():
            raise ValueError(f"NIM {nim} sudah terdaftar.")
        new_id = _next_id("A", "anggota", "id_anggota")
        conn.execute(
            """INSERT INTO anggota
               (id_anggota, nim, nama_lengkap, nomor_telepon, email, program_studi, status_aktif)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (new_id, nim, nama, telepon.strip(), email.strip(), prodi, 1 if aktif else 0),
        )
        _audit(conn, "add_member", "allowed", actor, "member", new_id)
        return new_id


def update_anggota(actor_id: int, id_anggota: str, nim: str, nama: str, telepon: str,
                   email: str, prodi: str, aktif: bool) -> None:
    actor = require_permission(actor_id, "manage_members")
    nim = nim.strip()
    nama = nama.strip()
    if not nim:
        raise ValueError("NIM wajib diisi.")
    if not nama:
        raise ValueError("Nama lengkap wajib diisi.")
    with closing(get_conn()) as conn, conn:
        duplikat = conn.execute(
            "SELECT 1 FROM anggota WHERE nim = ? AND id_anggota <> ?", (nim, id_anggota)
        ).fetchone()
        if duplikat:
            raise ValueError(f"NIM {nim} sudah digunakan anggota lain.")
        conn.execute(
            """UPDATE anggota SET nim = ?, nama_lengkap = ?, nomor_telepon = ?,
               email = ?, program_studi = ?, status_aktif = ?
               WHERE id_anggota = ?""",
            (nim, nama, telepon.strip(), email.strip(), prodi, 1 if aktif else 0, id_anggota),
        )
        _audit(conn, "update_member", "allowed", actor, "member", id_anggota)


def delete_anggota(actor_id: int, id_anggota: str) -> None:
    actor = require_permission(actor_id, "manage_members")
    with closing(get_conn()) as conn, conn:
        result = conn.execute(
            "UPDATE anggota SET status_aktif = 0 WHERE id_anggota = ?", (id_anggota,)
        )
        if not result.rowcount:
            _audit(conn, "deactivate_member", "denied", actor, "member", id_anggota, "member_not_found")
            conn.commit()
            raise ValueError("Anggota tidak ditemukan.")
        _audit(conn, "deactivate_member", "allowed", actor, "member", id_anggota)


def submit_loan_request(actor_id: int, member_id: str, book_ids: list[str],
                        request_note: str = "") -> int:
    actor = require_permission(actor_id, "submit_loan_request")
    normalized_ids = [str(book_id) for book_id in book_ids]
    if not normalized_ids or len(set(normalized_ids)) != len(normalized_ids):
        raise ValueError("Pilih minimal satu buku dan jangan pilih judul yang sama lebih dari sekali.")
    if actor["role"] == "student" and actor["member_id"] != member_id:
        with closing(get_conn()) as conn, conn:
            _audit(conn, "submit_loan_request", "denied", actor, "member", member_id,
                   "member_scope_violation")
            conn.commit()
        raise PermissionDenied("Mahasiswa hanya dapat mengajukan peminjaman untuk dirinya sendiri.")

    with closing(get_conn()) as conn, conn:
        member = conn.execute(
            "SELECT * FROM anggota WHERE id_anggota = ?", (member_id,)
        ).fetchone()
        if member is None or not member["status_aktif"]:
            _audit(conn, "submit_loan_request", "denied", actor, "member", member_id,
                   "member_missing_or_inactive")
            conn.commit()
            raise ValueError("Anggota tidak ditemukan atau berstatus nonaktif.")
        if len(normalized_ids) + conn.execute(
            """SELECT COUNT(*) FROM peminjaman
               WHERE id_anggota = ? AND status IN ('Dipinjam', 'Terlambat')""",
            (member_id,),
        ).fetchone()[0] > 2 and len(normalized_ids) < 3:
            is_special = True
        else:
            is_special = len(normalized_ids) + conn.execute(
                """SELECT COUNT(*) FROM peminjaman
                   WHERE id_anggota = ? AND status IN ('Dipinjam', 'Terlambat')""",
                (member_id,),
            ).fetchone()[0] > MAKS_PINJAM

        active_count = conn.execute(
            """SELECT COUNT(*) FROM peminjaman
               WHERE id_anggota = ? AND status IN ('Dipinjam', 'Terlambat')""",
            (member_id,),
        ).fetchone()[0]
        for book_id in normalized_ids:
            book = conn.execute(
                "SELECT * FROM buku WHERE id_buku = ? AND archived_at IS NULL", (book_id,)
            ).fetchone()
            if book is None or book["stok_tersedia"] <= 0:
                _audit(conn, "submit_loan_request", "denied", actor, "book", book_id,
                       "book_missing_archived_or_unavailable")
                conn.commit()
                raise ValueError(f"Buku {book_id} tidak tersedia untuk dipinjam.")
            if conn.execute(
                """SELECT 1 FROM peminjaman WHERE id_anggota = ? AND id_buku = ?
                   AND status IN ('Dipinjam', 'Terlambat')""",
                (member_id, book_id),
            ).fetchone():
                raise ValueError("Anggota masih meminjam salah satu buku yang dipilih.")

        now = datetime.now(timezone.utc).isoformat()
        status = "pending_head" if is_special else "pending_staff"
        cursor = conn.execute(
            """INSERT INTO loan_requests
                    (member_id, submitted_by, is_special, status, request_note, requested_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (member_id, actor_id, 1 if is_special else 0, status, request_note.strip(), now, now),
        )
        request_id = int(cursor.lastrowid)
        conn.executemany(
            "INSERT INTO loan_request_items (request_id, book_id) VALUES (?, ?)",
            [(request_id, book_id) for book_id in normalized_ids],
        )
        _audit(conn, "submit_loan_request", "allowed", actor, "loan_request",
               str(request_id), f"book_count={len(normalized_ids)};special={int(is_special)}")
        return request_id


def list_loan_requests(actor_id: int) -> list[dict]:
    user = _get_user_by_id(actor_id)
    if user is None:
        require_permission(actor_id, "view_loan_requests")
    permission = {
        "student": "view_own_requests",
        "staff": "view_loan_requests",
        "head": "approve_special_request",
    }.get(user["role"])
    if permission is None:
        require_permission(actor_id, "view_loan_requests")
    user = require_permission(actor_id, permission)
    sql = """SELECT r.*, a.nama_lengkap, a.nim, u.username AS pemohon,
                    GROUP_CONCAT(b.judul_buku, ', ') AS buku
             FROM loan_requests r
             JOIN anggota a ON a.id_anggota = r.member_id
             JOIN users u ON u.id_user = r.submitted_by
             JOIN loan_request_items i ON i.request_id = r.id_request
             JOIN buku b ON b.id_buku = i.book_id
             WHERE 1=1"""
    params: list = []
    if user["role"] == "student":
        sql += " AND r.member_id = ?"
        params.append(user["member_id"])
    elif user["role"] == "head":
        sql += " AND r.is_special = 1"
    sql += " GROUP BY r.id_request ORDER BY r.requested_at DESC"
    return _rows(sql, tuple(params))


def decide_special_request(actor_id: int, request_id: int, approve: bool,
                           decision_note: str = "") -> None:
    actor = require_permission(actor_id, "approve_special_request")
    with closing(get_conn()) as conn, conn:
        request = conn.execute(
            "SELECT * FROM loan_requests WHERE id_request = ?", (request_id,)
        ).fetchone()
        if request is None or not request["is_special"] or request["status"] != "pending_head":
            _audit(conn, "decide_special_request", "denied", actor, "loan_request",
                   str(request_id), "request_not_pending_special")
            conn.commit()
            raise ValueError("Permohonan khusus tidak ditemukan atau sudah diputuskan.")
        status = "approved" if approve else "rejected"
        conn.execute(
            """UPDATE loan_requests SET status = ?, decision_by = ?, decision_note = ?, updated_at = ?
               WHERE id_request = ?""",
            (status, actor_id, decision_note.strip(), datetime.now(timezone.utc).isoformat(), request_id),
        )
        _audit(conn, "decide_special_request", "allowed", actor, "loan_request",
               str(request_id), f"decision={status}")


def process_loan_request(actor_id: int, request_id: int, tanggal_pinjam: date,
                         kondisi_pinjam: str = "Baik") -> list[int]:
    actor = require_permission(actor_id, "process_loan")
    if tanggal_pinjam > date.today():
        raise ValueError("Tanggal pinjam tidak boleh melebihi hari ini.")
    with closing(get_conn()) as conn, conn:
        request = conn.execute(
            "SELECT * FROM loan_requests WHERE id_request = ?", (request_id,)
        ).fetchone()
        if request is None or request["status"] not in ("pending_staff", "approved"):
            _audit(conn, "process_loan_request", "denied", actor, "loan_request",
                   str(request_id), "request_missing_or_not_approved")
            conn.commit()
            raise ValueError("Permohonan belum disetujui atau sudah diproses.")
        member = conn.execute(
            "SELECT * FROM anggota WHERE id_anggota = ?", (request["member_id"],)
        ).fetchone()
        if member is None or not member["status_aktif"]:
            raise ValueError("Anggota tidak aktif atau tidak ditemukan.")
        items = conn.execute(
            """SELECT b.* FROM loan_request_items i JOIN buku b ON b.id_buku = i.book_id
               WHERE i.request_id = ? ORDER BY i.id_item""",
            (request_id,),
        ).fetchall()
        active_count = conn.execute(
            """SELECT COUNT(*) FROM peminjaman
               WHERE id_anggota = ? AND status IN ('Dipinjam', 'Terlambat')""",
            (request["member_id"],),
        ).fetchone()[0]
        if active_count + len(items) > MAKS_PINJAM and request["status"] != "approved":
            raise ValueError("Permohonan di atas 2 buku wajib disetujui Kepala Perpustakaan terlebih dahulu.")
        if not request["is_special"] and active_count + len(items) > MAKS_PINJAM:
            raise ValueError("Batas normal 2 buku terlampaui; ajukan permohonan khusus.")

        created_ids = []
        due_date = tanggal_pinjam + timedelta(days=MASA_PINJAM)
        for book in items:
            if book["archived_at"] is not None or book["stok_tersedia"] <= 0:
                raise ValueError(f"Buku {book['judul_buku']} tidak lagi tersedia.")
            if conn.execute(
                """SELECT 1 FROM peminjaman WHERE id_anggota = ? AND id_buku = ?
                   AND status IN ('Dipinjam', 'Terlambat')""",
                (request["member_id"], book["id_buku"]),
            ).fetchone():
                raise ValueError(f"Anggota masih meminjam buku {book['judul_buku']}.")
            cursor = conn.execute(
                """INSERT INTO peminjaman
                   (id_anggota, id_buku, harga_pengganti, tanggal_pinjam,
                    tanggal_wajib_kembali, kondisi_pinjam, status, izin_khusus, catatan)
                   VALUES (?, ?, ?, ?, ?, ?, 'Dipinjam', ?, ?)""",
                (
                    request["member_id"], book["id_buku"], book["harga_pengganti"],
                    tanggal_pinjam.isoformat(), due_date.isoformat(), kondisi_pinjam,
                    request["is_special"], " | ".join(
                        note for note in (request["request_note"], request["decision_note"]) if note
                    ),
                ),
            )
            conn.execute(
                "UPDATE buku SET stok_tersedia = stok_tersedia - 1 WHERE id_buku = ?",
                (book["id_buku"],),
            )
            created_ids.append(int(cursor.lastrowid))
        conn.execute(
            "UPDATE loan_requests SET status = 'fulfilled', updated_at = ? WHERE id_request = ?",
            (datetime.now(timezone.utc).isoformat(), request_id),
        )
        _audit(conn, "process_loan_request", "allowed", actor, "loan_request",
               str(request_id), f"transaction_count={len(created_ids)}")
        return created_ids


# ---------------------------------------------------------------------------
# Peminjaman
# ---------------------------------------------------------------------------
def _report_actor(actor_id: int) -> dict:
    user = _get_user_by_id(actor_id)
    if user is None:
        require_permission(actor_id, "view_reports")
    permission = "view_own_reports" if user["role"] == "student" else "view_reports"
    return require_permission(actor_id, permission)


def hitung_pinjaman_aktif(actor_id: int, id_anggota: str) -> int:
    user = _get_user_by_id(actor_id)
    if user is None:
        require_permission(actor_id, "view_loans")
    permission = "view_own_loans" if user["role"] == "student" else "view_loans"
    user = require_permission(actor_id, permission)
    if user["role"] == "student" and user["member_id"] != id_anggota:
        with closing(get_conn()) as conn, conn:
            _audit(conn, "view_own_loans", "denied", user, "member", id_anggota,
                   "member_scope_violation")
            conn.commit()
        raise PermissionDenied("Mahasiswa hanya dapat melihat pinjamannya sendiri.")
    with closing(get_conn()) as conn:
        return conn.execute(
            """SELECT COUNT(*) AS n FROM peminjaman
               WHERE id_anggota = ? AND status IN ('Dipinjam', 'Terlambat')""",
            (id_anggota,),
        ).fetchone()["n"]


def create_loan(actor_id: int, id_anggota: str, id_buku: str, tanggal_pinjam: date,
                kondisi_pinjam: str = "Baik", izin_khusus: bool = False,
                catatan: str = "") -> int:
    actor = require_permission(actor_id, "process_loan")
    if tanggal_pinjam > date.today():
        raise ValueError("Tanggal pinjam tidak boleh melebihi hari ini.")

    with closing(get_conn()) as conn, conn:
        anggota = conn.execute(
            "SELECT * FROM anggota WHERE id_anggota = ?", (id_anggota,)
        ).fetchone()
        if anggota is None:
            raise ValueError("Anggota tidak ditemukan.")
        if not anggota["status_aktif"]:
            raise ValueError(
                f"{anggota['nama_lengkap']} berstatus TIDAK AKTIF sehingga tidak dapat meminjam buku."
            )

        buku = conn.execute(
            "SELECT * FROM buku WHERE id_buku = ? AND archived_at IS NULL", (id_buku,)
        ).fetchone()
        if buku is None:
            raise ValueError("Buku tidak ditemukan.")
        if buku["stok_tersedia"] <= 0:
            raise ValueError(f"Stok buku \"{buku['judul_buku']}\" sedang habis.")

        aktif = conn.execute(
            """SELECT COUNT(*) AS n FROM peminjaman
               WHERE id_anggota = ? AND status IN ('Dipinjam', 'Terlambat')""",
            (id_anggota,),
        ).fetchone()["n"]
        if izin_khusus:
            _audit(conn, "process_loan", "denied", actor, "member", id_anggota,
                   "special_loans_require_head_approval")
            conn.commit()
            raise PermissionDenied("Peminjaman khusus harus melalui persetujuan Kepala Perpustakaan.")
        if aktif >= MAKS_PINJAM:
            raise ValueError(
                f"{anggota['nama_lengkap']} sudah meminjam {aktif} buku. "
                f"Batas normal adalah {MAKS_PINJAM} buku; peminjaman tambahan "
                "memerlukan izin khusus Kepala Perpustakaan."
            )

        dobel = conn.execute(
            """SELECT 1 FROM peminjaman
               WHERE id_anggota = ? AND id_buku = ? AND status IN ('Dipinjam', 'Terlambat')""",
            (id_anggota, id_buku),
        ).fetchone()
        if dobel:
            raise ValueError("Buku yang sama masih dipinjam oleh anggota ini dan belum dikembalikan.")

        tgl_wajib = tanggal_pinjam + timedelta(days=MASA_PINJAM)
        cur = conn.execute(
            """INSERT INTO peminjaman
               (id_anggota, id_buku, harga_pengganti, tanggal_pinjam, tanggal_wajib_kembali,
                kondisi_pinjam, status, izin_khusus, catatan)
               VALUES (?, ?, ?, ?, ?, ?, 'Dipinjam', ?, ?)""",
            (
                id_anggota, id_buku, buku["harga_pengganti"], tanggal_pinjam.isoformat(),
                tgl_wajib.isoformat(),
                kondisi_pinjam, 0, catatan.strip(),
            ),
        )
        conn.execute(
            "UPDATE buku SET stok_tersedia = stok_tersedia - 1 WHERE id_buku = ?",
            (id_buku,),
        )
        _audit(conn, "process_loan", "allowed", actor, "book", id_buku)
        return int(cur.lastrowid)


def list_peminjaman(actor_id: int, status: str = "Semua", cari: str = "") -> list[dict]:
    user = _report_actor(actor_id)
    sql = """
        SELECT p.*, a.nama_lengkap, a.nim, b.judul_buku, b.pengarang
        FROM peminjaman p
        JOIN anggota a ON a.id_anggota = p.id_anggota
        JOIN buku b ON b.id_buku = p.id_buku
        WHERE 1=1
    """
    params: list = []
    if user["role"] == "student":
        sql += " AND p.id_anggota = ?"
        params.append(user["member_id"])
    if status and status != "Semua":
        sql += " AND p.status = ?"
        params.append(status)
    if cari.strip():
        sql += " AND (a.nama_lengkap LIKE ? OR a.nim LIKE ? OR b.judul_buku LIKE ? OR p.id_peminjaman LIKE ?)"
        pola = f"%{cari.strip()}%"
        params += [pola, pola, pola, pola]
    sql += " ORDER BY p.id_peminjaman DESC"
    return _rows(sql, tuple(params))


def get_peminjaman(actor_id: int, id_peminjaman: int) -> dict | None:
    user = _report_actor(actor_id)
    scope_sql = " AND p.id_anggota = ?" if user["role"] == "student" else ""
    params: tuple = (id_peminjaman, user["member_id"]) if scope_sql else (id_peminjaman,)
    data = _rows(
        """SELECT p.*, a.nama_lengkap, a.nim, b.judul_buku, b.pengarang
           FROM peminjaman p
           JOIN anggota a ON a.id_anggota = p.id_anggota
           JOIN buku b ON b.id_buku = p.id_buku
           WHERE p.id_peminjaman = ?""" + scope_sql,
        params,
    )
    return data[0] if data else None


def list_peminjaman_aktif(actor_id: int) -> list[dict]:
    user = _report_actor(actor_id)
    scope_sql = " AND p.id_anggota = ?" if user["role"] == "student" else ""
    params = (user["member_id"],) if scope_sql else ()
    return _rows(
        """SELECT p.*, a.nama_lengkap, a.nim, b.judul_buku
           FROM peminjaman p
           JOIN anggota a ON a.id_anggota = p.id_anggota
           JOIN buku b ON b.id_buku = p.id_buku
              WHERE p.status IN ('Dipinjam', 'Terlambat')""" + scope_sql +
          " ORDER BY p.tanggal_wajib_kembali",
          params,
    )


def late_days(tanggal_wajib: str, tanggal_kembali: date | None = None) -> int:
    kembali = tanggal_kembali or date.today()
    return max(0, (kembali - date.fromisoformat(tanggal_wajib)).days)


def estimasi_denda(row: dict) -> int:
    if row["status"] in ("Dipinjam", "Terlambat"):
        return late_days(row["tanggal_wajib_kembali"]) * DENDA_PER_HARI
    return int(row.get("denda_keterlambatan") or 0)


def preview_return_fine(actor_id: int, id_peminjaman: int, tanggal_kembali: date,
                        kondisi_kembali: str, pengganti_diterima: bool = False) -> dict:
    require_permission(actor_id, "verify_fine")
    if pengganti_diterima:
        require_permission(actor_id, "accept_replacement")
    with closing(get_conn()) as conn:
        loan = conn.execute(
            "SELECT * FROM peminjaman WHERE id_peminjaman = ?", (id_peminjaman,)
        ).fetchone()
    if loan is None:
        raise ValueError("Data peminjaman tidak ditemukan.")
    if kondisi_kembali not in BOBOT_KONDISI:
        raise ValueError("Kondisi buku tidak valid.")
    hari_telat = max(
        0, (tanggal_kembali - date.fromisoformat(loan["tanggal_wajib_kembali"])).days
    )
    fine_damage = 0 if pengganti_diterima else _hitung_denda_kondisi(
        loan["harga_pengganti"], kondisi_kembali
    )
    if BOBOT_KONDISI[kondisi_kembali] <= BOBOT_KONDISI[loan["kondisi_pinjam"]] and kondisi_kembali != "Hilang":
        fine_damage = 0
    return {
        "hari_terlambat": hari_telat,
        "denda_keterlambatan": hari_telat * DENDA_PER_HARI,
        "denda_kerusakan": fine_damage,
        "total": hari_telat * DENDA_PER_HARI + fine_damage,
        "harga_pengganti": int(loan["harga_pengganti"]),
    }


def return_loan(actor_id: int, id_peminjaman: int, tanggal_kembali: date, kondisi_kembali: str,
                catatan: str = "", pengganti_diterima: bool = False) -> dict:
    actor = require_permission(actor_id, "return_loan")
    require_permission(actor_id, "verify_fine")
    if pengganti_diterima:
        require_permission(actor_id, "accept_replacement")
    with closing(get_conn()) as conn, conn:
        loan = conn.execute(
            "SELECT * FROM peminjaman WHERE id_peminjaman = ?", (id_peminjaman,)
        ).fetchone()
        if loan is None:
            raise ValueError("Data peminjaman tidak ditemukan.")
        if loan["status"] not in ("Dipinjam", "Terlambat"):
            raise ValueError("Peminjaman ini sudah diselesaikan sebelumnya.")

        tgl_pinjam = date.fromisoformat(loan["tanggal_pinjam"])
        if tanggal_kembali < tgl_pinjam:
            raise ValueError("Tanggal kembali tidak boleh sebelum tanggal pinjam.")
        if tanggal_kembali > date.today():
            raise ValueError("Tanggal kembali tidak boleh melebihi hari ini.")
        if pengganti_diterima and kondisi_kembali != "Hilang":
            raise ValueError("Buku pengganti hanya dapat dicatat untuk buku yang hilang.")

        hari_terlambat = max(
            0, (tanggal_kembali - date.fromisoformat(loan["tanggal_wajib_kembali"])).days
        )
        denda_telat = hari_terlambat * DENDA_PER_HARI

        denda_rusak = 0
        if pengganti_diterima:
            denda_rusak = 0
        elif BOBOT_KONDISI[kondisi_kembali] > BOBOT_KONDISI[loan["kondisi_pinjam"]]:
            denda_rusak = _hitung_denda_kondisi(loan["harga_pengganti"], kondisi_kembali)
        elif kondisi_kembali == "Hilang":
            denda_rusak = _hitung_denda_kondisi(loan["harga_pengganti"], kondisi_kembali)
        total = denda_telat + denda_rusak
        status_baru = "Hilang" if kondisi_kembali == "Hilang" and not pengganti_diterima else "Kembali"

        gabungan_catatan = loan["catatan"] or ""
        if catatan.strip():
            gabungan_catatan = (gabungan_catatan + " | " if gabungan_catatan else "") + catatan.strip()
        if pengganti_diterima:
            keterangan = "Edisi setara diterima dan disetujui petugas sebagai pengganti buku hilang"
            gabungan_catatan = (gabungan_catatan + " | " if gabungan_catatan else "") + keterangan

        conn.execute(
            """UPDATE peminjaman
               SET tanggal_realisasi_kembali = ?, kondisi_kembali = ?,
                   denda_keterlambatan = ?, denda_kerusakan = ?, denda_akumulasi = ?,
                   pengganti_diterima = ?, status = ?, catatan = ?
               WHERE id_peminjaman = ?""",
            (
                tanggal_kembali.isoformat(), kondisi_kembali, denda_telat, denda_rusak,
                total, 1 if pengganti_diterima else 0, status_baru, gabungan_catatan,
                id_peminjaman,
            ),
        )

        if kondisi_kembali == "Hilang" and not pengganti_diterima:
            # Koleksi hilang: total eksemplar berkurang, stok tersedia tidak bertambah.
            conn.execute(
                """UPDATE buku SET stok_total = MAX(stok_total - 1, 0),
                   stok_tersedia = MIN(stok_tersedia, MAX(stok_total - 1, 0))
                   WHERE id_buku = ?""",
                (loan["id_buku"],),
            )
        else:
            conn.execute(
                """UPDATE buku SET stok_tersedia = MIN(stok_tersedia + 1, stok_total)
                   WHERE id_buku = ?""",
                (loan["id_buku"],),
            )

        _audit(conn, "return_loan", "allowed", actor, "loan", str(id_peminjaman),
               f"status={status_baru};replacement={int(pengganti_diterima)}")

        return {
            "hari_terlambat": hari_terlambat,
            "denda_keterlambatan": denda_telat,
            "denda_kerusakan": denda_rusak,
            "total": total,
            "status": status_baru,
            "pengganti_diterima": pengganti_diterima,
        }


def statistik(actor_id: int) -> dict:
    actor = require_permission(actor_id, "view_dashboard")
    member_filter = " WHERE id_anggota = ?"
    member_params = (actor["member_id"],)
    loan_where = member_filter if actor["role"] == "student" else ""
    loan_params = member_params if actor["role"] == "student" else ()
    with closing(get_conn()) as conn:
        def scalar(sql: str, params: tuple = ()):
            return conn.execute(sql, params).fetchone()[0]

        total_judul = scalar("SELECT COUNT(*) FROM buku") or 0
        total_eksemplar = scalar("SELECT COALESCE(SUM(stok_total), 0) FROM buku") or 0
        stok_tersedia = scalar("SELECT COALESCE(SUM(stok_tersedia), 0) FROM buku") or 0
        anggota_aktif = scalar("SELECT COUNT(*) FROM anggota WHERE status_aktif = 1") or 0
        dipinjam = scalar(
            "SELECT COUNT(*) FROM peminjaman" + loan_where +
            (" AND " if loan_where else " WHERE ") + "status IN ('Dipinjam', 'Terlambat')",
            loan_params,
        ) or 0
        terlambat = scalar(
            "SELECT COUNT(*) FROM peminjaman" + loan_where +
            (" AND " if loan_where else " WHERE ") + "status = 'Terlambat'",
            loan_params,
        ) or 0
        denda_terkumpul = scalar(
            "SELECT COALESCE(SUM(denda_akumulasi), 0) FROM peminjaman" + loan_where +
            (" AND " if loan_where else " WHERE ") + "status IN ('Kembali', 'Hilang')",
            loan_params,
        ) or 0
        total_transaksi = scalar("SELECT COUNT(*) FROM peminjaman" + loan_where, loan_params) or 0

    estimasi = sum(estimasi_denda(l) for l in list_peminjaman_aktif(actor_id))
    return {
        "total_judul": total_judul,
        "total_eksemplar": total_eksemplar,
        "stok_tersedia": stok_tersedia,
        "anggota_aktif": anggota_aktif,
        "dipinjam": dipinjam,
        "terlambat": terlambat,
        "denda_terkumpul": int(denda_terkumpul),
        "estimasi_denda_aktif": int(estimasi),
        "total_transaksi": total_transaksi,
    }
