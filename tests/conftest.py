from __future__ import annotations

import pytest

import database as db


@pytest.fixture
def app_context(tmp_path, monkeypatch):
    db_path = tmp_path / "perpustakaan-test.sqlite"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    monkeypatch.setenv("PERPUSTAKAAN_DB", str(db_path))
    db.init_db()

    account_specs = [
        {
            "username": "member-test",
            "password": "Student-Test!2026",
            "role": "student",
            "member_id": "A007",
        },
        {"username": "staff-test", "password": "Staff-Test!2026", "role": "staff"},
        {"username": "head-test", "password": "Head-Test!2026", "role": "head"},
    ]
    db.bootstrap_user_accounts("setup-token-for-tests-2026", "setup-token-for-tests-2026", account_specs)
    users = {
        spec["role"]: db.authenticate_user(spec["username"], spec["password"])
        for spec in account_specs
    }
    return {"path": db_path, "users": users, "accounts": account_specs}


@pytest.fixture
def empty_database(tmp_path, monkeypatch):
    db_path = tmp_path / "empty-bootstrap.sqlite"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    monkeypatch.setenv("PERPUSTAKAAN_DB", str(db_path))
    db.init_db()
    return db_path