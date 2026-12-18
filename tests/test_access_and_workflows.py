from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import database as db


def test_passwords_are_hashed_and_all_roles_can_login(app_context):
    users = app_context["users"]
    assert {user["role"] for user in users.values()} == {"student", "staff", "head"}
    with db.get_conn() as conn:
        stored = conn.execute("SELECT password_hash FROM users WHERE username = 'member-test'").fetchone()[0]
    assert stored.startswith("pbkdf2_sha256$")
    assert "Student-Test!2026" not in stored
    assert db.authenticate_user("member-test", "wrong-password") is None
    with db.get_conn() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action = 'login' AND outcome = 'denied'"
        ).fetchone()[0] == 1


@pytest.mark.parametrize("role", ["student", "head"])
def test_only_staff_can_change_password(app_context, role):
    user = app_context["users"][role]
    with pytest.raises(db.PermissionDenied):
        db.change_password(user["id_user"], user["id_user"], "New-Password!2026")
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT outcome FROM audit_log WHERE action = 'change_password' ORDER BY id_audit DESC LIMIT 1"
        ).fetchone()
    assert row["outcome"] == "denied"


def test_unknown_user_access_attempt_is_audited(app_context):
    with pytest.raises(db.PermissionDenied):
        db.require_permission(999_999, "view_dashboard")
    with db.get_conn() as conn:
        row = conn.execute(
            """SELECT target_type, target_id, outcome FROM audit_log
               WHERE action = 'view_dashboard' ORDER BY id_audit DESC LIMIT 1"""
        ).fetchone()
    assert tuple(row) == ("user", "999999", "denied")


def test_staff_password_change_succeeds(app_context):
    staff = app_context["users"]["staff"]
    db.change_password(staff["id_user"], staff["id_user"], "New-Staff-Password!2026")
    assert db.authenticate_user("staff-test", "New-Staff-Password!2026")
    assert db.authenticate_user("staff-test", "Staff-Test!2026") is None


def test_head_permissions_two_through_nine_are_denied_and_audited(app_context):
    head = app_context["users"]["head"]
    attempts = [
        lambda: db.submit_loan_request(head["id_user"], "A001", ["B001"]),
        lambda: db.create_loan(head["id_user"], "A001", "B001", date.today()),
        lambda: db.process_loan_request(head["id_user"], 999, date.today()),
        lambda: db.preview_return_fine(head["id_user"], 1, date.today(), "Hilang"),
        lambda: db.return_loan(head["id_user"], 1, date.today(), "Hilang"),
        lambda: db.require_permission(head["id_user"], "accept_replacement"),
        lambda: db.add_buku(head["id_user"], "Uji", "Penulis", "Penerbit", 2026, "Buku Teks", 1, 100_000),
        lambda: db.update_buku(head["id_user"], "B001", "Uji", "Penulis", "Penerbit", 2026, "Buku Teks", 4, 125_000),
        lambda: db.archive_buku(head["id_user"], "B001"),
        lambda: db.change_password(head["id_user"], head["id_user"], "New-Head-Password!2026"),
    ]
    for attempt in attempts:
        with pytest.raises(db.PermissionDenied):
            attempt()
    with db.get_conn() as conn:
        denied = conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE actor_id = ? AND outcome = 'denied'",
            (head["id_user"],),
        ).fetchone()[0]
    assert denied == len(attempts)


def test_role_scoped_stock_audit_and_reports(app_context):
    student = app_context["users"]["student"]
    staff = app_context["users"]["staff"]
    head = app_context["users"]["head"]
    assert db.list_stock(student["id_user"])
    assert db.list_stock(head["id_user"])
    assert db.list_audit(staff["id_user"])
    assert db.list_audit(head["id_user"])
    with pytest.raises(db.PermissionDenied):
        db.list_audit(student["id_user"])

    db.create_loan(staff["id_user"], "A002", "B009", date.today())
    student_rows = db.list_library_report(student["id_user"])
    assert all(row["id_anggota"] == "A007" for row in student_rows)
    assert db.list_library_report(head["id_user"])


def test_standard_and_special_request_approval_and_staff_fulfillment(app_context):
    student = app_context["users"]["student"]
    staff = app_context["users"]["staff"]
    head = app_context["users"]["head"]

    normal_id = db.submit_loan_request(student["id_user"], "A007", ["B006"])
    normal = next(r for r in db.list_loan_requests(student["id_user"]) if r["id_request"] == normal_id)
    assert normal["status"] == "pending_staff"
    with pytest.raises(db.PermissionDenied):
        db.process_loan_request(head["id_user"], normal_id, date.today())
    normal_loans = db.process_loan_request(staff["id_user"], normal_id, date.today())
    assert len(normal_loans) == 1
    assert db.get_peminjaman(student["id_user"], normal_loans[0])["tanggal_wajib_kembali"] == (
        date.today() + timedelta(days=db.MASA_PINJAM)
    ).isoformat()

    special_id = db.submit_loan_request(
        student["id_user"], "A007", ["B001", "B002", "B003"], "Kebutuhan proyek akademik"
    )
    special = next(r for r in db.list_loan_requests(head["id_user"]) if r["id_request"] == special_id)
    assert special["status"] == "pending_head"
    with pytest.raises(ValueError):
        db.process_loan_request(staff["id_user"], special_id, date.today())
    db.decide_special_request(head["id_user"], special_id, True, "Disetujui")
    special_loans = db.process_loan_request(staff["id_user"], special_id, date.today())
    assert len(special_loans) == 3
    assert all(db.get_peminjaman(staff["id_user"], loan_id)["izin_khusus"] for loan_id in special_loans)


def test_fines_snapshot_and_equivalent_replacement(app_context):
    staff = app_context["users"]["staff"]
    book_id = db.add_buku(staff["id_user"], "Buku Mahal", "Penulis", "Penerbit", 2026,
                          "Buku Teks", 1, 1_200_000)
    loan_id = db.create_loan(staff["id_user"], "A007", book_id, date.today() - timedelta(days=10))
    db.update_buku(staff["id_user"], book_id, "Buku Mahal", "Penulis", "Penerbit", 2026,
                   "Buku Teks", 1, 2_000_000)
    preview = db.preview_return_fine(staff["id_user"], loan_id, date.today(), "Rusak Berat")
    assert preview["denda_kerusakan"] == 600_000
    result = db.return_loan(staff["id_user"], loan_id, date.today(), "Rusak Berat")
    assert result["denda_keterlambatan"] == 3_000
    assert result["denda_kerusakan"] == 600_000

    replacement_loan = db.create_loan(staff["id_user"], "A007", book_id, date.today())
    stock_before = db.get_buku(staff["id_user"], book_id)["stok_total"]
    replacement_result = db.return_loan(
        staff["id_user"], replacement_loan, date.today(), "Hilang", pengganti_diterima=True
    )
    assert replacement_result["denda_kerusakan"] == 0
    assert db.get_buku(staff["id_user"], book_id)["stok_total"] == stock_before
    assert db.get_peminjaman(staff["id_user"], replacement_loan)["pengganti_diterima"] == 1


def test_archive_is_soft_and_preserves_history(app_context):
    staff = app_context["users"]["staff"]
    loan_id = db.create_loan(staff["id_user"], "A007", "B010", date.today())
    db.archive_buku(staff["id_user"], "B010")
    assert all(book["id_buku"] != "B010" for book in db.list_buku(staff["id_user"]))
    assert any(book["id_buku"] == "B010" for book in db.list_buku(staff["id_user"], include_archived=True))
    assert db.get_peminjaman(staff["id_user"], loan_id)["id_buku"] == "B010"
    db.restore_buku(staff["id_user"], "B010")
    assert db.get_buku(staff["id_user"], "B010")["archived_at"] is None


def test_sample_price_migration_preserves_staff_customized_prices(app_context):
    staff = app_context["users"]["staff"]
    with db.get_conn() as conn:
        conn.execute("UPDATE buku SET harga_pengganti = 100000 WHERE id_buku = 'B001'")
        conn.execute("UPDATE buku SET harga_pengganti = 166000 WHERE id_buku = 'B002'")
    db.init_db()
    assert db.get_buku(staff["id_user"], "B001")["harga_pengganti"] == 125_000
    assert db.get_buku(staff["id_user"], "B002")["harga_pengganti"] == 166_000


def test_head_can_reject_special_request_and_staff_cannot_fulfill(app_context):
    student = app_context["users"]["student"]
    staff = app_context["users"]["staff"]
    head = app_context["users"]["head"]
    request_id = db.submit_loan_request(student["id_user"], "A007", ["B001", "B002", "B003"])
    db.decide_special_request(head["id_user"], request_id, False, "Stok terbatas")
    with pytest.raises(ValueError):
        db.process_loan_request(staff["id_user"], request_id, date.today())
    request = next(r for r in db.list_loan_requests(student["id_user"]) if r["id_request"] == request_id)
    assert request["status"] == "rejected"


@pytest.mark.parametrize("role", ["student", "staff", "head"])
def test_app_login_shows_role_dashboard_and_navigation(app_context, role, monkeypatch):
    monkeypatch.setenv("PERPUSTAKAAN_DB", str(app_context["path"]))
    user = app_context["users"][role]
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(app_path, default_timeout=20)
    at.session_state["user_id"] = user["id_user"]
    at.run()
    assert not at.exception, [str(exc.value) for exc in at.exception]
    radio = at.radio(key=f"nav_{role}")
    assert "Koleksi Buku" in radio.options
    assert ("Pengembalian" in radio.options) == (role == "staff")
    assert ("Persetujuan Khusus" in radio.options) == (role == "head")


def test_login_form_authenticates_and_form_resets_after_success(app_context, monkeypatch):
    monkeypatch.setenv("PERPUSTAKAAN_DB", str(app_context["path"]))
    user = app_context["users"]["student"]
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(app_path, default_timeout=20).run()
    assert not at.exception
    assert {widget.label for widget in at.text_input} >= {"Username", "Password"}
    assert not at.selectbox
    at.text_input(key="login_username").set_value("member-test")
    at.text_input(key="login_password").set_value("Student-Test!2026")
    next(button for button in at.button if button.label == "Login").click().run()
    assert at.session_state["user_id"] == user["id_user"]
    at.radio(key="nav_student").set_value("Pengajuan & Pinjaman Saya").run()
    at.multiselect(key="pinjam_buku_0").set_value(["B006"])
    next(button for button in at.button if button.label == "Ajukan Peminjaman").click().run()
    assert not at.exception, [str(exc.value) for exc in at.exception]
    assert at.session_state["_peminjaman_form_version"] == 1
    assert at.multiselect(key="pinjam_buku_1").value == []


def test_invalid_loan_request_retains_form_values(app_context, monkeypatch):
    monkeypatch.setenv("PERPUSTAKAAN_DB", str(app_context["path"]))
    at = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=20).run()
    at.text_input(key="login_username").set_value("member-test")
    at.text_input(key="login_password").set_value("Student-Test!2026")
    next(button for button in at.button if button.label == "Login").click().run()
    at.radio(key="nav_student").set_value("Pengajuan & Pinjaman Saya").run()
    at.text_area(key="pinjam_catatan_0").set_value("Perlu untuk tugas akhir")
    next(button for button in at.button if button.label == "Ajukan Peminjaman").click().run()
    assert not at.exception, [str(exc.value) for exc in at.exception]
    assert "_peminjaman_form_version" not in at.session_state
    assert at.text_area(key="pinjam_catatan_0").value == "Perlu untuk tugas akhir"
    assert at.multiselect(key="pinjam_buku_0").value == []


def test_first_run_setup_requires_token_and_creates_three_roles(tmp_path, monkeypatch):
    database_path = tmp_path / "setup-test.sqlite"
    monkeypatch.setattr(db, "DB_PATH", database_path)
    monkeypatch.setenv("PERPUSTAKAAN_DB", str(database_path))
    monkeypatch.setenv("PERPUSTAKAAN_BOOTSTRAP_TOKEN", "setup-token-for-tests-2026")
    db.init_db()
    at = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=20).run()
    at.text_input(key="setup_token").set_value("setup-token-for-tests-2026")
    at.text_input(key="setup_student_username").set_value("initial-member")
    at.text_input(key="setup_student_password").set_value("Initial-Member!2026")
    at.text_input(key="setup_member_id").set_value("A007")
    at.text_input(key="setup_staff_username").set_value("initial-staff")
    at.text_input(key="setup_staff_password").set_value("Initial-Staff!2026")
    at.text_input(key="setup_head_username").set_value("initial-head")
    at.text_input(key="setup_head_password").set_value("Initial-Head!2026")
    next(button for button in at.button if button.label == "Buat Akun").click().run()
    assert not at.exception, [str(exc.value) for exc in at.exception]
    assert db.user_count() == 3
    assert {db.authenticate_user(name, password)["role"] for name, password in (
        ("initial-member", "Initial-Member!2026"),
        ("initial-staff", "Initial-Staff!2026"),
        ("initial-head", "Initial-Head!2026"),
    )} == {"student", "staff", "head"}


def test_bootstrap_rejects_duplicate_usernames_in_batch_and_allows_retry(empty_database):
    accounts = [
        {"username": "retry-member", "password": "Retry-Member!2026", "role": "student", "member_id": "A007"},
        {"username": "retry-staff", "password": "Retry-Staff!2026", "role": "staff"},
        {"username": "retry-head", "password": "Retry-Head!2026", "role": "head"},
    ]
    accounts[1]["username"] = accounts[0]["username"].upper()
    with pytest.raises(ValueError, match="Username duplikat"):
        db.bootstrap_user_accounts("setup-token-for-tests-2026", "setup-token-for-tests-2026", accounts)
    assert db.user_count() == 0
    accounts[1]["username"] = "retry-staff"
    db.bootstrap_user_accounts("setup-token-for-tests-2026", "setup-token-for-tests-2026", accounts)
    assert db.user_count() == 3


def test_bootstrap_rejects_duplicate_member_ids_in_batch(empty_database):
    accounts = [
        {"username": "retry-member", "password": "Retry-Member!2026", "role": "student", "member_id": "A007"},
        {"username": "retry-staff", "password": "Retry-Staff!2026", "role": "staff"},
        {"username": "retry-head", "password": "Retry-Head!2026", "role": "head"},
    ]
    accounts[1]["member_id"] = accounts[0]["member_id"]
    with pytest.raises(ValueError, match="ID anggota duplikat"):
        db.bootstrap_user_accounts("setup-token-for-tests-2026", "setup-token-for-tests-2026", accounts)
    assert db.user_count() == 0


@pytest.mark.parametrize(
    ("field", "expected"),
    [("username", "Username sudah terdaftar"), ("member_id", "ID anggota sudah memiliki akun")],
)
def test_bootstrap_rejects_values_already_in_users(app_context, field, expected):
    duplicate = [dict(account) for account in app_context["accounts"]]
    duplicate[0]["username"] = "member-test" if field == "username" else "new-member"
    duplicate[0]["member_id"] = "A007"
    with pytest.raises(ValueError, match=expected):
        db.bootstrap_user_accounts(
            "setup-token-for-tests-2026", "setup-token-for-tests-2026", duplicate
        )
    assert db.user_count() == 3


def test_bootstrap_rolls_back_constraint_failure_and_can_be_retried(tmp_path, monkeypatch):
    database_path = tmp_path / "bootstrap-rollback.sqlite"
    monkeypatch.setattr(db, "DB_PATH", database_path)
    db.init_db()
    accounts = [
        {"username": "retry-member", "password": "Retry-Member!2026",
         "role": "student", "member_id": "A007"},
        {"username": "retry-staff", "password": "Retry-Staff!2026", "role": "staff"},
        {"username": "retry-head", "password": "Retry-Head!2026", "role": "head"},
    ]
    with db.get_conn() as conn:
        conn.execute(
            """CREATE TRIGGER reject_head_insert BEFORE INSERT ON users
               WHEN NEW.role = 'head' BEGIN SELECT RAISE(ABORT, 'forced test failure'); END"""
        )
    with pytest.raises(ValueError, match="Akun tidak dapat dibuat"):
        db.bootstrap_user_accounts("setup-token-for-tests-2026", "setup-token-for-tests-2026", accounts)
    assert db.user_count() == 0
    with db.get_conn() as conn:
        conn.execute("DROP TRIGGER reject_head_insert")
    db.bootstrap_user_accounts("setup-token-for-tests-2026", "setup-token-for-tests-2026", accounts)
    assert db.user_count() == 3


def test_setup_ui_shows_friendly_duplicate_message_without_traceback(empty_database, monkeypatch):
    monkeypatch.setenv("PERPUSTAKAAN_BOOTSTRAP_TOKEN", "setup-token-for-tests-2026")
    at = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=20).run()
    at.text_input(key="setup_token").set_value("setup-token-for-tests-2026")
    at.text_input(key="setup_student_username").set_value("duplicate-user")
    at.text_input(key="setup_student_password").set_value("Student-Password!2026")
    at.text_input(key="setup_member_id").set_value("A007")
    at.text_input(key="setup_staff_username").set_value("duplicate-user")
    at.text_input(key="setup_staff_password").set_value("Staff-Password!2026")
    at.text_input(key="setup_head_username").set_value("head-user")
    at.text_input(key="setup_head_password").set_value("Head-Password!2026")
    next(button for button in at.button if button.label == "Buat Akun").click().run()
    assert not at.exception, [str(exc.value) for exc in at.exception]
    assert any("Username duplikat" in error.value for error in at.error)
    assert db.user_count() == 0