import streamlit as st
import pandas as pd
from sqlalchemy import text
from datetime import date, datetime, timedelta, timezone


# =====================================================================
# DATABASE CONNECTION & SCHEMA INITIALIZATION (SUPABASE / POSTGRES)
# =====================================================================

def get_connection():
    """Returns the Streamlit SQL connection configured in secrets.toml."""
    return st.connection("sql")


@st.cache_resource
def init_db() -> bool:
    """
    Creates required tables and seeds lookup tables if they do not exist.
    Supports PostgreSQL (Supabase) and SQLite for local fallback.
    """
    conn = get_connection()
    dialect = conn.engine.dialect.name
    pk_type = "SERIAL PRIMARY KEY" if dialect == "postgresql" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    ts_default = "CURRENT_TIMESTAMP"

    ddl_statements = [
        f"""
        CREATE TABLE IF NOT EXISTS locations (
            location_id INTEGER PRIMARY KEY,
            practice_name VARCHAR(255) NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            last_synced_at TIMESTAMP DEFAULT {ts_default}
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS app_users (
            user_id {pk_type},
            oauth_sub VARCHAR(255) UNIQUE,
            email VARCHAR(255) NOT NULL,
            opid VARCHAR(64) NOT NULL,
            full_name VARCHAR(255) NOT NULL,
            role VARCHAR(64) NOT NULL,
            approval_status VARCHAR(32) NOT NULL DEFAULT 'Pending',
            created_at TIMESTAMP DEFAULT {ts_default},
            approved_by VARCHAR(64),
            approved_at TIMESTAMP
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS user_clinics (
            user_id INTEGER NOT NULL,
            location_id INTEGER NOT NULL,
            approved_by VARCHAR(64),
            approved_at TIMESTAMP DEFAULT {ts_default},
            PRIMARY KEY (user_id, location_id)
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS profile_change_requests (
            request_id {pk_type},
            user_id INTEGER NOT NULL,
            requested_role VARCHAR(64) NOT NULL,
            requested_location_ids TEXT NOT NULL DEFAULT '',
            notes TEXT DEFAULT '',
            status VARCHAR(32) NOT NULL DEFAULT 'Pending',
            created_at TIMESTAMP DEFAULT {ts_default},
            reviewed_by VARCHAR(64),
            reviewed_at TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS float_request_types (
            request_type_id INTEGER PRIMARY KEY,
            type_name VARCHAR(64) UNIQUE NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS float_request_statuses (
            status_id INTEGER PRIMARY KEY,
            status_name VARCHAR(64) UNIQUE NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS float_availability_statuses (
            status_id INTEGER PRIMARY KEY,
            status_name VARCHAR(64) UNIQUE NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS float_requests (
            request_id {pk_type},
            location_id INTEGER NOT NULL,
            request_date DATE NOT NULL,
            request_type_id INTEGER NOT NULL,
            request_status_id INTEGER NOT NULL,
            shift_period VARCHAR(16) NOT NULL DEFAULT 'Full',
            created_by_opid VARCHAR(64) NOT NULL,
            created_at TIMESTAMP DEFAULT {ts_default}
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS float_availability (
            availability_id {pk_type},
            opid VARCHAR(64) NOT NULL,
            available_date DATE NOT NULL,
            availability_status_id INTEGER NOT NULL,
            shift_period VARCHAR(16) NOT NULL DEFAULT 'Full',
            created_at TIMESTAMP DEFAULT {ts_default}
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS float_assignments (
            assignment_id {pk_type},
            request_id INTEGER NOT NULL UNIQUE,
            assigned_opid VARCHAR(64) NOT NULL,
            assigned_date DATE,
            shift_period VARCHAR(16) NOT NULL DEFAULT 'Full',
            assigned_by_opid VARCHAR(64) NOT NULL,
            assigned_at TIMESTAMP DEFAULT {ts_default}
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS blocked_days (
            blocked_date DATE PRIMARY KEY,
            reason VARCHAR(255) DEFAULT 'Blocked by Admin',
            created_by_opid VARCHAR(64) NOT NULL,
            created_at TIMESTAMP DEFAULT {ts_default}
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS admin_notes (
            note_id {pk_type},
            scope VARCHAR(32) NOT NULL DEFAULT 'General',
            target_opid VARCHAR(64),
            target_location_id INTEGER,
            note_text TEXT NOT NULL,
            is_public BOOLEAN NOT NULL DEFAULT FALSE,
            show_on_calendar BOOLEAN NOT NULL DEFAULT FALSE,
            start_date DATE,
            end_date DATE,
            created_by_opid VARCHAR(64) NOT NULL,
            created_at TIMESTAMP DEFAULT {ts_default}
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS unmatch_logs (
            log_id {pk_type},
            unmatched_at TIMESTAMP DEFAULT {ts_default},
            shift_date DATE NOT NULL,
            location_id INTEGER,
            practice_name VARCHAR(255),
            position_type VARCHAR(64),
            shift_period VARCHAR(16),
            employee_opid VARCHAR(64),
            employee_name VARCHAR(255),
            initiated_by VARCHAR(32) NOT NULL,
            reason VARCHAR(64) NOT NULL,
            was_conflict BOOLEAN NOT NULL DEFAULT FALSE,
            unmatched_by_opid VARCHAR(64) NOT NULL
        )
        """,
    ]

    with conn.session as s:
        for stmt in ddl_statements:
            s.execute(text(stmt))

        # Idempotent column migrations for existing databases
        migrations = [
            ("float_requests", "shift_period", "VARCHAR(16) NOT NULL DEFAULT 'Full'"),
            ("float_requests", "slot_index", "INTEGER NOT NULL DEFAULT 1"),
            ("float_availability", "shift_period", "VARCHAR(16) NOT NULL DEFAULT 'Full'"),
            ("float_assignments", "shift_period", "VARCHAR(16) NOT NULL DEFAULT 'Full'"),
            ("float_assignments", "split_origin", "VARCHAR(16) NOT NULL DEFAULT 'NONE'"),
            ("app_users", "preferred_clinics", "TEXT DEFAULT ''"),
            ("app_users", "non_preferred_clinics", "TEXT DEFAULT ''"),
            ("app_users", "last_login_at", "TIMESTAMP"),
            ("app_users", "login_count", "INTEGER NOT NULL DEFAULT 0"),
        ]
        for tbl, col_name, col_def in migrations:
            if dialect == "postgresql":
                s.execute(text(f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS {col_name} {col_def}"))
            else:
                cols = [r[1] for r in s.execute(text(f"PRAGMA table_info({tbl})")).fetchall()]
                if col_name not in cols:
                    s.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col_name} {col_def}"))

        # Seed lookup tables idempotently
        for type_id, type_name in [(1, "Clinical"), (2, "NonClinical")]:
            s.execute(
                text(
                    "INSERT INTO float_request_types (request_type_id, type_name) "
                    "VALUES (:id, :name) ON CONFLICT (request_type_id) DO NOTHING"
                ),
                {"id": type_id, "name": type_name},
            )

        for status_id, status_name in [(1, "Open"), (2, "Filled"), (3, "Conflict"), (4, "Cancelled")]:
            s.execute(
                text(
                    "INSERT INTO float_request_statuses (status_id, status_name) "
                    "VALUES (:id, :name) ON CONFLICT (status_id) DO NOTHING"
                ),
                {"id": status_id, "name": status_name},
            )

        for status_id, status_name in [(1, "Available"), (2, "Assigned"), (3, "Conflict"), (4, "PTO")]:
            s.execute(
                text(
                    "INSERT INTO float_availability_statuses (status_id, status_name) "
                    "VALUES (:id, :name) ON CONFLICT (status_id) DO NOTHING"
                ),
                {"id": status_id, "name": status_name},
            )

        # Seed starter clinics only if table is empty
        loc_count = s.execute(text("SELECT COUNT(*) FROM locations")).scalar()
        if loc_count == 0:
            for loc_id, name in [(1, "Clinic A"), (2, "Clinic B"), (3, "Clinic C")]:
                s.execute(
                    text(
                        "INSERT INTO locations (location_id, practice_name, is_active) "
                        "VALUES (:id, :name, TRUE)"
                    ),
                    {"id": loc_id, "name": name},
                )
        s.commit()
    return True


def _rows_to_dicts(result) -> list[dict]:
    """Converts SQLAlchemy result rows to a list of uppercase-keyed dicts."""
    keys = [k.upper() for k in result.keys()]
    return [dict(zip(keys, row)) for row in result.fetchall()]


# =====================================================================
# LOOKUP & REFERENCE HELPERS (CACHED)
# =====================================================================

@st.cache_data(ttl=300)
def get_lookup_maps() -> dict:
    """Loads request types, request statuses, and availability statuses into cached dicts."""
    init_db()
    conn = get_connection()
    with conn.session as s:
        req_types = {
            row[1]: int(row[0])
            for row in s.execute(text("SELECT request_type_id, type_name FROM float_request_types")).fetchall()
        }
        req_statuses = {
            row[1]: int(row[0])
            for row in s.execute(text("SELECT status_id, status_name FROM float_request_statuses")).fetchall()
        }
        avail_statuses = {
            row[1]: int(row[0])
            for row in s.execute(text("SELECT status_id, status_name FROM float_availability_statuses")).fetchall()
        }
    return {
        "req_types": req_types,
        "req_statuses": req_statuses,
        "avail_statuses": avail_statuses,
    }


def get_request_type_id(type_name: str) -> int:
    return get_lookup_maps()["req_types"].get(type_name, 1 if type_name == "Clinical" else 2)


def get_request_status_id(status_name: str) -> int:
    return get_lookup_maps()["req_statuses"][status_name]


def get_availability_status_id(status_name: str) -> int:
    return get_lookup_maps()["avail_statuses"][status_name]


@st.cache_data(ttl=300)
def get_all_locations(include_inactive: bool = False) -> dict:
    """Returns {location_id: practice_name} for active (or all) locations."""
    init_db()
    conn = get_connection()
    sql = "SELECT location_id, practice_name FROM locations"
    if not include_inactive:
        sql += " WHERE is_active = TRUE"
    sql += " ORDER BY practice_name"
    with conn.session as s:
        rows = s.execute(text(sql)).fetchall()
    loc_dict = {}
    for loc_id, raw_name in rows:
        name = str(raw_name)
        if name.startswith("AHMG "):
            name = name[5:]
        loc_dict[int(loc_id)] = name
    return loc_dict


@st.cache_data(ttl=300)
def get_all_user_names() -> dict:
    """Returns {opid: full_name} for approved users."""
    init_db()
    conn = get_connection()
    with conn.session as s:
        rows = s.execute(
            text("SELECT opid, full_name FROM app_users WHERE approval_status = 'Approved'")
        ).fetchall()
    return {str(r[0]): str(r[1]) for r in rows}


@st.cache_data(ttl=300)
def get_all_user_permissions() -> dict:
    """Returns {opid: role} for approved users."""
    init_db()
    conn = get_connection()
    with conn.session as s:
        rows = s.execute(
            text("SELECT opid, role FROM app_users WHERE approval_status = 'Approved'")
        ).fetchall()
    return {str(r[0]): str(r[1]) for r in rows}


def get_user_name_from_opid(opid: str) -> str:
    return get_all_user_names().get(str(opid), f"User {opid}")


def clear_reference_caches():
    get_all_locations.clear()
    get_all_user_names.clear()
    get_all_user_permissions.clear()
    get_blocked_days.clear()
    get_user_by_identity.clear()
    get_user_clinics.clear()
    get_admin_notes.clear()


@st.cache_data(ttl=120)
def get_blocked_days() -> dict[str, str]:
    """Returns {YYYY-MM-DD: reason} for all admin-blocked days."""
    init_db()
    conn = get_connection()
    with conn.session as s:
        rows = s.execute(text("SELECT blocked_date, reason FROM blocked_days ORDER BY blocked_date")).fetchall()
    return {str(r[0])[:10]: (str(r[1]) if r[1] else "Blocked by Admin") for r in rows}


def add_blocked_day(blocked_date: str, reason: str, admin_opid: str):
    init_db()
    conn = get_connection()
    clean_reason = reason.strip() if reason and reason.strip() else "Blocked by Admin"
    with conn.session as s:
        s.execute(
            text(
                """
                INSERT INTO blocked_days (blocked_date, reason, created_by_opid)
                VALUES (:bdate, :reason, :opid)
                ON CONFLICT (blocked_date) DO UPDATE
                SET reason = EXCLUDED.reason,
                    created_by_opid = EXCLUDED.created_by_opid
                """
            ),
            {"bdate": str(blocked_date)[:10], "reason": clean_reason, "opid": str(admin_opid)},
        )
        s.commit()
    get_blocked_days.clear()


def remove_blocked_day(blocked_date: str):
    init_db()
    conn = get_connection()
    with conn.session as s:
        s.execute(
            text("DELETE FROM blocked_days WHERE blocked_date = :bdate"),
            {"bdate": str(blocked_date)[:10]},
        )
        s.commit()
    get_blocked_days.clear()


# =====================================================================
# ADMIN NOTES CRUD (PERSISTENT & CALENDAR NOTES)
# =====================================================================

@st.cache_data(ttl=120)
def get_calendar_notes(public_only: bool = False) -> list[dict]:
    """Returns notes configured to display on the calendar."""
    init_db()
    conn = get_connection()
    sql = "SELECT * FROM admin_notes WHERE show_on_calendar = TRUE"
    if public_only:
        sql += " AND is_public = TRUE"
    sql += " ORDER BY start_date ASC, note_id ASC"
    with conn.session as s:
        return _rows_to_dicts(s.execute(text(sql)))


@st.cache_data(ttl=120)
def get_admin_notes(scope: str = None) -> list[dict]:
    """Returns all persistent admin notes, optionally filtered by scope."""
    init_db()
    conn = get_connection()
    sql = "SELECT * FROM admin_notes"
    params = {}
    if scope:
        sql += " WHERE scope = :scope"
        params["scope"] = scope
    sql += " ORDER BY created_at DESC, note_id DESC"
    with conn.session as s:
        return _rows_to_dicts(s.execute(text(sql), params))


def create_admin_note(
    scope: str,
    note_text: str,
    created_by_opid: str,
    target_opid: str = None,
    target_location_id: int = None,
    is_public: bool = False,
    show_on_calendar: bool = False,
    start_date: str = None,
    end_date: str = None,
):
    init_db()
    conn = get_connection()
    with conn.session as s:
        s.execute(
            text(
                """
                INSERT INTO admin_notes (
                    scope, target_opid, target_location_id, note_text,
                    is_public, show_on_calendar, start_date, end_date, created_by_opid
                )
                VALUES (
                    :scope, :opid, :lid, :note_text,
                    :is_public, :show_on_cal, :sdate, :edate, :admin_opid
                )
                """
            ),
            {
                "scope": scope,
                "opid": str(target_opid) if target_opid else None,
                "lid": int(target_location_id) if target_location_id is not None else None,
                "note_text": note_text.strip(),
                "is_public": bool(is_public),
                "show_on_cal": bool(show_on_calendar),
                "sdate": str(start_date)[:10] if start_date else None,
                "edate": str(end_date)[:10] if end_date else None,
                "admin_opid": str(created_by_opid),
            },
        )
        s.commit()
    get_calendar_notes.clear()
    get_admin_notes.clear()


def delete_admin_note(note_id: int):
    init_db()
    conn = get_connection()
    with conn.session as s:
        s.execute(text("DELETE FROM admin_notes WHERE note_id = :nid"), {"nid": int(note_id)})
        s.commit()
    get_calendar_notes.clear()
    get_admin_notes.clear()


# =====================================================================
# USER ONBOARDING, APPROVALS & CLINIC ACCESS CRUD
# =====================================================================

def get_total_user_count() -> int:
    init_db()
    conn = get_connection()
    with conn.session as s:
        return int(s.execute(text("SELECT COUNT(*) FROM app_users")).scalar() or 0)


@st.cache_data(ttl=60)
def get_user_by_identity(oauth_sub: str = None, email: str = None) -> dict | None:
    """Looks up a user by OAuth subject ID first, falling back to case-insensitive email."""
    init_db()
    conn = get_connection()
    with conn.session as s:
        if oauth_sub:
            res = s.execute(
                text("SELECT * FROM app_users WHERE oauth_sub = :sub LIMIT 1"),
                {"sub": oauth_sub},
            )
            rows = _rows_to_dicts(res)
            if rows:
                return rows[0]
        if email:
            res = s.execute(
                text("SELECT * FROM app_users WHERE LOWER(email) = LOWER(:email) LIMIT 1"),
                {"email": email},
            )
            rows = _rows_to_dicts(res)
            if rows:
                return rows[0]
    return None


def link_user_oauth_sub(user_id: int, oauth_sub: str):
    """Stores the Microsoft OAuth subject ID on first login for pre-loaded or unlinked users."""
    if not oauth_sub:
        return
    init_db()
    conn = get_connection()
    with conn.session as s:
        s.execute(
            text(
                "UPDATE app_users SET oauth_sub = :sub "
                "WHERE user_id = :uid AND (oauth_sub IS NULL OR oauth_sub = '')"
            ),
            {"sub": oauth_sub, "uid": int(user_id)},
        )
        s.commit()
    get_user_by_identity.clear()


def record_user_login(user_id: int):
    """Updates last_login_at and increments login_count for a user."""
    init_db()
    conn = get_connection()
    now = datetime.now(timezone.utc)
    with conn.session as s:
        s.execute(
            text(
                "UPDATE app_users SET last_login_at = :now, "
                "login_count = COALESCE(login_count, 0) + 1 "
                "WHERE user_id = :uid"
            ),
            {"now": now, "uid": int(user_id)},
        )
        s.commit()
    get_user_by_identity.clear()


@st.cache_data(ttl=60)
def get_user_clinics(user_id: int) -> list[int]:
    """Returns approved location_ids for a Manager/Director."""
    init_db()
    conn = get_connection()
    with conn.session as s:
        rows = s.execute(
            text("SELECT location_id FROM user_clinics WHERE user_id = :uid ORDER BY location_id"),
            {"uid": int(user_id)},
        ).fetchall()
    return [int(r[0]) for r in rows]


def register_user(
    oauth_sub: str,
    email: str,
    opid: str,
    full_name: str,
    role: str,
    clinic_ids: list[int],
    auto_approve: bool = False,
) -> int:
    """Creates a new user (Pending by default, or Approved when bootstrapping first admin)."""
    init_db()
    conn = get_connection()
    status = "Approved" if auto_approve else "Pending"
    now = datetime.now(timezone.utc)
    with conn.session as s:
        result = s.execute(
            text(
                """
                INSERT INTO app_users (oauth_sub, email, opid, full_name, role, approval_status, approved_by, approved_at)
                VALUES (:sub, :email, :opid, :name, :role, :status, :app_by, :app_at)
                RETURNING user_id
                """
            ),
            {
                "sub": oauth_sub,
                "email": email.strip(),
                "opid": opid.strip(),
                "name": full_name.strip(),
                "role": role,
                "status": status,
                "app_by": "SYSTEM_BOOTSTRAP" if auto_approve else None,
                "app_at": now if auto_approve else None,
            },
        )
        user_id = int(result.scalar())

        if clinic_ids:
            if auto_approve:
                for lid in clinic_ids:
                    s.execute(
                        text(
                            "INSERT INTO user_clinics (user_id, location_id, approved_by, approved_at) "
                            "VALUES (:uid, :lid, :app_by, :app_at) ON CONFLICT DO NOTHING"
                        ),
                        {"uid": user_id, "lid": int(lid), "app_by": "SYSTEM_BOOTSTRAP", "app_at": now},
                    )
            else:
                # Store requested clinics in profile_change_requests or directly in user_clinics once approved;
                # store initial requested clinics in a pending profile_change_request for clean review.
                s.execute(
                    text(
                        """
                        INSERT INTO profile_change_requests (user_id, requested_role, requested_location_ids, notes, status)
                        VALUES (:uid, :role, :locs, 'Initial signup clinic selection', 'Pending')
                        """
                    ),
                    {
                        "uid": user_id,
                        "role": role,
                        "locs": ",".join(str(int(x)) for x in clinic_ids),
                    },
                )
        s.commit()
    clear_reference_caches()
    return user_id


def admin_create_user(
    email: str,
    opid: str,
    full_name: str,
    role: str,
    clinic_ids: list[int],
    admin_opid: str,
    preferred_clinics: list[int] = None,
    non_preferred_clinics: list[int] = None,
) -> int:
    """Manually pre-creates an Approved user (with oauth_sub=NULL until first OAuth login)."""
    init_db()
    conn = get_connection()
    clean_email = email.strip()
    clean_opid = opid.strip()
    clean_name = full_name.strip()
    pref_str = ",".join(str(int(x)) for x in (preferred_clinics or []))
    nonpref_str = ",".join(str(int(x)) for x in (non_preferred_clinics or []))
    now = datetime.now(timezone.utc)

    with conn.session as s:
        existing = s.execute(
            text("SELECT user_id FROM app_users WHERE LOWER(email) = LOWER(:email) LIMIT 1"),
            {"email": clean_email},
        ).fetchone()
        if existing:
            raise ValueError(f"A user with email '{clean_email}' already exists.")

        result = s.execute(
            text(
                """
                INSERT INTO app_users (
                    oauth_sub, email, opid, full_name, role, approval_status,
                    approved_by, approved_at, preferred_clinics, non_preferred_clinics
                )
                VALUES (
                    NULL, :email, :opid, :name, :role, 'Approved',
                    :app_by, :app_at, :pref, :nonpref
                )
                RETURNING user_id
                """
            ),
            {
                "email": clean_email,
                "opid": clean_opid,
                "name": clean_name,
                "role": role,
                "app_by": str(admin_opid).strip(),
                "app_at": now,
                "pref": pref_str,
                "nonpref": nonpref_str,
            },
        )
        user_id = int(result.scalar())
        for lid in clinic_ids or []:
            s.execute(
                text(
                    "INSERT INTO user_clinics (user_id, location_id, approved_by, approved_at) "
                    "VALUES (:uid, :lid, :app_by, :app_at) ON CONFLICT DO NOTHING"
                ),
                {"uid": user_id, "lid": int(lid), "app_by": str(admin_opid).strip(), "app_at": now},
            )
        s.commit()
    clear_reference_caches()
    return user_id


def get_all_users(status_filter: str = None, include_superadmin: bool = False) -> list[dict]:
    init_db()
    conn = get_connection()
    clauses = []
    params = {}
    if not include_superadmin:
        clauses.append("role != 'SUPERADMIN'")
    if status_filter:
        clauses.append("approval_status = :status")
        params["status"] = status_filter
    sql = "SELECT * FROM app_users"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY LOWER(full_name) ASC, LOWER(email) ASC, user_id ASC"
    with conn.session as s:
        res = s.execute(text(sql), params)
        users = _rows_to_dicts(res)
        for u in users:
            u["CLINIC_IDS"] = get_user_clinics(u["USER_ID"])
    return users


def seed_test_users() -> int:
    """
    Idempotently seeds sample Active, Pending Approval, and Pending Change Request
    user accounts for local testing. Returns the number of newly created accounts.
    """
    init_db()
    locations = list(get_all_locations().keys())
    loc1 = locations[0:1]
    loc2 = locations[1:2] or loc1
    loc1_2 = locations[0:2] or loc1
    loc1_3 = [locations[0], locations[2]] if len(locations) >= 3 else loc1_2
    loc_all = locations[:3] or loc1

    sample_users = [
        # Active (Approved) users
        {
            "email": "sarah.float@example.com",
            "opid": "20001",
            "full_name": "Sarah Jenkins",
            "role": "CLINICALFLOAT",
            "clinics": [],
            "auto_approve": True,
            "change_req": None,
        },
        {
            "email": "marcus.float@example.com",
            "opid": "20002",
            "full_name": "Marcus Lee",
            "role": "NONCLINICALFLOAT",
            "clinics": [],
            "auto_approve": True,
            "change_req": None,
        },
        {
            "email": "elena.mgr@example.com",
            "opid": "30001",
            "full_name": "Elena Rostova",
            "role": "MANAGER",
            "clinics": loc1_2,
            "auto_approve": True,
            "change_req": None,
        },
        # Active (Approved) users with Pending Change Requests
        {
            "email": "david.mgr@example.com",
            "opid": "30002",
            "full_name": "David Kim",
            "role": "MANAGER",
            "clinics": loc1,
            "auto_approve": True,
            "change_req": ("MANAGER", loc_all, "Requesting access to cover additional clinics."),
        },
        {
            "email": "priya.float@example.com",
            "opid": "20003",
            "full_name": "Priya Patel",
            "role": "CLINICALFLOAT",
            "clinics": [],
            "auto_approve": True,
            "change_req": ("MANAGER", loc2, "Promoted to Clinic Manager."),
        },
        # Pending Approval (New Signups)
        {
            "email": "alex.pending@example.com",
            "opid": "40001",
            "full_name": "Alex Rivera",
            "role": "CLINICALFLOAT",
            "clinics": [],
            "auto_approve": False,
            "change_req": None,
        },
        {
            "email": "jordan.pending@example.com",
            "opid": "40002",
            "full_name": "Jordan Taylor",
            "role": "MANAGER",
            "clinics": loc1_3,
            "auto_approve": False,
            "change_req": None,
        },
    ]

    created = 0
    for u in sample_users:
        oauth_sub = f"dev_{u['email'].lower()}"
        if get_user_by_identity(oauth_sub=oauth_sub, email=u["email"]) is not None:
            continue
        uid = register_user(
            oauth_sub=oauth_sub,
            email=u["email"],
            opid=u["opid"],
            full_name=u["full_name"],
            role=u["role"],
            clinic_ids=u["clinics"],
            auto_approve=u["auto_approve"],
        )
        if u["change_req"] is not None:
            req_role, req_locs, notes = u["change_req"]
            submit_profile_change_request(uid, req_role, req_locs, notes)
        created += 1
    return created


def seed_demo_data(admin_opid: str = "10001") -> dict:
    """
    Idempotently seeds Dec 2026 & Jan 2027 demo data: users, MA/CSS requests & availabilities
    (Full, AM, PM), matched shifts, conflicts, blocked days, and admin/calendar notes.
    """
    init_db()
    users_created = seed_test_users()
    locations = list(get_all_locations().keys())
    loc1 = locations[0] if len(locations) >= 1 else 1
    loc2 = locations[1] if len(locations) >= 2 else loc1
    loc3 = locations[2] if len(locations) >= 3 else loc1

    conn = get_connection()
    open_req_id = get_request_status_id("Open")
    filled_req_id = get_request_status_id("Filled")
    conflict_req_id = get_request_status_id("Conflict")

    avail_open_id = get_availability_status_id("Available")
    avail_assigned_id = get_availability_status_id("Assigned")
    avail_conflict_id = get_availability_status_id("Conflict")

    ma_type_id = get_request_type_id("Clinical")
    css_type_id = get_request_type_id("NonClinical")

    req_added = 0
    avail_added = 0
    matches_added = 0

    def _ensure_req(loc_id, rdate, rtype_id, rstatus_id, shift_period, created_by, slot_index=1):
        nonlocal req_added
        with conn.session as s:
            existing = s.execute(
                text(
                    "SELECT request_id FROM float_requests WHERE location_id = :lid AND request_date = :rdate "
                    "AND request_type_id = :rtid AND COALESCE(shift_period, 'Full') = :sp "
                    "AND COALESCE(slot_index, 1) = :slot LIMIT 1"
                ),
                {"lid": loc_id, "rdate": rdate, "rtid": rtype_id, "sp": shift_period, "slot": slot_index},
            ).fetchone()
            if existing:
                return int(existing[0])
            res = s.execute(
                text(
                    """
                    INSERT INTO float_requests (
                        location_id, request_date, request_type_id, request_status_id, shift_period, slot_index, created_by_opid
                    )
                    VALUES (:lid, :rdate, :rtid, :rsid, :sp, :slot, :opid)
                    RETURNING request_id
                    """
                ),
                {
                    "lid": loc_id,
                    "rdate": rdate,
                    "rtid": rtype_id,
                    "rsid": rstatus_id,
                    "sp": shift_period,
                    "slot": slot_index,
                    "opid": created_by,
                },
            )
            rid = int(res.scalar())
            s.commit()
            req_added += 1
            return rid

    def _ensure_avail(opid, adate, astatus_id, shift_period):
        nonlocal avail_added
        with conn.session as s:
            existing = s.execute(
                text(
                    "SELECT availability_id FROM float_availability WHERE opid = :opid AND available_date = :adate "
                    "AND COALESCE(shift_period, 'Full') = :sp LIMIT 1"
                ),
                {"opid": opid, "adate": adate, "sp": shift_period},
            ).fetchone()
            if existing:
                return int(existing[0])
            res = s.execute(
                text(
                    """
                    INSERT INTO float_availability (opid, available_date, availability_status_id, shift_period)
                    VALUES (:opid, :adate, :asid, :sp)
                    RETURNING availability_id
                    """
                ),
                {"opid": opid, "adate": adate, "asid": astatus_id, "sp": shift_period},
            )
            aid = int(res.scalar())
            s.commit()
            avail_added += 1
            return aid

    def _ensure_match(rid, opid, adate, shift_period, split_origin="NONE"):
        nonlocal matches_added
        with conn.session as s:
            existing = s.execute(
                text("SELECT 1 FROM float_assignments WHERE request_id = :rid LIMIT 1"),
                {"rid": rid},
            ).fetchone()
            if existing:
                return
            s.execute(
                text(
                    """
                    INSERT INTO float_assignments (
                        request_id, assigned_opid, assigned_date, shift_period, split_origin, assigned_by_opid
                    )
                    VALUES (:rid, :opid, :adate, :sp, :split_origin, :admin)
                    """
                ),
                {
                    "rid": rid,
                    "opid": opid,
                    "adate": adate,
                    "sp": shift_period,
                    "split_origin": split_origin,
                    "admin": str(admin_opid),
                },
            )
            s.commit()
            matches_added += 1

    # --- 1. MATCHED SHIFTS (Dec 2026 & Jan 2027) ---
    # Dec 21: Full Day MA match (Clinic A + Sarah Jenkins 20001)
    r_m1 = _ensure_req(loc1, "2026-12-21", ma_type_id, filled_req_id, "Full", "30001")
    _ensure_avail("20001", "2026-12-21", avail_assigned_id, "Full")
    _ensure_match(r_m1, "20001", "2026-12-21", "Full")

    # Dec 22: Full Day CSS match (Clinic B + Marcus Lee 20002)
    r_m2 = _ensure_req(loc2, "2026-12-22", css_type_id, filled_req_id, "Full", "30001")
    _ensure_avail("20002", "2026-12-22", avail_assigned_id, "Full")
    _ensure_match(r_m2, "20002", "2026-12-22", "Full")

    # Dec 23: Half Day AM MA match (Clinic A + Priya Patel 20003) + Open PM remainder
    r_m3 = _ensure_req(loc1, "2026-12-23", ma_type_id, filled_req_id, "AM", "30001")
    _ensure_avail("20003", "2026-12-23", avail_assigned_id, "AM")
    _ensure_match(r_m3, "20003", "2026-12-23", "AM", split_origin="REQ_FULL")
    _ensure_req(loc1, "2026-12-23", ma_type_id, open_req_id, "PM", "30001")

    # Jan 05: Half Day PM CSS match (Clinic C + Marcus Lee 20002)
    r_m4 = _ensure_req(loc3, "2027-01-05", css_type_id, filled_req_id, "PM", "30002")
    _ensure_avail("20002", "2027-01-05", avail_assigned_id, "PM")
    _ensure_match(r_m4, "20002", "2027-01-05", "PM")

    # Jan 07: Full Day MA match (Clinic B + Sarah Jenkins 20001)
    r_m5 = _ensure_req(loc2, "2027-01-07", ma_type_id, filled_req_id, "Full", "30001")
    _ensure_avail("20001", "2027-01-07", avail_assigned_id, "Full")
    _ensure_match(r_m5, "20001", "2027-01-07", "Full")

    # --- 2. CONFLICTS (Dec 2026 & Jan 2027) ---
    # Dec 28: Clinic flagged Conflict on Full Day MA
    r_c1 = _ensure_req(loc1, "2026-12-28", ma_type_id, conflict_req_id, "Full", "30001")
    _ensure_avail("20001", "2026-12-28", avail_assigned_id, "Full")
    _ensure_match(r_c1, "20001", "2026-12-28", "Full")

    # Jan 12: Staff flagged Conflict on AM CSS
    r_c2 = _ensure_req(loc2, "2027-01-12", css_type_id, filled_req_id, "AM", "30001")
    _ensure_avail("20002", "2027-01-12", avail_conflict_id, "AM")
    _ensure_match(r_c2, "20002", "2027-01-12", "AM")

    # --- 3. UNMATCHED OPEN REQUESTS & AVAILABLE STAFF (Ready to match!) ---
    open_requests = [
        (loc2, "2026-12-24", ma_type_id, "AM", "30001"),
        (loc3, "2026-12-29", css_type_id, "Full", "30002"),
        (loc1, "2026-12-30", ma_type_id, "Full", "30001"),
        (loc2, "2026-12-31", css_type_id, "AM", "30001"),
        (loc1, "2027-01-04", ma_type_id, "Full", "30001"),
        (loc3, "2027-01-06", css_type_id, "Full", "30002"),
        (loc1, "2027-01-08", ma_type_id, "AM", "30001"),
        (loc2, "2027-01-08", css_type_id, "PM", "30001"),
        (loc3, "2027-01-13", ma_type_id, "Full", "30002"),
        (loc1, "2027-01-14", css_type_id, "AM", "30001"),
        (loc2, "2027-01-15", ma_type_id, "PM", "30001"),
    ]
    for lid, rdate, rtid, sp, opid in open_requests:
        _ensure_req(lid, rdate, rtid, open_req_id, sp, opid)

    open_availabilities = [
        ("20003", "2026-12-24", "AM"),
        ("20001", "2026-12-29", "Full"),
        ("20002", "2026-12-29", "Full"),
        ("20001", "2026-12-30", "AM"),
        ("20002", "2026-12-31", "Full"),
        ("20001", "2027-01-04", "Full"),
        ("20003", "2027-01-05", "AM"),
        ("20002", "2027-01-06", "Full"),
        ("20003", "2027-01-08", "Full"),
        ("20002", "2027-01-08", "PM"),
        ("20001", "2027-01-13", "PM"),
        ("20002", "2027-01-14", "AM"),
        ("20003", "2027-01-15", "PM"),
    ]
    for opid, adate, sp in open_availabilities:
        _ensure_avail(opid, adate, avail_open_id, sp)

    # --- 3B. HIGH-VOLUME STRESS TEST DATA (All weekdays in Dec 2026 & Jan 2027) ---
    d_cur = date(2026, 12, 1)
    d_end = date(2027, 1, 31)
    while d_cur <= d_end:
        d_str = d_cur.isoformat()
        if d_cur.weekday() < 5 and d_str not in ("2026-12-25", "2027-01-01"):
            for lid in (loc1, loc2, loc3):
                for slot_i in (1, 2):
                    _ensure_req(lid, d_str, ma_type_id, open_req_id, "Full", "30001", slot_index=slot_i)
                    _ensure_req(lid, d_str, css_type_id, open_req_id, "Full", "30001", slot_index=slot_i)
                _ensure_req(lid, d_str, ma_type_id, open_req_id, "AM", "30001", slot_index=1)
                _ensure_req(lid, d_str, css_type_id, open_req_id, "PM", "30002", slot_index=1)
            for opid in ("20001", "20002", "20003"):
                _ensure_avail(opid, d_str, avail_open_id, "Full")
        d_cur += timedelta(days=1)

    # --- 4. BLOCKED DAYS ---
    add_blocked_day("2026-12-25", "Christmas Day - Clinics Closed", admin_opid)
    add_blocked_day("2027-01-01", "New Year's Day - Clinics Closed", admin_opid)

    # --- 5. ADMIN & CALENDAR NOTES ---
    existing_notes = get_admin_notes()
    if not existing_notes:
        create_admin_note(
            scope="General",
            note_text="Year-End Holiday Coverage Week",
            created_by_opid=admin_opid,
            is_public=True,
            show_on_calendar=True,
            start_date="2026-12-28",
            end_date="2026-12-31",
        )
        create_admin_note(
            scope="General",
            note_text="Admin Check-in: Review Jan Staffing",
            created_by_opid=admin_opid,
            is_public=False,
            show_on_calendar=True,
            start_date="2027-01-06",
            end_date="2027-01-06",
        )
        create_admin_note(
            scope="Employee",
            target_opid="20001",
            note_text="Sarah prefers Clinic A or Clinic B when available.",
            created_by_opid=admin_opid,
            is_public=False,
            show_on_calendar=False,
        )
        create_admin_note(
            scope="Clinic",
            target_location_id=loc1,
            note_text="Clinic A has high MA volume on Mondays and Wednesdays.",
            created_by_opid=admin_opid,
            is_public=False,
            show_on_calendar=False,
        )

    return {
        "users": users_created,
        "requests": req_added,
        "availabilities": avail_added,
        "matches": matches_added,
    }


def reset_and_reseed_demo_data(admin_opid: str = "10001") -> dict:
    """Clears all schedule/notes/blocked-day data (keeping users & clinics) and re-seeds demo data."""
    init_db()
    conn = get_connection()
    with conn.session as s:
        s.execute(text("DELETE FROM float_assignments"))
        s.execute(text("DELETE FROM float_requests"))
        s.execute(text("DELETE FROM float_availability"))
        s.execute(text("DELETE FROM blocked_days"))
        s.execute(text("DELETE FROM admin_notes"))
        s.commit()
    clear_reference_caches()
    get_calendar_notes.clear()
    return seed_demo_data(admin_opid=admin_opid)


def approve_or_reject_user(
    user_id: int,
    decision: str,
    admin_opid: str,
    role: str = None,
    clinic_ids: list[int] = None,
):
    """Approves or rejects a pending user and optionally sets their role & clinics."""
    init_db()
    conn = get_connection()
    now = datetime.now(timezone.utc)
    with conn.session as s:
        if role:
            s.execute(
                text(
                    "UPDATE app_users SET approval_status = :status, role = :role, "
                    "approved_by = :admin, approved_at = :now WHERE user_id = :uid"
                ),
                {"status": decision, "role": role, "admin": admin_opid, "now": now, "uid": int(user_id)},
            )
        else:
            s.execute(
                text(
                    "UPDATE app_users SET approval_status = :status, "
                    "approved_by = :admin, approved_at = :now WHERE user_id = :uid"
                ),
                {"status": decision, "admin": admin_opid, "now": now, "uid": int(user_id)},
            )

        if decision == "Approved" and clinic_ids is not None:
            s.execute(text("DELETE FROM user_clinics WHERE user_id = :uid"), {"uid": int(user_id)})
            for lid in clinic_ids:
                s.execute(
                    text(
                        "INSERT INTO user_clinics (user_id, location_id, approved_by, approved_at) "
                        "VALUES (:uid, :lid, :admin, :now)"
                    ),
                    {"uid": int(user_id), "lid": int(lid), "admin": admin_opid, "now": now},
                )

        # Mark any initial signup profile_change_requests as resolved
        s.execute(
            text(
                "UPDATE profile_change_requests SET status = :status, reviewed_by = :admin, reviewed_at = :now "
                "WHERE user_id = :uid AND status = 'Pending'"
            ),
            {"status": decision, "admin": admin_opid, "now": now, "uid": int(user_id)},
        )
        s.commit()
    clear_reference_caches()


def admin_update_user(
    user_id: int,
    full_name: str,
    opid: str,
    role: str,
    approval_status: str,
    clinic_ids: list[int],
    admin_opid: str,
    preferred_clinics: list[int] = None,
    non_preferred_clinics: list[int] = None,
):
    """Allows an admin to directly update a user's profile, role, status, clinics, and preferences."""
    init_db()
    conn = get_connection()
    now = datetime.now(timezone.utc)
    pref_str = ",".join(str(int(x)) for x in (preferred_clinics or []))
    nonpref_str = ",".join(str(int(x)) for x in (non_preferred_clinics or []))
    with conn.session as s:
        s.execute(
            text(
                """
                UPDATE app_users
                SET full_name = :name, opid = :opid, role = :role, approval_status = :status,
                    preferred_clinics = :pref, non_preferred_clinics = :nonpref,
                    approved_by = :admin, approved_at = :now
                WHERE user_id = :uid
                """
            ),
            {
                "name": full_name.strip(),
                "opid": opid.strip(),
                "role": role,
                "status": approval_status,
                "pref": pref_str,
                "nonpref": nonpref_str,
                "admin": admin_opid,
                "now": now,
                "uid": int(user_id),
            },
        )
        s.execute(text("DELETE FROM user_clinics WHERE user_id = :uid"), {"uid": int(user_id)})
        for lid in clinic_ids:
            s.execute(
                text(
                    "INSERT INTO user_clinics (user_id, location_id, approved_by, approved_at) "
                    "VALUES (:uid, :lid, :admin, :now)"
                ),
                {"uid": int(user_id), "lid": int(lid), "admin": admin_opid, "now": now},
            )
        s.commit()
    clear_reference_caches()


def get_employee_clinic_preferences() -> dict[str, dict]:
    """Returns {opid: {'preferred': set[int], 'non_preferred': set[int]}} for approved users."""
    init_db()
    conn = get_connection()
    with conn.session as s:
        rows = s.execute(
            text(
                "SELECT opid, COALESCE(preferred_clinics, ''), COALESCE(non_preferred_clinics, '') "
                "FROM app_users WHERE approval_status = 'Approved'"
            )
        ).fetchall()
    prefs = {}
    for opid, pref_str, nonpref_str in rows:
        prefs[str(opid)] = {
            "preferred": {int(x) for x in str(pref_str).split(",") if x.strip().isdigit()},
            "non_preferred": {int(x) for x in str(nonpref_str).split(",") if x.strip().isdigit()},
        }
    return prefs


def submit_profile_change_request(user_id: int, requested_role: str, requested_clinic_ids: list[int], notes: str = ""):
    init_db()
    conn = get_connection()
    locs_str = ",".join(str(int(x)) for x in requested_clinic_ids)
    with conn.session as s:
        s.execute(
            text(
                """
                INSERT INTO profile_change_requests (user_id, requested_role, requested_location_ids, notes, status)
                VALUES (:uid, :role, :locs, :notes, 'Pending')
                """
            ),
            {"uid": int(user_id), "role": requested_role, "locs": locs_str, "notes": notes.strip()},
        )
        s.commit()


def get_pending_profile_changes() -> list[dict]:
    init_db()
    conn = get_connection()
    with conn.session as s:
        res = s.execute(
            text(
                """
                SELECT p.*, u.full_name, u.email, u.opid, u.role AS current_role, u.approval_status
                FROM profile_change_requests p
                JOIN app_users u ON p.user_id = u.user_id
                WHERE p.status = 'Pending' AND u.approval_status = 'Approved'
                ORDER BY p.created_at ASC
                """
            )
        )
        return _rows_to_dicts(res)


def get_initial_requested_clinics(user_id: int) -> list[int]:
    """Fetches clinic IDs from a pending user's initial signup request."""
    init_db()
    conn = get_connection()
    with conn.session as s:
        row = s.execute(
            text(
                "SELECT requested_location_ids FROM profile_change_requests "
                "WHERE user_id = :uid AND status = 'Pending' ORDER BY request_id DESC LIMIT 1"
            ),
            {"uid": int(user_id)},
        ).fetchone()
    if not row or not row[0]:
        return []
    return [int(x) for x in str(row[0]).split(",") if x.strip().isdigit()]


def resolve_profile_change_request(request_id: int, decision: str, admin_opid: str):
    init_db()
    conn = get_connection()
    now = datetime.now(timezone.utc)
    with conn.session as s:
        req = s.execute(
            text("SELECT user_id, requested_role, requested_location_ids FROM profile_change_requests WHERE request_id = :rid"),
            {"rid": int(request_id)},
        ).fetchone()
        if not req:
            return
        user_id, req_role, req_locs_str = int(req[0]), req[1], req[2]

        s.execute(
            text(
                "UPDATE profile_change_requests SET status = :status, reviewed_by = :admin, reviewed_at = :now "
                "WHERE request_id = :rid"
            ),
            {"status": decision, "admin": admin_opid, "now": now, "rid": int(request_id)},
        )

        if decision == "Approved":
            s.execute(
                text("UPDATE app_users SET role = :role WHERE user_id = :uid"),
                {"role": req_role, "uid": user_id},
            )
            clinic_ids = [int(x) for x in str(req_locs_str).split(",") if x.strip().isdigit()]
            s.execute(text("DELETE FROM user_clinics WHERE user_id = :uid"), {"uid": user_id})
            for lid in clinic_ids:
                s.execute(
                    text(
                        "INSERT INTO user_clinics (user_id, location_id, approved_by, approved_at) "
                        "VALUES (:uid, :lid, :admin, :now)"
                    ),
                    {"uid": user_id, "lid": lid, "admin": admin_opid, "now": now},
                )
        s.commit()
    clear_reference_caches()


# =====================================================================
# CLINIC MASTER LIST SYNC (WRIKE DATAHUB SNAPSHOT)
# =====================================================================

def compute_locations_diff(df: pd.DataFrame, id_col: str, name_col: str) -> dict:
    """Computes new, renamed, reactivated, and deactivated clinics against current DB."""
    init_db()
    conn = get_connection()
    with conn.session as s:
        rows = s.execute(text("SELECT location_id, practice_name, is_active FROM locations")).fetchall()
    existing = {int(r[0]): {"name": str(r[1]), "is_active": bool(r[2])} for r in rows}

    incoming = {}
    for _, row in df.iterrows():
        if pd.isna(row[id_col]) or pd.isna(row[name_col]):
            continue
        lid = int(row[id_col])
        name = str(row[name_col]).strip()
        if name:
            incoming[lid] = name

    added = [(lid, name) for lid, name in incoming.items() if lid not in existing]
    renamed = [
        (lid, existing[lid]["name"], name)
        for lid, name in incoming.items()
        if lid in existing and existing[lid]["name"] != name
    ]
    reactivated = [
        (lid, name)
        for lid, name in incoming.items()
        if lid in existing and not existing[lid]["is_active"]
    ]
    deactivated = [
        (lid, info["name"])
        for lid, info in existing.items()
        if info["is_active"] and lid not in incoming
    ]
    return {
        "incoming": incoming,
        "added": added,
        "renamed": renamed,
        "reactivated": reactivated,
        "deactivated": deactivated,
    }


def apply_locations_sync(incoming: dict[int, str], deactivate_missing: bool = True):
    """Upserts clinics from Wrike export and optionally soft-deactivates missing ones."""
    init_db()
    conn = get_connection()
    now = datetime.now(timezone.utc)
    with conn.session as s:
        for lid, name in incoming.items():
            s.execute(
                text(
                    """
                    INSERT INTO locations (location_id, practice_name, is_active, last_synced_at)
                    VALUES (:lid, :name, TRUE, :now)
                    ON CONFLICT (location_id) DO UPDATE
                    SET practice_name = EXCLUDED.practice_name,
                        is_active = TRUE,
                        last_synced_at = EXCLUDED.last_synced_at
                    """
                ),
                {"lid": int(lid), "name": name, "now": now},
            )
        if deactivate_missing and incoming:
            existing_ids = [
                int(r[0]) for r in s.execute(text("SELECT location_id FROM locations WHERE is_active = TRUE")).fetchall()
            ]
            for lid in existing_ids:
                if lid not in incoming:
                    s.execute(
                        text("UPDATE locations SET is_active = FALSE, last_synced_at = :now WHERE location_id = :lid"),
                        {"lid": lid, "now": now},
                    )
        s.commit()
    clear_reference_caches()


def add_or_update_location(practice_name: str, location_id: int = None) -> int:
    """Manually adds a new clinic (auto-assigning location_id if omitted) or updates an existing one."""
    init_db()
    conn = get_connection()
    now = datetime.now(timezone.utc)
    with conn.session as s:
        if not location_id:
            max_id = s.execute(text("SELECT COALESCE(MAX(location_id), 0) FROM locations")).scalar()
            location_id = int(max_id) + 1
        s.execute(
            text(
                """
                INSERT INTO locations (location_id, practice_name, is_active, last_synced_at)
                VALUES (:lid, :name, TRUE, :now)
                ON CONFLICT (location_id) DO UPDATE
                SET practice_name = EXCLUDED.practice_name,
                    is_active = TRUE,
                    last_synced_at = EXCLUDED.last_synced_at
                """
            ),
            {"lid": int(location_id), "name": practice_name.strip(), "now": now},
        )
        s.commit()
    clear_reference_caches()
    return int(location_id)


def set_location_active(location_id: int, is_active: bool):
    """Soft-deactivates (removes from active lists) or reactivates a clinic."""
    init_db()
    conn = get_connection()
    now = datetime.now(timezone.utc)
    with conn.session as s:
        s.execute(
            text("UPDATE locations SET is_active = :active, last_synced_at = :now WHERE location_id = :lid"),
            {"active": bool(is_active), "now": now, "lid": int(location_id)},
        )
        s.commit()
    clear_reference_caches()


# =====================================================================
# MANAGER (REQUESTS) CRUD
# =====================================================================

def get_requests(location_id: int = None) -> list[dict]:
    init_db()
    conn = get_connection()
    sql = """
        SELECT
            r.request_id,
            r.location_id,
            r.request_date,
            COALESCE(r.shift_period, 'Full') AS shift_period,
            COALESCE(r.slot_index, 1) AS slot_index,
            rt.type_name AS request_type,
            rs.status_name AS status,
            r.created_by_opid,
            a.assigned_opid
        FROM float_requests r
        JOIN float_request_types rt ON r.request_type_id = rt.request_type_id
        JOIN float_request_statuses rs ON r.request_status_id = rs.status_id
        LEFT JOIN float_assignments a ON r.request_id = a.request_id
    """
    params = {}
    if location_id is not None:
        sql += " WHERE r.location_id = :loc_id"
        params["loc_id"] = int(location_id)

    with conn.session as s:
        res = s.execute(text(sql), params)
        return _rows_to_dicts(res)


def sync_manager_events(events: list[dict], location_id: int, removed_ids: set[str] | list[str] = None) -> list[str]:
    """
    Synchronizes a manager's draft requests for a single location inside a transaction.
    Protects against deleting or overwriting rows that were concurrently Filled by an Admin
    or newly added by another Manager since this draft was loaded.
    Returns a list of human-readable reasons for any skipped items.
    """
    init_db()
    conn = get_connection()
    db_events = get_requests(location_id=location_id)
    db_event_map = {
        f"evt_m_{e['REQUEST_DATE']}_{e['LOCATION_ID']}_{e['REQUEST_TYPE']}_{e['SHIFT_PERIOD']}_{e['SLOT_INDEX']}": e
        for e in db_events
    }
    draft_map = {e["id"]: e for e in events if e.get("location_id") == location_id}
    removed_set = set(removed_ids) if removed_ids is not None else None
    blocked_dates = set(get_blocked_days().keys())
    skipped: list[str] = []

    with conn.session as s:
        for event_id, db_event in db_event_map.items():
            if event_id not in draft_map:
                if removed_set is not None and event_id not in removed_set:
                    continue
                # Guard: never delete a Filled shift from stale draft state
                if db_event["STATUS"] == "Filled":
                    skipped.append(
                        f"{db_event['REQUEST_DATE']} ({db_event['REQUEST_TYPE']} · {db_event['SHIFT_PERIOD']}): "
                        "already Filled by Admin and cannot be deleted."
                    )
                    continue
                req_id = int(db_event["REQUEST_ID"])
                s.execute(text("DELETE FROM float_assignments WHERE request_id = :rid"), {"rid": req_id})
                s.execute(text("DELETE FROM float_requests WHERE request_id = :rid"), {"rid": req_id})

        for event_id, draft_event in draft_map.items():
            req_type_str = draft_event["req_type"]
            req_type_id = get_request_type_id(req_type_str)
            status_id = get_request_status_id(draft_event["status"])
            shift_period = draft_event.get("shift_period", "Full")
            slot_index = int(draft_event.get("slot_index", 1))
            req_date_str = str(draft_event["start"])[:10]

            if event_id not in db_event_map:
                if req_date_str in blocked_dates:
                    skipped.append(f"{req_date_str}: blocked by Admin.")
                    continue
                s.execute(
                    text(
                        """
                        INSERT INTO float_requests (
                            location_id, request_date, request_type_id, request_status_id, shift_period, slot_index, created_by_opid
                        )
                        VALUES (:loc_id, :req_date, :type_id, :status_id, :shift_period, :slot_index, :opid)
                        """
                    ),
                    {
                        "loc_id": int(draft_event["location_id"]),
                        "req_date": str(draft_event["start"])[:10],
                        "type_id": req_type_id,
                        "status_id": status_id,
                        "shift_period": shift_period,
                        "slot_index": slot_index,
                        "opid": str(draft_event["created_by_opid"]),
                    },
                )
            else:
                db_event = db_event_map[event_id]
                if db_event["STATUS"] != draft_event["status"]:
                    # Guard: don't let stale 'Open' overwrite a concurrent 'Filled'
                    if db_event["STATUS"] == "Filled" and draft_event["status"] == "Open":
                        skipped.append(
                            f"{db_event['REQUEST_DATE']} ({db_event['REQUEST_TYPE']} · {db_event['SHIFT_PERIOD']}): "
                            "already Filled by Admin."
                        )
                        continue
                    s.execute(
                        text("UPDATE float_requests SET request_status_id = :sid WHERE request_id = :rid"),
                        {"sid": status_id, "rid": int(db_event["REQUEST_ID"])},
                    )
        s.commit()
    return skipped


# =====================================================================
# FLOAT (AVAILABILITY) CRUD
# =====================================================================

def get_availability(opid: str = None) -> list[dict]:
    init_db()
    conn = get_connection()
    sql = """
        SELECT
            a.availability_id,
            a.opid,
            a.available_date,
            COALESCE(a.shift_period, 'Full') AS shift_period,
            s.status_name AS status,
            ass.request_id AS matched_req_id,
            req.location_id AS assigned_location_id
        FROM float_availability a
        JOIN float_availability_statuses s ON a.availability_status_id = s.status_id
        LEFT JOIN float_assignments ass
            ON a.opid = ass.assigned_opid
            AND ass.assigned_date = a.available_date
            AND COALESCE(ass.shift_period, 'Full') = COALESCE(a.shift_period, 'Full')
        LEFT JOIN float_requests req
            ON ass.request_id = req.request_id
    """
    params = {}
    if opid is not None:
        sql += " WHERE a.opid = :opid"
        params["opid"] = str(opid)

    with conn.session as s:
        res = s.execute(text(sql), params)
        return _rows_to_dicts(res)


def sync_float_events(events: list[dict], opid: str, removed_ids: set[str] | list[str] = None) -> list[str]:
    """
    Synchronizes a float staff member's availability inside a transaction.
    Protects against deleting/overwriting concurrently Assigned shifts or newly added rows.
    Returns a list of human-readable reasons for any skipped items.
    """
    init_db()
    conn = get_connection()
    db_events = get_availability(opid=opid)
    db_event_map = {f"evt_{e['AVAILABLE_DATE']}_{e['OPID']}_{e['SHIFT_PERIOD']}": e for e in db_events}
    draft_map = {e["id"]: e for e in events if str(e.get("opid")) == str(opid)}
    removed_set = set(removed_ids) if removed_ids is not None else None
    blocked_dates = set(get_blocked_days().keys())
    skipped: list[str] = []

    with conn.session as s:
        for event_id, db_event in db_event_map.items():
            if event_id not in draft_map:
                if removed_set is not None and event_id not in removed_set:
                    continue
                if db_event["STATUS"] == "Assigned":
                    skipped.append(
                        f"{db_event['AVAILABLE_DATE']} ({db_event['SHIFT_PERIOD']}): "
                        "already Assigned to a clinic and cannot be deleted."
                    )
                    continue
                s.execute(
                    text("DELETE FROM float_availability WHERE availability_id = :aid"),
                    {"aid": int(db_event["AVAILABILITY_ID"])},
                )

        for event_id, draft_event in draft_map.items():
            status_id = get_availability_status_id(draft_event["status"])
            shift_period = draft_event.get("shift_period", "Full")
            avail_date_str = str(draft_event["start"])[:10]
            if event_id not in db_event_map:
                if avail_date_str in blocked_dates:
                    skipped.append(f"{avail_date_str}: blocked by Admin.")
                    continue
                s.execute(
                    text(
                        """
                        INSERT INTO float_availability (opid, available_date, availability_status_id, shift_period)
                        VALUES (:opid, :avail_date, :status_id, :shift_period)
                        """
                    ),
                    {
                        "opid": str(draft_event["opid"]),
                        "avail_date": str(draft_event["start"])[:10],
                        "status_id": status_id,
                        "shift_period": shift_period,
                    },
                )
            else:
                db_event = db_event_map[event_id]
                if db_event["STATUS"] != draft_event["status"]:
                    if db_event["STATUS"] == "Assigned" and draft_event["status"] == "Available":
                        skipped.append(
                            f"{db_event['AVAILABLE_DATE']} ({db_event['SHIFT_PERIOD']}): "
                            "already Assigned to a clinic."
                        )
                        continue
                    s.execute(
                        text("UPDATE float_availability SET availability_status_id = :sid WHERE availability_id = :aid"),
                        {"sid": status_id, "aid": int(db_event["AVAILABILITY_ID"])},
                    )
        s.commit()
    return skipped


# =====================================================================
# ADMIN (MATCHING) CRUD
# =====================================================================

def create_match(request_id: int, assigned_opid: str, admin_opid: str, availability_id: int = None):
    init_db()
    conn = get_connection()
    open_req_id = get_request_status_id("Open")
    filled_id = get_request_status_id("Filled")
    avail_open_id = get_availability_status_id("Available")
    assigned_id = get_availability_status_id("Assigned")

    with conn.session as s:
        for_update = " FOR UPDATE" if conn.engine.dialect.name == "postgresql" else ""
        req_row = s.execute(
            text(
                "SELECT location_id, request_date, request_type_id, created_by_opid, "
                "COALESCE(shift_period, 'Full'), COALESCE(slot_index, 1), request_status_id "
                f"FROM float_requests WHERE request_id = :rid{for_update}"
            ),
            {"rid": int(request_id)},
        ).fetchone()
        if not req_row:
            raise ValueError("This clinic request was removed before matching.")
        loc_id, req_date, req_type_id, created_by_opid, req_shift, orig_slot, req_status_id = (
            int(req_row[0]),
            req_row[1],
            int(req_row[2]),
            str(req_row[3]),
            str(req_row[4]),
            int(req_row[5]),
            int(req_row[6]),
        )
        if req_status_id != open_req_id:
            raise ValueError("This clinic request was already matched or modified.")

        if availability_id is not None:
            avail_row = s.execute(
                text(
                    "SELECT availability_id, COALESCE(shift_period, 'Full'), availability_status_id "
                    f"FROM float_availability WHERE availability_id = :aid{for_update}"
                ),
                {"aid": int(availability_id)},
            ).fetchone()
        else:
            avail_row = s.execute(
                text(
                    "SELECT availability_id, COALESCE(shift_period, 'Full'), availability_status_id "
                    "FROM float_availability WHERE opid = :opid AND available_date = :adate "
                    "AND availability_status_id = :open_sid "
                    f"AND COALESCE(shift_period, 'Full') IN (:rshift, 'Full') LIMIT 1{for_update}"
                ),
                {"opid": str(assigned_opid), "adate": req_date, "open_sid": avail_open_id, "rshift": req_shift},
            ).fetchone()

        if not avail_row:
            raise ValueError("This employee's availability was removed before matching.")
        avail_pk, staff_shift, avail_status_id = int(avail_row[0]), str(avail_row[1]), int(avail_row[2])
        if avail_status_id != avail_open_id:
            raise ValueError("This employee was already assigned or modified.")

        split_origin = "NONE"

        # Determine the matched shift period and any half-day remainder
        if req_shift == "Full" and staff_shift in ("AM", "PM"):
            matched_shift = staff_shift
            other_half = "PM" if staff_shift == "AM" else "AM"
            split_origin = "REQ_FULL"

            # Convert the Full request to the matched half and create an Open request for the other half
            s.execute(
                text("UPDATE float_requests SET request_status_id = :sid, shift_period = :sp WHERE request_id = :rid"),
                {"sid": filled_id, "sp": matched_shift, "rid": int(request_id)},
            )
            used_slots = {
                int(r[0])
                for r in s.execute(
                    text(
                        "SELECT COALESCE(slot_index, 1) FROM float_requests "
                        "WHERE location_id = :lid AND request_date = :rdate "
                        "AND request_type_id = :rtid AND COALESCE(shift_period, 'Full') = :sp"
                    ),
                    {"lid": loc_id, "rdate": req_date, "rtid": req_type_id, "sp": other_half},
                ).fetchall()
            }
            next_slot = orig_slot if orig_slot not in used_slots else next((i for i in (1, 2, 3) if i not in used_slots), None)
            if next_slot is not None:
                s.execute(
                    text(
                        """
                        INSERT INTO float_requests (
                            location_id, request_date, request_type_id, request_status_id, shift_period, slot_index, created_by_opid
                        )
                        VALUES (:lid, :rdate, :rtid, :sid, :sp, :slot, :opid)
                        """
                    ),
                    {
                        "lid": loc_id,
                        "rdate": req_date,
                        "rtid": req_type_id,
                        "sid": open_req_id,
                        "sp": other_half,
                        "slot": next_slot,
                        "opid": created_by_opid,
                    },
                )

            s.execute(
                text("UPDATE float_availability SET availability_status_id = :sid WHERE availability_id = :aid"),
                {"sid": assigned_id, "aid": avail_pk},
            )

        elif staff_shift == "Full" and req_shift in ("AM", "PM"):
            matched_shift = req_shift
            other_half = "PM" if req_shift == "AM" else "AM"
            split_origin = "AVAIL_FULL"

            s.execute(
                text("UPDATE float_requests SET request_status_id = :sid WHERE request_id = :rid"),
                {"sid": filled_id, "rid": int(request_id)},
            )
            # Convert the Full availability to the matched half and leave the other half Available
            s.execute(
                text("UPDATE float_availability SET availability_status_id = :sid, shift_period = :sp WHERE availability_id = :aid"),
                {"sid": assigned_id, "sp": matched_shift, "aid": avail_pk},
            )
            existing_other = s.execute(
                text(
                    "SELECT 1 FROM float_availability WHERE opid = :opid AND available_date = :adate "
                    "AND COALESCE(shift_period, 'Full') = :sp LIMIT 1"
                ),
                {"opid": str(assigned_opid), "adate": req_date, "sp": other_half},
            ).fetchone()
            if not existing_other:
                s.execute(
                    text(
                        """
                        INSERT INTO float_availability (opid, available_date, availability_status_id, shift_period)
                        VALUES (:opid, :adate, :sid, :sp)
                        """
                    ),
                    {
                        "opid": str(assigned_opid),
                        "adate": req_date,
                        "sid": avail_open_id,
                        "sp": other_half,
                    },
                )

        elif req_shift == staff_shift:
            matched_shift = req_shift
            s.execute(
                text("UPDATE float_requests SET request_status_id = :sid WHERE request_id = :rid"),
                {"sid": filled_id, "rid": int(request_id)},
            )
            s.execute(
                text("UPDATE float_availability SET availability_status_id = :sid WHERE availability_id = :aid"),
                {"sid": assigned_id, "aid": avail_pk},
            )
        else:
            raise ValueError(f"Incompatible shift periods: {req_shift} vs {staff_shift}")

        s.execute(
            text(
                """
                INSERT INTO float_assignments (
                    request_id, assigned_opid, assigned_date, shift_period, split_origin, assigned_by_opid
                )
                VALUES (:rid, :opid, :adate, :shift_period, :split_origin, :admin_opid)
                """
            ),
            {
                "rid": int(request_id),
                "opid": str(assigned_opid),
                "adate": req_date,
                "shift_period": matched_shift,
                "split_origin": split_origin,
                "admin_opid": str(admin_opid),
            },
        )
        s.commit()


def remove_match(request_id: int, reason: str = "Admin Decision", unmatched_by_opid: str = "ADMIN"):
    init_db()
    conn = get_connection()
    conflict_req_id = get_request_status_id("Conflict")
    conflict_avail_id = get_availability_status_id("Conflict")
    avail_open_id = get_availability_status_id("Available")
    req_open_id = get_request_status_id("Open")
    locations_map = get_all_locations(include_inactive=True)
    user_names_map = get_all_user_names()
    ma_type_id = get_request_type_id("Clinical")

    def _recombine_req(s, rid, loc_id, rdate, rtype_id, matched_shift):
        if matched_shift not in ("AM", "PM"):
            return
        other_half = "PM" if matched_shift == "AM" else "AM"
        other_row = s.execute(
            text(
                "SELECT request_id FROM float_requests "
                "WHERE location_id = :lid AND request_date = :rdate AND request_type_id = :rtid "
                "AND COALESCE(shift_period, 'Full') = :sp AND request_status_id = :open_sid "
                "ORDER BY request_id DESC LIMIT 1"
            ),
            {"lid": loc_id, "rdate": rdate, "rtid": rtype_id, "sp": other_half, "open_sid": req_open_id},
        ).fetchone()
        if other_row:
            s.execute(text("DELETE FROM float_requests WHERE request_id = :oid"), {"oid": int(other_row[0])})
            s.execute(
                text("UPDATE float_requests SET shift_period = 'Full' WHERE request_id = :rid"),
                {"rid": int(rid)},
            )

    def _recombine_avail(s, aid, opid, adate, matched_shift):
        if matched_shift not in ("AM", "PM"):
            return
        other_half = "PM" if matched_shift == "AM" else "AM"
        other_row = s.execute(
            text(
                "SELECT availability_id FROM float_availability "
                "WHERE opid = :opid AND available_date = :adate "
                "AND COALESCE(shift_period, 'Full') = :sp AND availability_status_id = :open_sid "
                "ORDER BY availability_id DESC LIMIT 1"
            ),
            {"opid": str(opid), "adate": adate, "sp": other_half, "open_sid": avail_open_id},
        ).fetchone()
        if other_row:
            s.execute(text("DELETE FROM float_availability WHERE availability_id = :oaid"), {"oaid": int(other_row[0])})
            s.execute(
                text("UPDATE float_availability SET shift_period = 'Full' WHERE availability_id = :aid"),
                {"aid": int(aid)},
            )

    with conn.session as s:
        assign_row = s.execute(
            text("SELECT assigned_opid, COALESCE(split_origin, 'NONE') FROM float_assignments WHERE request_id = :rid"),
            {"rid": int(request_id)},
        ).fetchone()
        if not assign_row:
            return
        assigned_opid, split_origin = str(assign_row[0]), str(assign_row[1])

        req_row = s.execute(
            text(
                "SELECT location_id, request_date, request_type_id, request_status_id, COALESCE(shift_period, 'Full') "
                "FROM float_requests WHERE request_id = :rid"
            ),
            {"rid": int(request_id)},
        ).fetchone()
        if not req_row:
            s.execute(text("DELETE FROM float_assignments WHERE request_id = :rid"), {"rid": int(request_id)})
            s.commit()
            return

        loc_id, req_date, req_type_id, req_status_id, req_shift = (
            int(req_row[0]),
            req_row[1],
            int(req_row[2]),
            int(req_row[3]),
            str(req_row[4]),
        )
        avail_row = s.execute(
            text(
                "SELECT availability_id, availability_status_id FROM float_availability "
                "WHERE opid = :opid AND available_date = :adate AND COALESCE(shift_period, 'Full') = :shift_period"
            ),
            {"opid": assigned_opid, "adate": req_date, "shift_period": req_shift},
        ).fetchone()

        # Always delete the assignment record
        s.execute(text("DELETE FROM float_assignments WHERE request_id = :rid"), {"rid": int(request_id)})

        req_was_conflict = req_status_id == conflict_req_id
        avail_was_conflict = bool(avail_row and int(avail_row[1]) == conflict_avail_id)
        was_conflict = req_was_conflict or avail_was_conflict
        if req_was_conflict and avail_was_conflict:
            initiated_by = "Both"
        elif req_was_conflict:
            initiated_by = "Clinic"
        elif avail_was_conflict:
            initiated_by = "Employee"
        else:
            initiated_by = "Admin"

        s.execute(
            text(
                """
                INSERT INTO unmatch_logs (
                    shift_date, location_id, practice_name, position_type, shift_period,
                    employee_opid, employee_name, initiated_by, reason, was_conflict, unmatched_by_opid
                )
                VALUES (
                    :sdate, :lid, :pname, :ptype, :sp,
                    :eopid, :ename, :init_by, :reason, :was_conf, :admin_opid
                )
                """
            ),
            {
                "sdate": req_date,
                "lid": loc_id,
                "pname": locations_map.get(loc_id, f"Location {loc_id}"),
                "ptype": "Clinical" if req_type_id == ma_type_id else "NonClinical",
                "sp": req_shift,
                "eopid": assigned_opid,
                "ename": user_names_map.get(assigned_opid, f"OPID {assigned_opid}"),
                "init_by": initiated_by,
                "reason": reason,
                "was_conf": was_conflict,
                "admin_opid": str(unmatched_by_opid),
            },
        )

        if not avail_row:
            if req_was_conflict:
                s.execute(text("DELETE FROM float_requests WHERE request_id = :rid"), {"rid": int(request_id)})
            else:
                s.execute(
                    text("UPDATE float_requests SET request_status_id = :sid WHERE request_id = :rid"),
                    {"sid": req_open_id, "rid": int(request_id)},
                )
                if split_origin == "REQ_FULL":
                    _recombine_req(s, request_id, loc_id, req_date, req_type_id, req_shift)
            s.commit()
            return

        avail_id_pk = int(avail_row[0])

        if req_was_conflict and not avail_was_conflict:
            s.execute(text("DELETE FROM float_requests WHERE request_id = :rid"), {"rid": int(request_id)})
            s.execute(
                text("UPDATE float_availability SET availability_status_id = :sid WHERE availability_id = :aid"),
                {"sid": avail_open_id, "aid": avail_id_pk},
            )
            if split_origin == "AVAIL_FULL":
                _recombine_avail(s, avail_id_pk, assigned_opid, req_date, req_shift)

        elif avail_was_conflict and not req_was_conflict:
            s.execute(text("DELETE FROM float_availability WHERE availability_id = :aid"), {"aid": avail_id_pk})
            s.execute(
                text("UPDATE float_requests SET request_status_id = :sid WHERE request_id = :rid"),
                {"sid": req_open_id, "rid": int(request_id)},
            )
            if split_origin == "REQ_FULL":
                _recombine_req(s, request_id, loc_id, req_date, req_type_id, req_shift)

        elif req_was_conflict and avail_was_conflict:
            s.execute(text("DELETE FROM float_requests WHERE request_id = :rid"), {"rid": int(request_id)})
            s.execute(text("DELETE FROM float_availability WHERE availability_id = :aid"), {"aid": avail_id_pk})

        else:
            s.execute(
                text("UPDATE float_availability SET availability_status_id = :sid WHERE availability_id = :aid"),
                {"sid": avail_open_id, "aid": avail_id_pk},
            )
            s.execute(
                text("UPDATE float_requests SET request_status_id = :sid WHERE request_id = :rid"),
                {"sid": req_open_id, "rid": int(request_id)},
            )
            if split_origin == "REQ_FULL":
                _recombine_req(s, request_id, loc_id, req_date, req_type_id, req_shift)
            elif split_origin == "AVAIL_FULL":
                _recombine_avail(s, avail_id_pk, assigned_opid, req_date, req_shift)
        s.commit()


def get_unmatch_logs() -> list[dict]:
    """Returns all unmatch and conflict-resolution tracking records, newest first."""
    init_db()
    conn = get_connection()
    with conn.session as s:
        res = s.execute(text("SELECT * FROM unmatch_logs ORDER BY unmatched_at DESC, log_id DESC"))
        return _rows_to_dicts(res)
