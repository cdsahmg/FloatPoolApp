import html
import json
import urllib.request
import streamlit as st
from datetime import date

ROLE_OPTIONS = [
    "CLINICALFLOAT",
    "NONCLINICALFLOAT",
    "MANAGER",
    "ADMIN",
]

ROLE_LABELS = {
    "CLINICALFLOAT": "Medical Assistant",
    "NONCLINICALFLOAT": "CSS",
    "MANAGER": "Clinic Manager / Director",
    "ADMIN": "Float Admin",
    "SUPERADMIN": "Super Admin",
}

STAFF_TYPE_LABELS = {
    "Clinical": "Medical Assistant",
    "NonClinical": "CSS",
}

SHIFT_PERIODS = ["Full", "AM", "PM"]

SHIFT_PERIOD_LABELS = {
    "Full": "Full Day",
    "AM": "AM (Half Day)",
    "PM": "PM (Half Day)",
}


def format_staff_type(staff_type: str) -> str:
    return STAFF_TYPE_LABELS.get(staff_type, staff_type)


def format_shift_period(shift_period: str) -> str:
    return SHIFT_PERIOD_LABELS.get(shift_period, shift_period)


APP_URL = "https://ahmgmarfloatschedule.streamlit.app/"


def send_power_automate_notification(
    to_email: str,
    user_name: str,
    event_type: str,
    status: str,
    subject: str,
    message: str,
) -> tuple[bool, str]:
    """
    Posts a notification payload to the configured Power Automate HTTP webhook.
    Returns (sent, reason). Safely no-ops if no webhook URL is configured.
    """
    webhook_url = str(st.secrets.get("notifications", {}).get("power_automate_webhook_url", "")).strip()
    if not webhook_url or not to_email:
        return False, "not_configured"

    safe_msg = html.escape(message.rstrip()).replace("\n", "<br>")
    full_message = (
        f"<p>{safe_msg}</p>"
        f"<p><strong>App Link:</strong> <a href=\"{APP_URL}\">{APP_URL}</a></p>"
        "<br><br>"
        "<p style=\"color:#6b7280; font-size:12px;\"><em>This is an unmonitored inbox, please do not reply.</em></p>"
    )
    payload = json.dumps({
        "to_email": to_email.strip(),
        "user_name": user_name.strip(),
        "event_type": event_type,
        "status": status,
        "subject": subject,
        "message": full_message,
        "app_url": APP_URL,
    }).encode("utf-8")

    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            if 200 <= resp.status < 300:
                return True, "sent"
            return False, f"HTTP {resp.status}"
    except Exception as exc:
        return False, str(exc)


def is_current_month_locked(target_date_str: str, today: date = None) -> bool:
    """
    Returns True if today is the 15th or later of the month and target_date_str
    falls in the current month (or earlier).
    """
    today = today or date.today()
    if today.day < 15:
        return False
    try:
        target = date.fromisoformat(str(target_date_str)[:10])
    except ValueError:
        return False
    return (target.year, target.month) <= (today.year, today.month)


class AuthManager:
    """Role mapping, domain validation, and session-state helpers."""

    @staticmethod
    def map_permission_to_role(role_code: str) -> str | None:
        if role_code == "MANAGER":
            return "Manager"
        if role_code in ("CLINICALFLOAT", "NONCLINICALFLOAT"):
            return "Float"
        if role_code in ("ADMIN", "SUPERADMIN"):
            return "FloatAdmin"
        return None

    @staticmethod
    def get_float_type(role_code: str) -> str | None:
        if role_code == "CLINICALFLOAT":
            return "Clinical"
        if role_code == "NONCLINICALFLOAT":
            return "NonClinical"
        return None

    @staticmethod
    def is_allowed_domain(email: str) -> bool:
        """Checks optional [app].allowed_domain from secrets.toml."""
        allowed = st.secrets.get("app", {}).get("allowed_domain", "").strip().lower()
        if not allowed:
            return True
        if not email or "@" not in email:
            return False
        domain = email.split("@", 1)[1].strip().lower()
        return domain == allowed

    @staticmethod
    def clear_calendar_drafts():
        keys_to_clear = [
            "draft_manager_events",
            "draft_float_events",
            "manager_events",
            "float_events",
            "manager_events_loaded",
            "float_events_loaded",
            "admin_events_loaded",
            "last_manager_action",
            "last_float_action",
            "last_admin_event_click",
            "pending_req_id",
            "pending_req_date",
            "pending_avail_id",
            "pending_avail_date",
            "pending_manager_unmatch_req_id",
            "pending_manager_unmatch_event_id",
            "pending_float_unmatch_req_id",
            "pending_float_unmatch_event_id",
            "pending_admin_unmatch_req_id",
            "pending_admin_unmatch_event_id",
            "current_user_name",
        ]
        for key in keys_to_clear:
            st.session_state.pop(key, None)
