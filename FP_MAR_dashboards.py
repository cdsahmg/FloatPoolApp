import html
import streamlit as st
import pandas as pd
from datetime import date, timedelta
from streamlit_calendar import calendar
from FP_MAR_database import (
    get_requests,
    sync_manager_events,
    get_availability,
    sync_float_events,
    create_match,
    remove_match,
    get_all_locations,
    get_all_user_names,
    get_all_user_permissions,
    get_all_users,
    get_initial_requested_clinics,
    approve_or_reject_user,
    admin_update_user,
    admin_create_user,
    get_pending_profile_changes,
    resolve_profile_change_request,
    add_or_update_location,
    set_location_active,
    seed_test_users,
    seed_demo_data,
    reset_and_reseed_demo_data,
    get_employee_clinic_preferences,
    get_blocked_days,
    add_blocked_day,
    remove_blocked_day,
    get_calendar_notes,
    get_admin_notes,
    create_admin_note,
    delete_admin_note,
    get_unmatch_logs,
)
from FP_MAR_utils import (
    AuthManager,
    ROLE_OPTIONS,
    ROLE_LABELS,
    SHIFT_PERIODS,
    format_staff_type,
    format_shift_period,
    is_current_month_locked,
    send_power_automate_notification,
)


def _sync_calendar_iframe_height():
    """Ensures streamlit-calendar iframes expand to fit all stacked events without clipping."""
    st.html(
        """
        <script>
        (function() {
            function resizeCalendars() {
                try {
                    const iframes = document.querySelectorAll('iframe[title*="calendar"], iframe[src*="streamlit_calendar"]');
                    iframes.forEach(function(iframe) {
                        try {
                            const doc = iframe.contentDocument || (iframe.contentWindow && iframe.contentWindow.document);
                            if (!doc) return;
                            const fc = doc.querySelector('.fc');
                            if (!fc) return;
                            const fcRect = fc.getBoundingClientRect ? fc.getBoundingClientRect().height : 0;
                            const needed = Math.max(
                                Math.ceil(fcRect),
                                fc.scrollHeight || 0,
                                doc.documentElement ? doc.documentElement.scrollHeight : 0,
                                doc.body ? doc.body.scrollHeight : 0
                            );
                            if (needed > 100) {
                                const target = needed + 32;
                                const current = parseInt(iframe.style.height || iframe.getAttribute('height') || '0', 10);
                                if (Math.abs(current - target) > 4) {
                                    iframe.style.height = target + 'px';
                                    iframe.style.minHeight = target + 'px';
                                    iframe.setAttribute('height', String(target));
                                }
                            }
                        } catch (e) {}
                    });
                } catch (e) {}
            }
            resizeCalendars();
            setTimeout(resizeCalendars, 150);
            setTimeout(resizeCalendars, 400);
            setTimeout(resizeCalendars, 900);
            if (!window.__calResizeInterval) {
                window.__calResizeInterval = window.setInterval(resizeCalendars, 500);
            }
        })();
        </script>
        """,
        unsafe_allow_javascript=True,
    )


def _render_calendar_export_button():
    """Renders a client-side button below the calendar to export it as a PNG image."""
    st.html(
        """
        <div style="display:flex; align-items:center; gap:10px; margin:0; padding:2px 0;">
            <button id="exportCalBtn" style="
                background-color: #ffffff;
                color: #31333f;
                border: 1px solid rgba(49, 51, 63, 0.25);
                border-radius: 0.5rem;
                padding: 0.42rem 0.9rem;
                font-family: 'Source Sans Pro', -apple-system, BlinkMacSystemFont, sans-serif;
                font-size: 14px;
                font-weight: 500;
                cursor: pointer;
                transition: border-color 0.15s, color 0.15s;
            ">📸 Export Calendar as Image</button>
            <span id="exportCalStatus" style="
                font-family: 'Source Sans Pro', -apple-system, BlinkMacSystemFont, sans-serif;
                font-size: 13px;
                color: #6b7280;
            "></span>
        </div>
        <script>
        (function() {
            const btn = document.getElementById('exportCalBtn');
            const status = document.getElementById('exportCalStatus');
            if (!btn || btn.dataset.bound) return;
            btn.dataset.bound = '1';
            btn.addEventListener('mouseenter', () => {
                btn.style.borderColor = '#ff4b4b';
                btn.style.color = '#ff4b4b';
            });
            btn.addEventListener('mouseleave', () => {
                btn.style.borderColor = 'rgba(49, 51, 63, 0.25)';
                btn.style.color = '#31333f';
            });

            function loadHtml2Canvas(doc) {
                return new Promise((resolve, reject) => {
                    const win = doc.defaultView;
                    if (win && win.html2canvas) {
                        resolve(win.html2canvas);
                        return;
                    }
                    const script = doc.createElement('script');
                    script.src = 'https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js';
                    script.onload = () => resolve(win.html2canvas);
                    script.onerror = () => reject(new Error('Could not load image exporter.'));
                    doc.head.appendChild(script);
                });
            }

            btn.addEventListener('click', async () => {
                try {
                    const iframes = Array.from(
                        document.querySelectorAll('iframe[title*="calendar"], iframe[src*="streamlit_calendar"]')
                    );
                    const targetIframe = iframes.find(f => f.offsetParent !== null) || iframes[iframes.length - 1];
                    if (!targetIframe) {
                        status.textContent = 'Calendar not found.';
                        return;
                    }
                    const doc = targetIframe.contentDocument || (targetIframe.contentWindow && targetIframe.contentWindow.document);
                    const fc = doc && doc.querySelector('.fc');
                    if (!fc) {
                        status.textContent = 'Calendar is still loading.';
                        return;
                    }
                    btn.disabled = true;
                    status.textContent = 'Generating PNG...';
                    const h2c = await loadHtml2Canvas(doc);
                    const canvas = await h2c(fc, {
                        backgroundColor: '#ffffff',
                        scale: 2,
                        useCORS: true,
                        logging: false,
                        windowWidth: fc.scrollWidth,
                        windowHeight: fc.scrollHeight,
                    });
                    const titleEl = doc.querySelector('.fc-toolbar-title');
                    const rawTitle = titleEl ? titleEl.textContent.trim().replace(/\\s+/g, '_') : 'Calendar';
                    const link = document.createElement('a');
                    link.download = 'Float_Schedule_' + rawTitle + '.png';
                    link.href = canvas.toDataURL('image/png');
                    document.body.appendChild(link);
                    link.click();
                    link.remove();
                    status.textContent = 'Downloaded!';
                    setTimeout(() => { status.textContent = ''; }, 3000);
                } catch (err) {
                    status.textContent = 'Export failed: ' + (err && err.message ? err.message : err);
                } finally {
                    btn.disabled = false;
                }
            });
        })();
        </script>
        """,
        unsafe_allow_javascript=True,
    )


def _show_readonly_toast(message: str):
    """Displays a high-visibility yellow toast warning when Read-Only Mode blocks an edit."""
    st.markdown(
        """
        <style>
        div[data-testid="stToast"] {
            background-color: #FEF08A !important;
            color: #713F12 !important;
            border: 2px solid #CA8A04 !important;
        }
        div[data-testid="stToast"] * {
            color: #713F12 !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.toast(message, icon="⚠️")


CALENDAR_OPTIONS = {
    "headerToolbar": {
        "left": "today prev,next",
        "center": "title",
        "right": "",
    },
    "initialView": "dayGridMonth",
    "selectable": True,
    "weekends": False,
    "fixedWeekCount": False,
    "eventOrder": "sort_order,backgroundColor",
    "height": "auto",
    "contentHeight": "auto",
    "expandRows": True,
}

CALENDAR_CSS = """
    .fc-header-toolbar {
        position: relative !important;
    }
    .fc-toolbar-chunk:nth-child(2) {
        position: absolute !important;
        left: 50% !important;
        transform: translateX(-50%) !important;
    }
    .fc-event {
        height: auto !important;
        white-space: normal !important;
        margin-bottom: 2px !important;
    }
    .fc-event-title {
        white-space: normal !important;
        overflow: visible !important;
        font-size: 0.85em;
    }
    .fc-event-main {
        white-space: normal !important;
        overflow: visible !important;
    }
    .am-slot {
        width: 50% !important;
        margin-right: auto !important;
        margin-left: 0 !important;
    }
    .pm-slot {
        width: 50% !important;
        margin-left: auto !important;
        margin-right: 0 !important;
    }
    .admin-note-event {
        background-color: #ffffff !important;
        color: #000000 !important;
        border: 2px dashed #000000 !important;
    }
    .selected-match-event {
        border: 3px solid #facc15 !important;
        box-shadow: 0 0 0 2px #161616 !important;
        font-weight: 700 !important;
    }
"""


def _show_save_skip_warnings():
    """Displays any skipped-item warnings persisted across the Save rerun."""
    warnings = st.session_state.pop("_save_skip_warnings", None)
    if warnings:
        bullets = "\n".join(f"- {w}" for w in warnings)
        st.warning(f"**Some changes could not be saved because the schedule changed:**\n{bullets}")


def _finish_calendar_save(skipped: list[str], success_msg: str):
    if skipped:
        st.session_state["_save_skip_warnings"] = skipped
        st.toast("Saved, but some items were skipped — see notice above.", icon="⚠️")
    else:
        st.toast(success_msg, icon="✅")


def _matched_bg_color(staff_or_req_type: str) -> str:
    """Returns Green for matched Medical Assistant shifts and Teal for matched CSS shifts."""
    return "#0D9488" if staff_or_req_type == "NonClinical" else "green"


def _format_manager_title(practice_name: str, req_type: str, shift_period: str, status: str, staff_name: str = None) -> str:
    type_label = format_staff_type(req_type)
    shift_suffix = f" · {shift_period}" if shift_period in ("AM", "PM") else ""
    title = f"{practice_name} ({type_label}{shift_suffix})"
    if status == "Filled" and staff_name:
        return f"{title} - {staff_name}"
    if status == "Conflict":
        return f"{title} - Conflict"
    return f"{title} - Open"


def _format_float_title(
    staff_name: str,
    staff_type: str,
    shift_period: str,
    status: str,
    assigned_clinic: str = None,
) -> str:
    type_label = format_staff_type(staff_type)
    shift_suffix = f" · {shift_period}" if shift_period in ("AM", "PM") else ""
    title = f"{staff_name} ({type_label}{shift_suffix})"
    if status == "Conflict":
        return f"{title} - Conflict ({assigned_clinic})" if assigned_clinic else f"{title} - Conflict"
    if status == "Assigned":
        return f"{title} - {assigned_clinic}" if assigned_clinic else f"{title} - Assigned"
    return title


def _shift_classes(shift_period: str, is_clinic: bool = True) -> list[str]:
    if shift_period == "AM":
        return ["am-slot"]
    if shift_period == "PM":
        return ["pm-slot"]
    return []


def _shift_month_iso(base_date: date, delta_months: int) -> str:
    month_idx = base_date.year * 12 + (base_date.month - 1) + delta_months
    yr, mo = divmod(month_idx, 12)
    return date(yr, mo + 1, 1).isoformat()


def _render_month_nav(state_key: str, cal_key_name: str, key_prefix: str):
    """Renders Today / Prev / Next buttons and centered Month Year header, persisting state_key."""
    today_d = date.today()
    disp_str = str(st.session_state.get(state_key) or today_d.replace(day=1).isoformat())[:10]
    try:
        disp_d = date.fromisoformat(disp_str)
    except ValueError:
        disp_d = today_d.replace(day=1)

    nav_l, nav_c, _ = st.columns([1.4, 3.6, 1.4], vertical_alignment="center")
    with nav_l:
        nb1, nb2, nb3 = st.columns([1.5, 1, 1], gap="small")
        with nb1:
            if st.button("Today", key=f"{key_prefix}_nav_today", width="stretch"):
                st.session_state[state_key] = today_d.replace(day=1).isoformat()
                st.session_state[cal_key_name] = st.session_state.get(cal_key_name, 0) + 1
                st.rerun()
        with nb2:
            if st.button("◀", key=f"{key_prefix}_nav_prev", width="stretch"):
                st.session_state[state_key] = _shift_month_iso(disp_d, -1)
                st.session_state[cal_key_name] = st.session_state.get(cal_key_name, 0) + 1
                st.rerun()
        with nb3:
            if st.button("▶", key=f"{key_prefix}_nav_next", width="stretch"):
                st.session_state[state_key] = _shift_month_iso(disp_d, 1)
                st.session_state[cal_key_name] = st.session_state.get(cal_key_name, 0) + 1
                st.rerun()
    with nav_c:
        st.markdown(
            f"<h3 style='text-align: center; margin: 0;'>{disp_d.strftime('%B %Y')}</h3>",
            unsafe_allow_html=True,
        )


def _with_saved_month(options: dict, state_key: str) -> dict:
    saved = st.session_state.get(state_key)
    return {**options, "initialDate": saved} if saved else dict(options)


def _save_viewed_month(calendar_state: dict, state_key: str) -> bool:
    """Saves the currently viewed month from calendar_state and returns True if the month changed."""
    if not calendar_state:
        return False
    prev_val = st.session_state.get(state_key)
    new_val = None
    ds = calendar_state.get("datesSet")
    if isinstance(ds, dict):
        view_start = (ds.get("view") or {}).get("currentStart")
        if view_start:
            new_val = str(view_start)[:10]
        else:
            raw_start = ds.get("start") or ds.get("startStr")
            if raw_start:
                try:
                    mid = date.fromisoformat(str(raw_start)[:10]) + timedelta(days=14)
                    new_val = mid.replace(day=1).isoformat()
                except ValueError:
                    pass
    if not new_val:
        clicked = (
            (calendar_state.get("dateClick") or {}).get("dateStr")
            or (calendar_state.get("dateClick") or {}).get("date")
            or (calendar_state.get("select") or {}).get("start")
            or ((calendar_state.get("eventClick") or {}).get("event") or {}).get("start")
        )
        if clicked and len(str(clicked)) >= 10:
            try:
                new_val = date.fromisoformat(str(clicked)[:10]).replace(day=1).isoformat()
            except ValueError:
                pass
    if new_val:
        st.session_state[state_key] = new_val
        return prev_val is not None and new_val[:7] != str(prev_val)[:7]
    return False


def _build_blocked_events(blocked_days: dict[str, str]) -> list[dict]:
    return [
        {
            "id": f"blocked_{bdate}",
            "title": f"🚫 Blocked: {reason}",
            "start": bdate,
            "backgroundColor": "#4b5563",
            "textColor": "#ffffff",
            "is_blocked": True,
            "sort_order": 1,
        }
        for bdate, reason in blocked_days.items()
    ]


def _build_calendar_note_events(notes: list[dict]) -> list[dict]:
    events = []
    for n in notes:
        if not n.get("START_DATE"):
            continue
        start_str = str(n["START_DATE"])[:10]
        end_str = str(n.get("END_DATE") or start_str)[:10]
        try:
            end_exclusive = (date.fromisoformat(end_str) + timedelta(days=1)).isoformat()
        except ValueError:
            end_exclusive = start_str

        prefix = "📌 " if n.get("IS_PUBLIC") else "🔒 "
        events.append({
            "id": f"note_{n['NOTE_ID']}",
            "note_id": n["NOTE_ID"],
            "title": f"{prefix}{n['NOTE_TEXT']}",
            "start": start_str,
            "end": end_exclusive,
            "allDay": True,
            "backgroundColor": "#ffffff",
            "textColor": "#000000",
            "classNames": ["admin-note-event"],
            "sort_order": 0,
            "is_public": bool(n.get("IS_PUBLIC")),
            "raw_note": n,
        })
    return events


# =====================================================================
# DIALOGS
# =====================================================================

def _reset_calendar_on_dismiss():
    for k in (
        "pending_manager_unmatch_req_id",
        "pending_manager_unmatch_event_id",
        "pending_float_unmatch_req_id",
        "pending_float_unmatch_event_id",
        "pending_admin_unmatch_req_id",
        "pending_admin_unmatch_event_id",
        "pending_nonpref_match",
        "last_manager_action",
        "last_float_action",
        "last_admin_event_click",
        "last_admin_date_click",
    ):
        st.session_state[k] = None
    st.session_state.manager_cal_key = st.session_state.get("manager_cal_key", 0) + 1
    st.session_state.float_cal_key = st.session_state.get("float_cal_key", 0) + 1
    st.session_state.admin_cal_key = st.session_state.get("admin_cal_key", 0) + 1


@st.dialog("Report Conflict", on_dismiss=_reset_calendar_on_dismiss)
def conflict_report_dialog(role_kind: str):
    """Shared conflict-reporting dialog for Manager (Filled) and Float (Assigned) shifts."""
    label = "Filled Request" if role_kind == "manager" else "Assigned Availability"
    st.warning(f"⚠️ **You clicked on a {label}.**")
    st.write("Do you want to report an issue (Conflict) with this assignment?")

    col1, col2 = st.columns([2, 4])
    with col1:
        if st.button("Mark as Conflict", type="primary"):
            if role_kind == "manager":
                event_id = st.session_state.get("pending_manager_unmatch_event_id")
                evt = next((e for e in st.session_state.draft_manager_events if e["id"] == event_id), None)
                if evt:
                    evt["backgroundColor"] = "yellow"
                    evt["textColor"] = "black"
                    evt["status"] = "Conflict"
                    evt["title"] = _format_manager_title(
                        evt["practice_name"], evt["req_type"], evt.get("shift_period", "Full"), "Conflict"
                    )
                st.session_state.pending_manager_unmatch_req_id = None
                st.session_state.pending_manager_unmatch_event_id = None
                st.session_state.last_manager_action = None
                st.session_state.manager_cal_key = st.session_state.get("manager_cal_key", 0) + 1
            else:
                event_id = st.session_state.get("pending_float_unmatch_event_id")
                evt = next((e for e in st.session_state.draft_float_events if e["id"] == event_id), None)
                if evt:
                    evt["backgroundColor"] = "yellow"
                    evt["textColor"] = "black"
                    evt["status"] = "Conflict"
                    evt["title"] = _format_float_title(
                        evt["staff_name"], evt["staff_type"], evt.get("shift_period", "Full"), "Conflict"
                    )
                st.session_state.pending_float_unmatch_req_id = None
                st.session_state.pending_float_unmatch_event_id = None
                st.session_state.last_float_action = None
                st.session_state.float_cal_key = st.session_state.get("float_cal_key", 0) + 1

            st.toast("Marked as Conflict. Click 'Save Changes' to persist.", icon="⚠️")
            st.rerun()

    with col2:
        if st.button("Nevermind"):
            if role_kind == "manager":
                st.session_state.pending_manager_unmatch_req_id = None
                st.session_state.pending_manager_unmatch_event_id = None
                st.session_state.last_manager_action = None
                st.session_state.manager_cal_key = st.session_state.get("manager_cal_key", 0) + 1
            else:
                st.session_state.pending_float_unmatch_req_id = None
                st.session_state.pending_float_unmatch_event_id = None
                st.session_state.last_float_action = None
                st.session_state.float_cal_key = st.session_state.get("float_cal_key", 0) + 1
            st.rerun()


@st.dialog("Unmatch Assignment", on_dismiss=_reset_calendar_on_dismiss)
def admin_unmatch_dialog(
    staff_name: str,
    clinic_name: str,
    date_str: str,
    req_type: str = "Clinical",
    clinic_conflict: bool = False,
    staff_conflict: bool = False,
):
    st.warning("⚠️ **You clicked on a Matched Assignment.**")
    role_short = "MA" if req_type == "Clinical" else "CSS"

    if clinic_conflict:
        st.info(f"**{clinic_name}** is no longer requesting **{role_short}** coverage for this day.")
    if staff_conflict:
        st.info(f"**{staff_name}** is no longer available for **{date_str}** as previously reported.")

    st.write(
        f"Are you sure you want to remove **{staff_name}** from the assignment at "
        f"**{clinic_name}** on **{date_str}**?"
    )

    if clinic_conflict or staff_conflict:
        st.caption(
            "Unmatching will remove the original request or availability from whoever reported the conflict, "
            "while the other party returns to Open/Available."
        )

    st.markdown("**Reason for un-matching**")
    if clinic_conflict and not staff_conflict:
        reason_options = ["Clinic Request", "Admin Decision"]
    elif staff_conflict and not clinic_conflict:
        reason_options = ["Availability Change", "Employee Sick"]
    elif clinic_conflict and staff_conflict:
        reason_options = ["Clinic Request", "Availability Change", "Employee Sick", "Admin Decision"]
    else:
        reason_options = ["Admin Decision", "Clinic Request", "Employee Sick"]

    btn_cols = st.columns(len(reason_options) + 1)
    for idx, reason_label in enumerate(reason_options):
        with btn_cols[idx]:
            if st.button(
                reason_label,
                type="primary" if idx == 0 else "secondary",
                width="stretch",
                key=f"unmatch_reason_{idx}",
            ):
                db_id = st.session_state.get("pending_admin_unmatch_req_id")
                admin_opid = st.session_state.get("current_user_opid", "ADMIN")
                remove_match(db_id, reason=reason_label, unmatched_by_opid=admin_opid)
                st.session_state.pending_admin_unmatch_req_id = None
                st.session_state.pending_admin_unmatch_event_id = None
                st.session_state.pop("admin_events_loaded", None)
                st.session_state.pop("data_tab_requests", None)
                st.session_state.admin_cal_key = st.session_state.get("admin_cal_key", 0) + 1
                st.toast(f"Unmatched ({reason_label}).", icon="✅")
                st.rerun()

    with btn_cols[-1]:
        if st.button("Cancel", width="stretch", key="unmatch_reason_cancel"):
            st.session_state.pending_admin_unmatch_req_id = None
            st.session_state.pending_admin_unmatch_event_id = None
            st.session_state.last_admin_event_click = None
            st.session_state.admin_cal_key = st.session_state.get("admin_cal_key", 0) + 1
            st.rerun()


@st.dialog("Non-Preferred Clinic Warning", on_dismiss=_reset_calendar_on_dismiss)
def non_preferred_match_dialog(match_info: dict):
    st.warning(
        f"⚠️ **{match_info['practice_name']}** is listed as a **non-preferred clinic** "
        f"for **{match_info['staff_name']}**."
    )
    st.write("Do you want to proceed with this match anyway or discard it?")
    col1, col2 = st.columns([2, 3])
    with col1:
        if st.button("Match Anyway", type="primary"):
            try:
                create_match(
                    match_info["req_db_id"],
                    match_info["staff_opid"],
                    match_info["admin_opid"],
                    availability_id=match_info["avail_db_id"],
                )
                st.toast(
                    f"Matched {match_info['staff_name']} to {match_info['practice_name']}.",
                    icon="✅",
                )
            except ValueError as exc:
                st.toast(f"{exc} Refreshing schedule...", icon="⚠️")
            st.session_state.pop("pending_nonpref_match", None)
            st.session_state.pop("admin_events_loaded", None)
            st.session_state.admin_cal_key = st.session_state.get("admin_cal_key", 0) + 1
            st.rerun()
    with col2:
        if st.button("Discard Match"):
            st.session_state.pop("pending_nonpref_match", None)
            st.session_state.admin_cal_key = st.session_state.get("admin_cal_key", 0) + 1
            st.rerun()


@st.dialog("Add Calendar Note", on_dismiss=_reset_calendar_on_dismiss)
def admin_calendar_note_dialog(default_start: str, default_end: str = None):
    admin_opid = st.session_state.get("current_user_opid", "ADMIN")
    start_val = date.fromisoformat(default_start[:10])
    end_val = date.fromisoformat((default_end or default_start)[:10])
    if end_val < start_val:
        end_val = start_val

    visibility = st.radio("Visibility", ["Admin Only", "Public (Visible to All)"], horizontal=True)
    note_text = st.text_area("Note to Display on Calendar", placeholder="e.g., Training day / Clinic staffing note")
    c1, c2 = st.columns(2)
    with c1:
        start_d = st.date_input("Start Date", value=start_val)
    with c2:
        end_d = st.date_input("End Date", value=end_val)

    b1, b2 = st.columns([2, 3])
    with b1:
        if st.button("Save Note", type="primary"):
            if not note_text.strip():
                st.error("Please enter note text.")
            elif end_d < start_d:
                st.error("End Date cannot be before Start Date.")
            else:
                create_admin_note(
                    scope="General",
                    note_text=note_text,
                    created_by_opid=admin_opid,
                    is_public=(visibility == "Public (Visible to All)"),
                    show_on_calendar=True,
                    start_date=str(start_d),
                    end_date=str(end_d),
                )
                st.session_state.admin_cal_key = st.session_state.get("admin_cal_key", 0) + 1
                st.toast("Calendar note added.", icon="📌")
                st.rerun()
    with b2:
        if st.button("Cancel"):
            _reset_calendar_on_dismiss()
            st.rerun()


@st.dialog("Calendar Note", on_dismiss=_reset_calendar_on_dismiss)
def admin_manage_note_dialog(note: dict):
    vis_label = "Public (Visible to All)" if note.get("IS_PUBLIC") else "Admin Only"
    st.write(f"**Visibility:** {vis_label}")
    st.write(f"**Dates:** {str(note.get('START_DATE'))[:10]} → {str(note.get('END_DATE') or note.get('START_DATE'))[:10]}")
    st.info(note["NOTE_TEXT"])

    b1, b2 = st.columns([2, 3])
    with b1:
        if st.button("Delete Note", type="primary"):
            delete_admin_note(note["NOTE_ID"])
            st.session_state.admin_cal_key = st.session_state.get("admin_cal_key", 0) + 1
            st.toast("Calendar note deleted.", icon="🗑️")
            st.rerun()
    with b2:
        if st.button("Close"):
            _reset_calendar_on_dismiss()
            st.rerun()


# =====================================================================
# MANAGER DASHBOARD
# =====================================================================

def _handle_manager_event_toggle(event: dict, current_action: str):
    status = event.get("status", "Open")
    if status == "Filled":
        st.session_state.pending_manager_unmatch_req_id = event["db_id"]
        st.session_state.pending_manager_unmatch_event_id = event["id"]
        st.session_state.last_manager_action = current_action
        conflict_report_dialog("manager")
    elif status == "Conflict":
        event["backgroundColor"] = _matched_bg_color(event.get("req_type", "Clinical"))
        event["textColor"] = ""
        event["status"] = "Filled"
        s_name = event.get("staff_name", "Unknown")
        event["title"] = _format_manager_title(
            event["practice_name"], event["req_type"], event.get("shift_period", "Full"), "Filled", s_name
        )
        st.toast("Conflict resolved. Don't forget to save changes.", icon="✅")
        st.session_state.last_manager_action = current_action
        st.session_state.manager_cal_key += 1
        st.rerun()
    else:
        st.session_state.draft_manager_events = [
            e for e in st.session_state.draft_manager_events if e.get("id") != event["id"]
        ]
        st.session_state.last_manager_action = current_action
        st.session_state.manager_cal_key += 1
        st.rerun()


def _render_manager_instructions():
    st.subheader("Clinic Manager / Director Guide")
    st.info(
        "**Quick Tip:** The calendar starts in **Read-Only Mode** so you can browse safely without accidental clicks. "
        "Whenever you're ready to add or change requests, turn **Read-Only Mode** off above the calendar."
    )
    st.markdown(
        """
        ### 1. Requesting Float Coverage
        1. Turn off **Read-Only Mode**.
        2. Choose your **Clinic**, **Float Position Needed** (*Medical Assistant* or *CSS*), **Shift Length** (*Full Day*, *AM*, or *PM*), and **Staff Needed** (`1`, `2`, or `3`).
        3. **Click any open weekday** on the calendar to add that many requests *(up to 3 per day for the same role & shift)*.
        4. Click **Save Changes** in the top-right of the calendar to submit your requests.

        ### 2. Removing an Open Request
        - Click an individual **Red** or **Orange** block to remove just that slot, then click **Save Changes**.

        ### 3. What the Colors Mean
        - 🔴 **Red**: Open **Medical Assistant** request (waiting to be filled)
        - 🟠 **Orange**: Open **CSS** request (waiting to be filled)
        - 🟢 **Green**: Filled **Medical Assistant** shift *(shows the assigned employee's name)*
        - 🟦 **Teal**: Filled **CSS** shift *(shows the assigned employee's name)*
        - 🟡 **Yellow**: Conflict reported *(waiting on Float Admin to review)*
        - **Left Half / Right Half**: AM (morning) / PM (afternoon) half-day shift
        - `🚫 Blocked`: Day closed/blocked by Admin (cannot be requested)
        - `📌` **White Box**: Announcement or note from Admin

        ### 4. Canceling a Filled Shift (Reporting a Conflict)
        - Once a shift is **Filled** (**Green** or **Teal**), it cannot be deleted directly because an employee is already scheduled.
        - **If your clinic no longer needs that shift:** Click the filled block → choose **Mark as Conflict** → click **Save Changes**. The block turns **Yellow** to alert the Float Admin.
        - **What happens next:** When the Admin processes the conflict, your clinic's request is removed and the employee is freed up for other clinics.
        - **Clicked by mistake?** Before the Admin removes it, click the **Yellow** block again to switch it back to Filled, then click **Save Changes**.

        ### 5. Helpful Reminders
        - **15th of the Month Cutoff:** Starting on the **15th**, new requests cannot be added for the current month *(future months stay open)*. You can still remove Open requests or report Conflicts for the current month.
        - **Need another clinic?** Click **My Profile** at the bottom right of the page to request access to additional clinics.
        - **Save a copy:** Click **📸 Export Calendar as Image** below the calendar to download a PNG image.
        """
    )


def manager_dashboard():
    st.header("Manager Dashboard")
    mgr_view = st.segmented_control(
        "Manager View",
        options=["Calendar", "Instructions"],
        default="Calendar",
        label_visibility="collapsed",
        key="mgr_view_control",
    )
    if mgr_view == "Instructions":
        _render_manager_instructions()
        return

    current_opid = st.session_state.get("current_user_opid", "Unknown OPID")
    all_locations = get_all_locations()
    user_names = get_all_user_names()
    approved_ids = st.session_state.get("approved_clinic_ids", [])

    # Scope strictly to the manager's approved, active clinics
    locations = {lid: all_locations[lid] for lid in approved_ids if lid in all_locations}

    if not locations:
        st.warning(
            "You do not have any approved clinics assigned yet. "
            "Use **My Profile** at the bottom right to request clinic access."
        )
        return

    location_names = list(locations.values())
    default_loc_id = st.session_state.get("user_location_id")
    if default_loc_id not in locations:
        default_loc_id = next(iter(locations.keys()))
        st.session_state.user_location_id = default_loc_id

    default_loc_name = locations[default_loc_id]
    default_idx = location_names.index(default_loc_name)

    col_loc1, col_loc2, col_loc3, col_loc4 = st.columns([2, 1.5, 1.5, 1])
    with col_loc1:
        selected_loc_name = st.selectbox("Select Clinic to Manage", options=location_names, index=default_idx)
        new_loc_id = next((lid for lid, name in locations.items() if name == selected_loc_name), default_loc_id)
        if new_loc_id != st.session_state.get("user_location_id"):
            st.session_state.user_location_id = new_loc_id
            st.session_state.pop("manager_events_loaded", None)
            st.rerun()

    with col_loc2:
        req_type = st.selectbox(
            "Float Position Needed",
            options=["Clinical", "NonClinical"],
            format_func=format_staff_type,
        )

    with col_loc3:
        shift_period = st.selectbox(
            "Shift Length",
            options=SHIFT_PERIODS,
            format_func=format_shift_period,
        )

    with col_loc4:
        if st.session_state.pop("_reset_mgr_req_count", False):
            st.session_state["mgr_req_count"] = 1
        req_count = st.selectbox("Staff Needed", options=[1, 2, 3], index=0, key="mgr_req_count")

    location_id = st.session_state.user_location_id
    practice_name = locations[location_id]

    if "manager_events_loaded" not in st.session_state:
        db_requests = get_requests(location_id=location_id)
        events = []
        for r in db_requests:
            status = r["STATUS"]
            r_shift = r.get("SHIFT_PERIOD", "Full")
            r_slot = int(r.get("SLOT_INDEX", 1))
            assigned_opid = r.get("ASSIGNED_OPID")
            staff_name = user_names.get(str(assigned_opid), f"OPID {assigned_opid}") if assigned_opid else None

            bg_color = "red" if r["REQUEST_TYPE"] == "Clinical" else "orange"
            if status == "Filled":
                bg_color = _matched_bg_color(r["REQUEST_TYPE"])
            elif status == "Conflict":
                bg_color = "yellow"

            p_name = locations.get(r["LOCATION_ID"], f"Location {r['LOCATION_ID']}")
            title = _format_manager_title(p_name, r["REQUEST_TYPE"], r_shift, status, staff_name)

            events.append({
                "id": f"evt_m_{r['REQUEST_DATE']}_{r['LOCATION_ID']}_{r['REQUEST_TYPE']}_{r_shift}_{r_slot}",
                "title": title,
                "start": str(r["REQUEST_DATE"]),
                "backgroundColor": bg_color,
                "textColor": "black" if bg_color == "yellow" else "",
                "classNames": _shift_classes(r_shift),
                "location_id": r["LOCATION_ID"],
                "practice_name": p_name,
                "req_type": r["REQUEST_TYPE"],
                "shift_period": r_shift,
                "slot_index": r_slot,
                "status": status,
                "assigned_opid": assigned_opid,
                "staff_name": staff_name,
                "created_by_opid": r["CREATED_BY_OPID"],
                "db_id": r["REQUEST_ID"],
            })

        st.session_state.manager_events = events
        st.session_state.manager_events_loaded = True
        st.session_state.draft_manager_events = [dict(e) for e in events]

    st.caption(
        f"Click on a date to add **{req_count} × {format_shift_period(shift_period)}** request(s) for "
        f"**{practice_name} ({format_staff_type(req_type)})** (max 3/day)."
    )
    st.markdown(
        "🔴 **Medical Assistant (Open)** = Red &nbsp;&nbsp;|&nbsp;&nbsp; 🟠 **CSS (Open)** = Orange &nbsp;&nbsp;|&nbsp;&nbsp; "
        "🟢 **Filled MA** = Green &nbsp;&nbsp;|&nbsp;&nbsp; 🟦 **Filled CSS** = Teal &nbsp;&nbsp;|&nbsp;&nbsp; "
        "🟡 **Conflict** = Yellow &nbsp;&nbsp;|&nbsp;&nbsp; **Left/Right Half** = AM / PM"
    )

    if date.today().day >= 15:
        st.info(
            "Cutoff Notice (15th or later): Adding new requests for the current month is locked. "
            "You may still remove existing requests or report conflicts for the current month, or add requests for future months."
        )

    _show_save_skip_warnings()
    if st.session_state.manager_events != st.session_state.draft_manager_events:
        st.info("You have unsaved changes. Click 'Save Changes' to apply them.")

    mgr_read_only = st.toggle("Read-Only Mode", value=True, key="mgr_read_only")

    if "manager_cal_key" not in st.session_state:
        st.session_state.manager_cal_key = 0

    today_mgr = date.today()
    mgr_disp_str = str(st.session_state.get("mgr_cal_initial_date") or today_mgr.replace(day=1).isoformat())[:10]
    try:
        mgr_disp_d = date.fromisoformat(mgr_disp_str)
    except ValueError:
        mgr_disp_d = today_mgr.replace(day=1)

    nav_l, nav_c, col_s1, col_s2 = st.columns([1.8, 3.2, 1.1, 1.1], vertical_alignment="center")
    with nav_l:
        nb1, nb2, nb3 = st.columns([1.5, 1, 1], gap="small")
        with nb1:
            if st.button("Today", key="mgr_nav_today", width="stretch"):
                st.session_state.mgr_cal_initial_date = today_mgr.replace(day=1).isoformat()
                st.session_state.manager_cal_key += 1
                st.rerun()
        with nb2:
            if st.button("◀", key="mgr_nav_prev", width="stretch"):
                st.session_state.mgr_cal_initial_date = _shift_month_iso(mgr_disp_d, -1)
                st.session_state.manager_cal_key += 1
                st.rerun()
        with nb3:
            if st.button("▶", key="mgr_nav_next", width="stretch"):
                st.session_state.mgr_cal_initial_date = _shift_month_iso(mgr_disp_d, 1)
                st.session_state.manager_cal_key += 1
                st.rerun()
    with nav_c:
        st.markdown(
            f"<h3 style='text-align: center; margin: 0;'>{mgr_disp_d.strftime('%B %Y')}</h3>",
            unsafe_allow_html=True,
        )
    with col_s1:
        if st.button("Save Changes", type="primary", width="stretch", disabled=mgr_read_only):
            removed_ids = {e["id"] for e in st.session_state.manager_events} - {e["id"] for e in st.session_state.draft_manager_events}
            st.session_state.manager_events = [dict(e) for e in st.session_state.draft_manager_events]
            skipped = sync_manager_events(st.session_state.manager_events, location_id, removed_ids=removed_ids)
            st.session_state.pop("manager_events_loaded", None)
            st.session_state.pop("data_tab_requests", None)
            _finish_calendar_save(skipped, "Changes saved to Supabase!")
            st.rerun()
    with col_s2:
        if st.button("Cancel Changes", width="stretch", disabled=mgr_read_only):
            st.session_state.draft_manager_events = [dict(e) for e in st.session_state.manager_events]
            st.session_state.last_manager_action = None
            st.session_state.manager_cal_key += 1
            st.toast("Changes discarded.", icon="↩️")
            st.rerun()

    _show_save_skip_warnings()
    blocked_days = get_blocked_days()
    public_notes = get_calendar_notes(public_only=True)
    filtered_events = [
        dict(e, sort_order=(2 if e.get("req_type") == "Clinical" else 3) if e.get("status") == "Filled" else 4)
        for e in st.session_state.draft_manager_events
        if e.get("location_id") == location_id
    ]
    filtered_events.extend(_build_blocked_events(blocked_days))
    filtered_events.extend(_build_calendar_note_events(public_notes))

    mgr_cal_options = _with_saved_month(
        {**CALENDAR_OPTIONS, "headerToolbar": False, "selectable": not mgr_read_only},
        "mgr_cal_initial_date",
    )
    calendar_state = calendar(
        events=filtered_events,
        options=mgr_cal_options,
        custom_css=CALENDAR_CSS,
        key=f"manager_calendar_{st.session_state.manager_cal_key}_{location_id}_{mgr_read_only}",
    )
    _sync_calendar_iframe_height()
    _render_calendar_export_button()
    if _save_viewed_month(calendar_state, "mgr_cal_initial_date"):
        st.session_state.manager_cal_key += 1
        st.rerun()

    selected_date_str = None
    if calendar_state:
        if calendar_state.get("dateClick"):
            selected_date_str = calendar_state["dateClick"].get("dateStr") or calendar_state["dateClick"].get("date")
        elif calendar_state.get("select"):
            selected_date_str = calendar_state["select"].get("start")

    if selected_date_str:
        selected_date_str = selected_date_str[:10]
        last_action = st.session_state.get("last_manager_action")
        current_action = f"dateClick_{selected_date_str}_{location_id}_{req_type}_{shift_period}_{req_count}"

        if last_action != current_action:
            if mgr_read_only:
                st.session_state.last_manager_action = current_action
                _show_readonly_toast("Read-Only Mode is enabled. Turn it off to add or edit requests.")
            elif selected_date_str in blocked_days:
                st.session_state.last_manager_action = current_action
                st.toast(f"{selected_date_str} is blocked by Admin: {blocked_days[selected_date_str]}", icon="🚫")
            elif is_current_month_locked(selected_date_str):
                st.session_state.last_manager_action = current_action
                st.toast(
                    f"Cutoff reached (15th+): New requests cannot be added for {selected_date_str}. "
                    "You can still remove existing requests or add requests for future months.",
                    icon="📅",
                )
            else:
                same_day_events = [
                    e for e in st.session_state.draft_manager_events
                    if e["start"] == selected_date_str
                    and e.get("location_id") == location_id
                    and e.get("req_type") == req_type
                    and e.get("shift_period", "Full") == shift_period
                ]
                used_slots = {int(e.get("slot_index", 1)) for e in same_day_events}
                available_slots = [s for s in (1, 2, 3) if s not in used_slots]
                to_add = available_slots[:req_count]

                if not to_add:
                    st.session_state.last_manager_action = current_action
                    st.toast("Maximum of 3 requests per day for this type and shift already reached.", icon="ℹ️")
                else:
                    bg_color = "red" if req_type == "Clinical" else "orange"
                    for slot_idx in to_add:
                        st.session_state.draft_manager_events.append({
                            "title": _format_manager_title(practice_name, req_type, shift_period, "Open"),
                            "start": selected_date_str,
                            "backgroundColor": bg_color,
                            "classNames": _shift_classes(shift_period),
                            "location_id": location_id,
                            "practice_name": practice_name,
                            "req_type": req_type,
                            "shift_period": shift_period,
                            "slot_index": slot_idx,
                            "status": "Open",
                            "assigned_opid": None,
                            "staff_name": None,
                            "created_by_opid": current_opid,
                            "id": f"evt_m_{selected_date_str}_{location_id}_{req_type}_{shift_period}_{slot_idx}",
                        })
                    st.session_state.last_manager_action = current_action
                    st.session_state.manager_cal_key += 1
                    if req_count != 1:
                        st.session_state["_reset_mgr_req_count"] = True
                    st.rerun()

    if calendar_state and calendar_state.get("eventClick"):
        event_id = calendar_state["eventClick"]["event"]["id"]
        last_action = st.session_state.get("last_manager_action")
        current_action = f"eventClick_{event_id}"

        if last_action != current_action:
            if event_id.startswith("blocked_"):
                bdate = event_id.replace("blocked_", "", 1)
                st.session_state.last_manager_action = current_action
                st.toast(f"{bdate} is blocked by Admin: {blocked_days.get(bdate, 'Blocked')}", icon="🚫")
            elif event_id.startswith("note_"):
                st.session_state.last_manager_action = current_action
                st.toast(calendar_state["eventClick"]["event"].get("title", "Admin Note"), icon="📌")
            elif mgr_read_only:
                st.session_state.last_manager_action = current_action
                _show_readonly_toast("Read-Only Mode is enabled. Turn it off to make changes.")
            else:
                evt = next((e for e in st.session_state.draft_manager_events if e["id"] == event_id), None)
                if evt:
                    _handle_manager_event_toggle(evt, current_action)


# =====================================================================
# FLOAT DASHBOARD
# =====================================================================

def _handle_float_event_toggle(event: dict, current_action: str):
    status = event.get("status")
    if status == "Assigned":
        st.session_state.pending_float_unmatch_req_id = event.get("matched_req_id")
        st.session_state.pending_float_unmatch_event_id = event["id"]
        st.session_state.last_float_action = current_action
        conflict_report_dialog("float")
    elif status == "Conflict":
        event["backgroundColor"] = _matched_bg_color(event.get("staff_type", "Clinical"))
        event["textColor"] = "white"
        event["status"] = "Assigned"
        event["title"] = _format_float_title(
            event["staff_name"],
            event["staff_type"],
            event.get("shift_period", "Full"),
            "Assigned",
            assigned_clinic=event.get("assigned_clinic"),
        )
        st.toast("Conflict resolved. Don't forget to save changes.", icon="✅")
        st.session_state.last_float_action = current_action
        st.session_state.float_cal_key += 1
        st.rerun()
    else:
        st.session_state.draft_float_events = [
            e for e in st.session_state.draft_float_events if e.get("id") != event["id"]
        ]
        st.session_state.last_float_action = current_action
        st.session_state.float_cal_key += 1
        st.rerun()


def _render_float_instructions(role_short: str):
    st.subheader(f"Float Staff Guide ({role_short})")
    st.info(
        "**Quick Tip:** The calendar starts in **Read-Only Mode** so you can check your schedule without accidental edits. "
        "Turn **Read-Only Mode** off whenever you want to add or remove availability."
    )
    st.markdown(
        f"""
        ### 1. Submitting Your Availability
        1. Turn off **Read-Only Mode**.
        2. Pick your **Shift Length** (*Full Day*, *AM (Half Day)*, or *PM (Half Day)*).
        3. **Click any weekday** on the calendar to mark yourself available *(click an available block again to remove it)*.
        4. Click **Save Changes** to send your availability to the Float Admin.

        ### 2. What the Colors Mean
        - 🔵 **Blue** / 🟣 **Purple**: Your **Available** shifts (not yet assigned to a clinic)
        - 🟢 **Green** (MA) / 🟦 **Teal** (CSS): **Assigned** — shows the **Clinic Name** you are scheduled to cover
        - 🟡 **Yellow**: Conflict reported *(waiting on Float Admin to review)*
        - **Left Half / Right Half**: AM (morning) / PM (afternoon) half-day shift
        - `🚫 Blocked`: Day blocked by Admin (unavailable)
        - `📌` **White Box**: Announcement or note from Admin

        ### 3. If You Can No Longer Work an Assigned Shift
        - Once a shift is **Assigned** (**Green** or **Teal**), it cannot be deleted directly.
        - Click the assigned shift → choose **Mark as Conflict** → click **Save Changes**. It turns **Yellow** to notify the Float Admin.
        - **What happens next:** When the Admin processes the conflict, your availability for that shift is removed and the clinic's request reopens so someone else can be assigned.
        - **Clicked by mistake?** Before the Admin removes it, click the **Yellow** block again to switch it back to Assigned, then click **Save Changes**.

        ### 4. Helpful Reminders
        - **15th of the Month Cutoff:** Starting on the **15th**, availability for the current month is locked and cannot be added, edited, or removed *(future months stay open)*. Contact a Float Admin if an urgent change is needed.
        - **Save a copy:** Click **📸 Export Calendar as Image** below the calendar to download a PNG image.
        """
    )


def float_dashboard():
    st.header("Float Staff Dashboard")

    current_opid = st.session_state.get("current_user_opid", "Unknown OPID")
    user_type = st.session_state.get("user_type", "Clinical")
    current_name = st.session_state.get("current_user_name", f"User {current_opid}")
    role_short = "MA" if user_type == "Clinical" else "CSS"

    flt_view = st.segmented_control(
        "Float View",
        options=["Calendar", "Instructions"],
        default="Calendar",
        label_visibility="collapsed",
        key="flt_view_control",
    )
    if flt_view == "Instructions":
        _render_float_instructions(role_short)
        return

    locations = get_all_locations(include_inactive=True)

    if "float_events_loaded" not in st.session_state:
        db_avail = get_availability(opid=current_opid)
        events = []
        for a in db_avail:
            bg_color = "blue" if user_type == "Clinical" else "purple"
            status = a["STATUS"]
            a_shift = a.get("SHIFT_PERIOD", "Full")
            assigned_loc_id = a.get("ASSIGNED_LOCATION_ID")
            assigned_clinic = locations.get(int(assigned_loc_id)) if assigned_loc_id is not None else None
            if status == "Assigned":
                bg_color = _matched_bg_color(user_type)
            elif status == "Conflict":
                bg_color = "yellow"

            title = _format_float_title(current_name, user_type, a_shift, status, assigned_clinic=assigned_clinic)

            events.append({
                "id": f"evt_{a['AVAILABLE_DATE']}_{a['OPID']}_{a_shift}",
                "title": title,
                "start": str(a["AVAILABLE_DATE"]),
                "backgroundColor": bg_color,
                "textColor": "black" if bg_color == "yellow" else "white",
                "classNames": _shift_classes(a_shift, is_clinic=False),
                "staff_type": user_type,
                "shift_period": a_shift,
                "status": status,
                "opid": str(a["OPID"]),
                "staff_name": current_name,
                "assigned_clinic": assigned_clinic,
                "matched_req_id": a.get("MATCHED_REQ_ID"),
                "db_id": a["AVAILABILITY_ID"],
            })

        st.session_state.float_events = events
        st.session_state.float_events_loaded = True
        st.session_state.draft_float_events = [dict(e) for e in events]

    st.subheader(f"Availability Calendar for: {current_name} ({role_short})")

    col_sh, col_ro, _ = st.columns([2.2, 1.5, 3.5], vertical_alignment="bottom")
    with col_sh:
        shift_period = st.selectbox(
            "Shift Length",
            options=SHIFT_PERIODS,
            format_func=format_shift_period,
        )
    with col_ro:
        flt_read_only = st.toggle("Read-Only Mode", value=True, key="flt_read_only")

    st.caption(f"Click on a date to toggle your **{format_shift_period(shift_period)}** availability (Available ↔ Off).")

    if date.today().day >= 15:
        st.info(
            "Cutoff Notice (15th or later): Changes to your availability for the current month are locked. "
            "You can still submit or edit availability for future months."
        )

    _show_save_skip_warnings()
    if st.session_state.float_events != st.session_state.draft_float_events:
        st.info("You have unsaved changes. Click 'Save Changes' to apply them.")

    st.markdown(
        """
        <style>
        .st-key-flt_cal_actions {
            margin-bottom: -48px;
            position: relative;
            z-index: 20;
            pointer-events: none;
        }
        .st-key-flt_cal_actions button {
            pointer-events: auto;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    with st.container(key="flt_cal_actions"):
        _, col_s1, col_s2 = st.columns([5.2, 1.1, 1.1], vertical_alignment="center")
        with col_s1:
            if st.button("Save Changes", type="primary", width="stretch", disabled=flt_read_only):
                removed_ids = {e["id"] for e in st.session_state.float_events} - {e["id"] for e in st.session_state.draft_float_events}
                st.session_state.float_events = [dict(e) for e in st.session_state.draft_float_events]
                skipped = sync_float_events(st.session_state.float_events, current_opid, removed_ids=removed_ids)
                st.session_state.pop("float_events_loaded", None)
                _finish_calendar_save(skipped, "Changes saved to Supabase!")
                st.rerun()
        with col_s2:
            if st.button("Cancel Changes", width="stretch", disabled=flt_read_only):
                st.session_state.draft_float_events = [dict(e) for e in st.session_state.float_events]
                st.session_state.last_float_action = None
                st.session_state.float_cal_key = st.session_state.get("float_cal_key", 0) + 1
                st.toast("Changes discarded.", icon="↩️")
                st.rerun()

    _show_save_skip_warnings()
    blocked_days = get_blocked_days()
    public_notes = get_calendar_notes(public_only=True)
    user_events = [dict(e) for e in st.session_state.draft_float_events if str(e.get("opid")) == str(current_opid)]
    for e in user_events:
        e["sort_order"] = 2
    user_events.extend(_build_blocked_events(blocked_days))
    user_events.extend(_build_calendar_note_events(public_notes))
    if "float_cal_key" not in st.session_state:
        st.session_state.float_cal_key = 0

    flt_cal_options = _with_saved_month({**CALENDAR_OPTIONS, "selectable": not flt_read_only}, "flt_cal_initial_date")
    calendar_state = calendar(
        events=user_events,
        options=flt_cal_options,
        custom_css=CALENDAR_CSS,
        callbacks=["dateClick", "eventClick", "select", "datesSet"],
        key=f"float_calendar_{st.session_state.float_cal_key}_{current_opid}_{flt_read_only}",
    )
    _sync_calendar_iframe_height()
    _render_calendar_export_button()
    if _save_viewed_month(calendar_state, "flt_cal_initial_date"):
        st.session_state.float_cal_key += 1
        st.rerun()

    selected_date_str = None
    if calendar_state:
        if calendar_state.get("dateClick"):
            selected_date_str = calendar_state["dateClick"].get("dateStr") or calendar_state["dateClick"].get("date")
        elif calendar_state.get("select"):
            selected_date_str = calendar_state["select"].get("start")

    if selected_date_str:
        selected_date_str = selected_date_str[:10]
        last_action = st.session_state.get("last_float_action")
        current_action = f"dateClick_{selected_date_str}_{shift_period}"

        if last_action != current_action:
            if flt_read_only:
                st.session_state.last_float_action = current_action
                _show_readonly_toast("Read-Only Mode is enabled. Turn it off to add or edit availability.")
            elif selected_date_str in blocked_days:
                st.session_state.last_float_action = current_action
                st.toast(f"{selected_date_str} is blocked by Admin: {blocked_days[selected_date_str]}", icon="🚫")
            elif is_current_month_locked(selected_date_str):
                st.session_state.last_float_action = current_action
                st.toast(
                    f"Cutoff reached (15th+): Availability changes are locked for {selected_date_str}. "
                    "You can still update future months.",
                    icon="📅",
                )
            else:
                existing = next(
                    (
                        e for e in st.session_state.draft_float_events
                        if e["start"] == selected_date_str
                        and str(e.get("opid")) == str(current_opid)
                        and e.get("shift_period", "Full") == shift_period
                    ),
                    None,
                )
                if existing is not None:
                    _handle_float_event_toggle(existing, current_action)
                else:
                    bg_color = "blue" if user_type == "Clinical" else "purple"
                    st.session_state.draft_float_events.append({
                        "title": _format_float_title(current_name, user_type, shift_period, "Available"),
                        "start": selected_date_str,
                        "backgroundColor": bg_color,
                        "textColor": "white",
                        "classNames": _shift_classes(shift_period, is_clinic=False),
                        "staff_type": user_type,
                        "shift_period": shift_period,
                        "id": f"evt_{selected_date_str}_{current_opid}_{shift_period}",
                        "status": "Available",
                        "opid": str(current_opid),
                        "staff_name": current_name,
                    })
                    st.session_state.last_float_action = current_action
                    st.session_state.float_cal_key += 1
                    st.rerun()

    if calendar_state and calendar_state.get("eventClick"):
        event_id = calendar_state["eventClick"]["event"]["id"]
        last_action = st.session_state.get("last_float_action")
        current_action = f"eventClick_{event_id}"

        if last_action != current_action:
            if event_id.startswith("blocked_"):
                bdate = event_id.replace("blocked_", "", 1)
                st.session_state.last_float_action = current_action
                st.toast(f"{bdate} is blocked by Admin: {blocked_days.get(bdate, 'Blocked')}", icon="🚫")
            elif event_id.startswith("note_"):
                st.session_state.last_float_action = current_action
                st.toast(calendar_state["eventClick"]["event"].get("title", "Admin Note"), icon="📌")
            elif flt_read_only:
                st.session_state.last_float_action = current_action
                _show_readonly_toast("Read-Only Mode is enabled. Turn it off to make changes.")
            else:
                evt = next((e for e in st.session_state.draft_float_events if e["id"] == event_id), None)
                if evt and str(evt.get("opid")) == str(current_opid):
                    if is_current_month_locked(str(evt.get("start", ""))):
                        st.session_state.last_float_action = current_action
                        st.toast(
                            f"Cutoff reached (15th+): Availability changes are locked for {evt.get('start')}. "
                            "You can still update future months.",
                            icon="📅",
                        )
                    else:
                        _handle_float_event_toggle(evt, current_action)


# =====================================================================
# ADMIN DASHBOARD (MATCHING, USER APPROVALS, CLINIC SYNC)
# =====================================================================

def _admin_event_sort_order(event: dict) -> int:
    """Orders Admin calendar events: Matched (MA then CSS), then Clinical (Requests, Staff), then NonClinical (Requests, Staff)."""
    if event.get("status") in ("Filled", "Assigned"):
        pos_type = event.get("req_type") if "req_type" in event else event.get("staff_type")
        return 2 if pos_type == "Clinical" else 3
    if "req_type" in event:
        return 4 if event.get("req_type") == "Clinical" else 6
    return 5 if event.get("staff_type") == "Clinical" else 7


def _render_admin_matching_tab():
    current_admin_opid = st.session_state.get("current_user_opid", "Unknown Admin")
    locations = get_all_locations(include_inactive=True)
    user_names = get_all_user_names()
    user_perms = get_all_user_permissions()

    if "admin_events_loaded" not in st.session_state:
        db_requests = get_requests()
        db_avail = get_availability()
        m_events, f_events = [], []

        for r in db_requests:
            req_type = r["REQUEST_TYPE"]
            r_shift = r.get("SHIFT_PERIOD", "Full")
            r_slot = int(r.get("SLOT_INDEX", 1))
            status = r["STATUS"]
            assigned_opid = r.get("ASSIGNED_OPID")
            staff_name = user_names.get(str(assigned_opid), f"OPID {assigned_opid}") if assigned_opid else None

            bg_color = "red" if req_type == "Clinical" else "orange"
            if status == "Filled":
                bg_color = _matched_bg_color(req_type)
            elif status == "Conflict":
                bg_color = "yellow"

            practice_name = locations.get(r["LOCATION_ID"], f"Location {r['LOCATION_ID']}")
            title = _format_manager_title(practice_name, req_type, r_shift, status, staff_name)

            m_events.append({
                "id": f"evt_m_{r['REQUEST_DATE']}_{r['LOCATION_ID']}_{r['REQUEST_TYPE']}_{r_shift}_{r_slot}",
                "title": title,
                "start": str(r["REQUEST_DATE"]),
                "backgroundColor": bg_color,
                "textColor": "black" if bg_color == "yellow" else "",
                "classNames": _shift_classes(r_shift),
                "location_id": r["LOCATION_ID"],
                "practice_name": practice_name,
                "req_type": req_type,
                "shift_period": r_shift,
                "slot_index": r_slot,
                "status": status,
                "assigned_opid": assigned_opid,
                "staff_name": staff_name,
                "matched_staff_id": f"evt_{r['REQUEST_DATE']}_{r['ASSIGNED_OPID']}_{r_shift}" if r["ASSIGNED_OPID"] else None,
                "db_id": r["REQUEST_ID"],
            })

        for a in db_avail:
            opid_str = str(a["OPID"])
            a_shift = a.get("SHIFT_PERIOD", "Full")
            assigned_loc_id = a.get("ASSIGNED_LOCATION_ID")
            assigned_clinic = locations.get(int(assigned_loc_id)) if assigned_loc_id is not None else None
            staff_name = user_names.get(opid_str, f"OPID {opid_str}")
            role_code = user_perms.get(opid_str, "CLINICALFLOAT")
            staff_type = AuthManager.get_float_type(role_code) or "Clinical"
            status = a["STATUS"]

            bg_color = "purple" if staff_type == "NonClinical" else "blue"
            if status == "Assigned":
                bg_color = _matched_bg_color(staff_type)
            elif status == "Conflict":
                bg_color = "yellow"

            title = _format_float_title(staff_name, staff_type, a_shift, status, assigned_clinic=assigned_clinic)

            f_events.append({
                "id": f"evt_{a['AVAILABLE_DATE']}_{opid_str}_{a_shift}",
                "title": title,
                "start": str(a["AVAILABLE_DATE"]),
                "backgroundColor": bg_color,
                "textColor": "black" if bg_color == "yellow" else "white",
                "classNames": _shift_classes(a_shift, is_clinic=False),
                "status": status,
                "opid": opid_str,
                "staff_name": staff_name,
                "staff_type": staff_type,
                "shift_period": a_shift,
                "assigned_clinic": assigned_clinic,
                "matched_req_id": a["MATCHED_REQ_ID"],
                "db_id": a["AVAILABILITY_ID"],
            })

        st.session_state.manager_events = m_events
        st.session_state.float_events = f_events
        st.session_state.admin_events_loaded = True

    f_col1, f_col2 = st.columns(2)
    with f_col1:
        view_filter = st.selectbox("Filter View", ["All", "Medical Assistant Only", "CSS Only"])
    with f_col2:
        active_locs = get_all_locations(include_inactive=False)
        all_locs = sorted(active_locs.items(), key=lambda x: x[1])
        admin_loc_filter = st.selectbox(
            "Filter by Location (Optional)",
            options=[(0, "All Locations")] + all_locs,
            format_func=lambda x: x[1],
        )

    filtered_m_events = []
    for e in st.session_state.manager_events:
        if view_filter == "Medical Assistant Only" and e.get("req_type") != "Clinical":
            continue
        if view_filter == "CSS Only" and e.get("req_type") != "NonClinical":
            continue
        if admin_loc_filter[0] != 0 and e.get("location_id") != admin_loc_filter[0]:
            continue
        filtered_m_events.append(dict(e))

    filtered_f_events = []
    for e in st.session_state.float_events:
        if view_filter == "Medical Assistant Only" and e.get("staff_type") != "Clinical":
            continue
        if view_filter == "CSS Only" and e.get("staff_type") != "NonClinical":
            continue
        filtered_f_events.append(dict(e))

    # KPI Summary Row (current month from today forward, dynamically reflects Filter View & Location)
    today_d = date.today()
    today_str = today_d.isoformat()
    displayed_start = str(st.session_state.get("admin_cal_initial_date") or today_d.replace(day=1).isoformat())[:10]
    try:
        displayed_d = date.fromisoformat(displayed_start)
    except ValueError:
        displayed_d = today_d.replace(day=1)
    displayed_ym = displayed_d.strftime("%Y-%m")
    is_real_current_month = displayed_ym == today_str[:7]

    kpi_m_events = [
        e for e in filtered_m_events
        if str(e.get("start", ""))[:7] == displayed_ym
        and (not is_real_current_month or str(e.get("start", ""))[:10] >= today_str)
    ]
    kpi_f_events = [
        e for e in filtered_f_events
        if str(e.get("start", ""))[:7] == displayed_ym
        and (not is_real_current_month or str(e.get("start", ""))[:10] >= today_str)
    ]
    open_count = sum(1 for e in kpi_m_events if e["status"] == "Open")
    filled_count = sum(1 for e in kpi_m_events if e["status"] == "Filled")
    avail_count = sum(1 for e in kpi_f_events if e["status"] == "Available")
    conflict_count = sum(
        1 for e in kpi_m_events + kpi_f_events if e["status"] == "Conflict"
    )
    if is_real_current_month:
        st.caption(f"Summary for remaining **{displayed_d.strftime('%B %Y')}** ({today_d.strftime('%b %d')} – end of month)")
    else:
        st.caption(f"Summary for **{displayed_d.strftime('%B %Y')}**")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Open Requests", open_count)
    k2.metric("Filled Shifts", filled_count)
    k3.metric("Available Float Staff", avail_count)
    k4.metric("Conflicts", conflict_count)

    _show_save_skip_warnings()
    blocked_days = get_blocked_days()
    col_blk, col_note = st.columns([5.5, 1.3])
    with col_blk:
        with st.expander("Block / Unblock Days", expanded=False):
            b_col1, b_col2, b_col3 = st.columns([2, 3, 1])
            with b_col1:
                block_date = st.date_input("Date to Block")
            with b_col2:
                block_reason = st.text_input("Reason (optional)", placeholder="e.g., Holiday / Clinic Closed")
            with b_col3:
                st.write("")
                if st.button("Block Day", type="primary"):
                    add_blocked_day(str(block_date), block_reason, current_admin_opid)
                    st.session_state.admin_cal_key = st.session_state.get("admin_cal_key", 0) + 1
                    st.toast(f"Blocked {block_date}.", icon="🚫")
                    st.rerun()

            if blocked_days:
                u_col1, u_col2 = st.columns([4, 1])
                with u_col1:
                    unblock_target = st.selectbox(
                        "Currently Blocked Days",
                        options=list(blocked_days.keys()),
                        format_func=lambda d: f"{d} — {blocked_days[d]}",
                    )
                with u_col2:
                    st.write("")
                    if st.button("Unblock Day"):
                        remove_blocked_day(unblock_target)
                        st.session_state.admin_cal_key = st.session_state.get("admin_cal_key", 0) + 1
                        st.toast(f"Unblocked {unblock_target}.", icon="✅")
                        st.rerun()
    with col_note:
        if st.button("+ Calendar Note", width="stretch"):
            admin_calendar_note_dialog(date.today().isoformat())

    display_events = list(filtered_m_events)
    for e in filtered_f_events:
        if e.get("status") == "Assigned":
            continue
        display_events.append(e)

    all_cal_notes = get_calendar_notes(public_only=False)
    for e in display_events:
        e["sort_order"] = _admin_event_sort_order(e)
    display_events.extend(_build_blocked_events(blocked_days))
    display_events.extend(_build_calendar_note_events(all_cal_notes))

    pending_req_id = st.session_state.get("pending_req_id")
    pending_avail_id = st.session_state.get("pending_avail_id")
    for e in display_events:
        if e["id"] in (pending_req_id, pending_avail_id):
            e["classNames"] = list(e.get("classNames", [])) + ["selected-match-event"]

    if pending_req_id or pending_avail_id:
        sel_col1, sel_col2 = st.columns([5, 1], vertical_alignment="center")
        with sel_col1:
            if pending_req_id:
                sel_req = next((e for e in st.session_state.manager_events if e["id"] == pending_req_id), None)
                if sel_req:
                    st.info(
                        f"📌 **Selected Need:** {sel_req['title']} on **{sel_req['start']}** — "
                        "Click an available staff block on the same day to match (or click again to deselect)."
                    )
            elif pending_avail_id:
                sel_emp = next((e for e in st.session_state.float_events if e["id"] == pending_avail_id), None)
                if sel_emp:
                    st.info(
                        f"👤 **Selected Staff:** {sel_emp['title']} on **{sel_emp['start']}** — "
                        "Click an open clinic need on the same day to match (or click again to deselect)."
                    )
        with sel_col2:
            if st.button("Clear Selection", width="stretch", key="top_clear_sel"):
                st.session_state.pending_req_id = None
                st.session_state.pending_req_date = None
                st.session_state.pending_avail_id = None
                st.session_state.pending_avail_date = None
                st.session_state.admin_cal_key = st.session_state.get("admin_cal_key", 0) + 1
                st.rerun()

    admin_cal_options = _with_saved_month(
        {**CALENDAR_OPTIONS, "headerToolbar": False, "eventOrder": "sort_order,backgroundColor"},
        "admin_cal_initial_date",
    )
    if "admin_cal_key" not in st.session_state:
        st.session_state.admin_cal_key = 0

    nav_l, nav_c, _ = st.columns([1.4, 3.6, 1.4], vertical_alignment="center")
    with nav_l:
        nb1, nb2, nb3 = st.columns([1.5, 1, 1], gap="small")
        with nb1:
            if st.button("Today", key="admin_nav_today", width="stretch"):
                st.session_state.admin_cal_initial_date = today_d.replace(day=1).isoformat()
                st.session_state.admin_cal_key += 1
                st.rerun()
        with nb2:
            if st.button("◀", key="admin_nav_prev", width="stretch"):
                st.session_state.admin_cal_initial_date = _shift_month_iso(displayed_d, -1)
                st.session_state.admin_cal_key += 1
                st.rerun()
        with nb3:
            if st.button("▶", key="admin_nav_next", width="stretch"):
                st.session_state.admin_cal_initial_date = _shift_month_iso(displayed_d, 1)
                st.session_state.admin_cal_key += 1
                st.rerun()
    with nav_c:
        st.markdown(
            f"<h3 style='text-align: center; margin: 0;'>{displayed_d.strftime('%B %Y')}</h3>",
            unsafe_allow_html=True,
        )

    calendar_state = calendar(
        events=display_events,
        options=admin_cal_options,
        custom_css=CALENDAR_CSS,
        key=f"admin_calendar_{st.session_state.admin_cal_key}_{view_filter.replace(' ', '')}_{admin_loc_filter[0]}",
    )
    _sync_calendar_iframe_height()
    _render_calendar_export_button()
    if _save_viewed_month(calendar_state, "admin_cal_initial_date"):
        st.session_state.admin_cal_key += 1
        st.rerun()

    # Open Calendar Note dialog when Admin clicks or drags across dates
    if calendar_state and (calendar_state.get("dateClick") or calendar_state.get("select")):
        if calendar_state.get("dateClick"):
            clicked_start = (calendar_state["dateClick"].get("dateStr") or calendar_state["dateClick"].get("date"))[:10]
            clicked_end = clicked_start
        else:
            clicked_start = calendar_state["select"].get("start", "")[:10]
            raw_end = calendar_state["select"].get("end", clicked_start)[:10]
            try:
                # FullCalendar select end is exclusive
                clicked_end = (date.fromisoformat(raw_end) - timedelta(days=1)).isoformat()
            except ValueError:
                clicked_end = clicked_start
            if clicked_end < clicked_start:
                clicked_end = clicked_start

        date_action = f"admin_date_{clicked_start}_{clicked_end}"
        if st.session_state.get("last_admin_date_click") != date_action:
            st.session_state.last_admin_date_click = date_action
            admin_calendar_note_dialog(clicked_start, clicked_end)

    if calendar_state and calendar_state.get("eventClick"):
        event_data = calendar_state["eventClick"].get("event", {})
        event_id = event_data.get("id")
        event_date = event_data.get("start", "")[:10]
        last_click = st.session_state.get("last_admin_event_click")

        if event_id and last_click != event_id:
            dialog_opened = False

            if event_id.startswith("note_"):
                nid = int(event_id.replace("note_", "", 1))
                note_obj = next((n for n in all_cal_notes if n["NOTE_ID"] == nid), None)
                st.session_state.last_admin_event_click = event_id
                if note_obj:
                    admin_manage_note_dialog(note_obj)
                    dialog_opened = True

            elif event_id.startswith("blocked_"):
                bdate = event_id.replace("blocked_", "", 1)
                remove_blocked_day(bdate)
                st.session_state.last_admin_event_click = None
                st.session_state.admin_cal_key += 1
                st.toast(f"Unblocked {bdate}.", icon="✅")
                st.rerun()

            else:
                clicked_req = next((e for e in st.session_state.manager_events if e["id"] == event_id), None)
                clicked_avail = next((e for e in st.session_state.float_events if e["id"] == event_id), None)

                # Handle Filled / Conflict unmatch
                if clicked_req and clicked_req.get("status") in ("Filled", "Conflict"):
                    st.session_state.pending_admin_unmatch_req_id = clicked_req["db_id"]
                    st.session_state.pending_admin_unmatch_event_id = event_id
                    st.session_state.last_admin_event_click = event_id

                    staff_name = clicked_req.get("staff_name", "Unknown Staff")
                    clinic_name = clicked_req.get("practice_name", "Unknown Clinic")
                    staff_event = next(
                        (e for e in st.session_state.float_events if e.get("matched_req_id") == clicked_req["db_id"]),
                        None,
                    )
                    admin_unmatch_dialog(
                        staff_name,
                        clinic_name,
                        event_date,
                        req_type=clicked_req.get("req_type", "Clinical"),
                        clinic_conflict=(clicked_req.get("status") == "Conflict"),
                        staff_conflict=bool(staff_event and staff_event.get("status") == "Conflict"),
                    )
                    dialog_opened = True

                elif clicked_avail and clicked_avail.get("status") == "Conflict":
                    req_event = next(
                        (e for e in st.session_state.manager_events if e["db_id"] == clicked_avail.get("matched_req_id")),
                        None,
                    )
                    if req_event:
                        st.session_state.pending_admin_unmatch_req_id = req_event["db_id"]
                        st.session_state.pending_admin_unmatch_event_id = req_event["id"]
                        st.session_state.last_admin_event_click = event_id
                        admin_unmatch_dialog(
                            clicked_avail.get("staff_name", "Unknown Staff"),
                            req_event.get("practice_name", "Unknown Clinic"),
                            event_date,
                            req_type=req_event.get("req_type", "Clinical"),
                            clinic_conflict=(req_event.get("status") == "Conflict"),
                            staff_conflict=True,
                        )
                        dialog_opened = True

                elif clicked_req and clicked_req.get("status") == "Open":
                    if st.session_state.get("pending_req_id") == event_id:
                        st.session_state.pending_req_id = None
                        st.session_state.pending_req_date = None
                    else:
                        st.session_state.pending_req_id = event_id
                        st.session_state.pending_req_date = clicked_req["start"][:10]

                elif clicked_avail and clicked_avail.get("status") == "Available":
                    if st.session_state.get("pending_avail_id") == event_id:
                        st.session_state.pending_avail_id = None
                        st.session_state.pending_avail_date = None
                    else:
                        st.session_state.pending_avail_id = event_id
                        st.session_state.pending_avail_date = clicked_avail["start"][:10]

            req_id = st.session_state.get("pending_req_id")
            avail_id = st.session_state.get("pending_avail_id")

            if req_id and avail_id and not dialog_opened:
                if st.session_state.get("pending_req_date") == st.session_state.get("pending_avail_date"):
                    staff_event = next((e for e in st.session_state.float_events if e["id"] == avail_id), None)
                    req_event = next((e for e in st.session_state.manager_events if e["id"] == req_id), None)

                    if staff_event and req_event:
                        staff_shift = staff_event.get("shift_period", "Full")
                        req_shift = req_event.get("shift_period", "Full")
                        shifts_compatible = (
                            staff_shift == req_shift
                            or (req_shift == "Full" and staff_shift in ("AM", "PM"))
                            or (staff_shift == "Full" and req_shift in ("AM", "PM"))
                        )
                        if staff_event["staff_type"] != req_event["req_type"]:
                            st.toast(
                                f"Type Mismatch: Cannot match {format_staff_type(staff_event['staff_type'])} "
                                f"to {format_staff_type(req_event['req_type'])}.",
                                icon="❌",
                            )
                        elif not shifts_compatible:
                            st.toast(
                                f"Shift Mismatch: Cannot match {format_shift_period(staff_shift)} "
                                f"to {format_shift_period(req_shift)}.",
                                icon="❌",
                            )
                        else:
                            prefs = get_employee_clinic_preferences()
                            emp_nonpref = prefs.get(str(staff_event["opid"]), {}).get("non_preferred", set())
                            if int(req_event["location_id"]) in emp_nonpref:
                                st.session_state.pending_nonpref_match = {
                                    "req_db_id": req_event["db_id"],
                                    "avail_db_id": staff_event["db_id"],
                                    "staff_opid": staff_event["opid"],
                                    "staff_name": staff_event["staff_name"],
                                    "practice_name": req_event["practice_name"],
                                    "admin_opid": current_admin_opid,
                                }
                                st.session_state.pending_req_id = None
                                st.session_state.pending_req_date = None
                                st.session_state.pending_avail_id = None
                                st.session_state.pending_avail_date = None
                                st.session_state.last_admin_event_click = None
                                non_preferred_match_dialog(st.session_state.pending_nonpref_match)
                                dialog_opened = True
                            else:
                                match_ok = True
                                try:
                                    create_match(
                                        req_event["db_id"],
                                        staff_event["opid"],
                                        current_admin_opid,
                                        availability_id=staff_event["db_id"],
                                    )
                                except ValueError as exc:
                                    match_ok = False
                                    st.session_state.pop("admin_events_loaded", None)
                                    st.toast(f"{exc} Refreshing schedule...", icon="⚠️")
                                if match_ok:
                                    st.session_state.pop("admin_events_loaded", None)
                                if match_ok and req_shift == "Full" and staff_shift in ("AM", "PM"):
                                    other_half = "PM" if staff_shift == "AM" else "AM"
                                    st.toast(
                                        f"Matched {staff_event['staff_name']} ({staff_shift}) to {req_event['practice_name']}. "
                                        f"Created open {other_half} request for the clinic.",
                                        icon="✅",
                                    )
                                elif match_ok and staff_shift == "Full" and req_shift in ("AM", "PM"):
                                    other_half = "PM" if req_shift == "AM" else "AM"
                                    st.toast(
                                        f"Matched {staff_event['staff_name']} to {req_event['practice_name']} ({req_shift}). "
                                        f"{staff_event['staff_name']} remains available for {other_half}.",
                                        icon="✅",
                                    )
                                elif match_ok:
                                    st.toast(
                                        f"Matched {staff_event['staff_name']} to {req_event['practice_name']}!",
                                        icon="✅",
                                    )
                else:
                    st.toast("Cannot match: Request and staff are on different dates.", icon="❌")

                if not dialog_opened:
                    st.session_state.pending_req_id = None
                    st.session_state.pending_req_date = None
                    st.session_state.pending_avail_id = None
                    st.session_state.pending_avail_date = None

            if not dialog_opened:
                # Reset last_admin_event_click because admin_cal_key += 1 remounts a fresh calendar
                st.session_state.last_admin_event_click = None
                st.session_state.admin_cal_key += 1
                st.rerun()

    if st.session_state.get("pending_req_id") or st.session_state.get("pending_avail_id"):
        st.divider()
        st.write("**Current Match Selection:**")
        st.write("✅ Request Selected" if st.session_state.get("pending_req_id") else "❌ Waiting for Request (Red/Orange)")
        st.write("✅ Staff Selected" if st.session_state.get("pending_avail_id") else "❌ Waiting for Staff (Blue/Purple)")
        if st.button("Cancel Selection"):
            st.session_state.pending_req_id = None
            st.session_state.pending_avail_id = None
            st.session_state.admin_cal_key += 1
            st.rerun()


@st.dialog("Manually Add New User")
def admin_add_user_dialog(admin_opid: str):
    locations = get_all_locations(include_inactive=False)
    loc_ids = sorted(locations.keys(), key=lambda lid: locations[lid])

    full_name = st.text_input("Full Name", placeholder="e.g., Jane Doe", key="add_user_name")
    email = st.text_input("Work Email", placeholder="e.g., jane.doe@adventhealth.com", key="add_user_email")
    opid = st.text_input("OPID", placeholder="e.g., JDO123", key="add_user_opid")
    role = st.selectbox(
        "Role",
        options=ROLE_OPTIONS,
        format_func=lambda r: ROLE_LABELS.get(r, r),
        key="add_user_role",
    )

    clinic_ids = []
    pref_clinics = []
    nonpref_clinics = []
    if role == "MANAGER":
        clinic_ids = st.multiselect(
            "Assign Clinics",
            options=loc_ids,
            format_func=lambda lid: locations.get(lid, f"Location {lid}"),
            key="add_user_clinics",
        )
    elif role in ("CLINICALFLOAT", "NONCLINICALFLOAT"):
        p1, p2 = st.columns(2)
        with p1:
            pref_clinics = st.multiselect(
                "Preferred Clinics",
                options=loc_ids,
                format_func=lambda lid: locations.get(lid, f"Location {lid}"),
                key="add_user_pref_clinics",
            )
        with p2:
            nonpref_clinics = st.multiselect(
                "Non-Preferred Clinics",
                options=loc_ids,
                format_func=lambda lid: locations.get(lid, f"Location {lid}"),
                key="add_user_nonpref_clinics",
            )

    if st.button("Add User", type="primary", width="stretch", key="confirm_add_user_btn"):
        clean_name = full_name.strip()
        clean_email = email.strip()
        clean_opid = opid.strip()
        if not clean_name or not clean_email or not clean_opid:
            st.error("Full Name, Work Email, and OPID are required.")
        elif not AuthManager.is_allowed_domain(clean_email):
            st.error("Work Email must use an authorized domain.")
        else:
            try:
                admin_create_user(
                    email=clean_email,
                    opid=clean_opid,
                    full_name=clean_name,
                    role=role,
                    clinic_ids=clinic_ids if role == "MANAGER" else [],
                    admin_opid=admin_opid,
                    preferred_clinics=pref_clinics if role in ("CLINICALFLOAT", "NONCLINICALFLOAT") else [],
                    non_preferred_clinics=nonpref_clinics if role in ("CLINICALFLOAT", "NONCLINICALFLOAT") else [],
                )
                role_name = ROLE_LABELS.get(role, role)
                sent, reason = send_power_automate_notification(
                    to_email=clean_email,
                    user_name=clean_name,
                    event_type="Account Created & Approved",
                    status="Approved",
                    subject="AHMG Float Pool Schedule App — Account Ready",
                    message=(
                        f"{clean_name},\n"
                        f"Your AHMG Float Pool Schedule App account has been set up and approved "
                        f"as {role_name}. You can sign in with your AdventHealth Microsoft account anytime."
                    ),
                )
                st.toast(f"Added {clean_name} ({role_name})." + (" Email sent." if sent else ""), icon="✅")
                if not sent and reason != "not_configured":
                    st.toast(f"Email notification failed: {reason}", icon="⚠️")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))


def _render_admin_users_tab():
    admin_opid = st.session_state.get("current_user_opid", "ADMIN")
    locations = get_all_locations()
    loc_ids = list(locations.keys())

    approved_users = get_all_users(status_filter="Approved")
    mgr_count = sum(1 for u in approved_users if u["ROLE"] == "MANAGER")
    css_count = sum(1 for u in approved_users if u["ROLE"] == "NONCLINICALFLOAT")
    ma_count = sum(1 for u in approved_users if u["ROLE"] == "CLINICALFLOAT")
    u1, u2, u3 = st.columns(3)
    u1.metric("Clinic Managers / Directors", mgr_count)
    u2.metric("CSS", css_count)
    u3.metric("Medical Assistants (MA)", ma_count)

    if st.secrets.get("app", {}).get("dev_mode", False):
        d1, d2, d3 = st.columns([1.8, 2.2, 2.2])
        with d1:
            if st.button("Seed Sample Test Users (Dev Mode)"):
                created = seed_test_users()
                st.toast(
                    f"Added {created} sample test user(s)." if created else "Sample test users already exist.",
                    icon="🧪",
                )
                st.rerun()
        with d2:
            if st.button("Seed Dec & Jan Demo Data (Dev Mode)", type="primary"):
                res = seed_demo_data(admin_opid)
                st.session_state.pop("admin_events_loaded", None)
                st.toast(
                    f"Demo data seeded (+{res['users']} users, +{res['requests']} requests, "
                    f"+{res['availabilities']} availabilities, +{res['matches']} matches).",
                    icon="📅",
                )
                st.rerun()
        with d3:
            if st.button("Reset & Re-seed Demo Data (Dev Mode)"):
                res = reset_and_reseed_demo_data(admin_opid)
                st.session_state.pop("admin_events_loaded", None)
                st.session_state.pop("sa_loaded_loc_id", None)
                st.session_state.pop("sa_loaded_opid", None)
                st.toast(
                    f"Reset & re-seeded ({res['requests']} requests, {res['availabilities']} availabilities, {res['matches']} matches).",
                    icon="🔄",
                )
                st.rerun()

    p_col1, p_col2 = st.columns(2)
    with p_col1:
        st.markdown("#### Pending New User Signups")
        pending_users = get_all_users(status_filter="Pending")
        if not pending_users:
            st.info("No pending user signups.")
        else:
            for u in pending_users:
                uid = u["USER_ID"]
                req_clinics = get_initial_requested_clinics(uid)
                with st.expander(f"{u['FULL_NAME']} ({u['EMAIL']}) — {ROLE_LABELS.get(u['ROLE'], u['ROLE'])}", expanded=True):
                    c1, c2 = st.columns(2)
                    with c1:
                        st.write(f"**OPID:** `{u['OPID']}`")
                        role_idx = ROLE_OPTIONS.index(u["ROLE"]) if u["ROLE"] in ROLE_OPTIONS else 0
                        chosen_role = st.selectbox(
                            "Assign Role",
                            options=ROLE_OPTIONS,
                            index=role_idx,
                            format_func=lambda r: ROLE_LABELS.get(r, r),
                            key=f"approve_role_{uid}",
                        )
                    with c2:
                        chosen_clinics = []
                        if chosen_role == "MANAGER":
                            default_locs = [lid for lid in req_clinics if lid in locations]
                            chosen_clinics = st.multiselect(
                                "Assign Clinics",
                                options=loc_ids,
                                default=default_locs,
                                format_func=lambda lid: locations.get(lid, f"Location {lid}"),
                                key=f"approve_clinics_{uid}",
                            )

                    b1, b2, _ = st.columns([1, 1, 2])
                    with b1:
                        if st.button("Approve", type="primary", key=f"btn_approve_user_{uid}"):
                            approve_or_reject_user(
                                uid, "Approved", admin_opid, role=chosen_role,
                                clinic_ids=chosen_clinics if chosen_role == "MANAGER" else [],
                            )
                            role_name = ROLE_LABELS.get(chosen_role, chosen_role)
                            sent, reason = send_power_automate_notification(
                                to_email=u["EMAIL"],
                                user_name=u["FULL_NAME"],
                                event_type="Account Approved",
                                status="Approved",
                                subject="AHMG Float Pool Schedule App — Account Approved",
                                message=(
                                    f"{u['FULL_NAME']},\n"
                                    f"Your AHMG Float Pool Schedule App account has been approved "
                                    f"as {role_name}. You can sign in anytime."
                                ),
                            )
                            st.toast(f"Approved {u['FULL_NAME']}." + (" Email sent." if sent else ""), icon="✅")
                            if not sent and reason != "not_configured":
                                st.toast(f"Email notification failed: {reason}", icon="⚠️")
                            st.rerun()
                    with b2:
                        if st.button("Reject", key=f"btn_reject_user_{uid}"):
                            approve_or_reject_user(uid, "Rejected", admin_opid)
                            sent, reason = send_power_automate_notification(
                                to_email=u["EMAIL"],
                                user_name=u["FULL_NAME"],
                                event_type="Account Rejected",
                                status="Rejected",
                                subject="AHMG Float Pool Schedule App — Account Request Update",
                                message=(
                                    f"{u['FULL_NAME']},\n"
                                    "Your AHMG Float Pool Schedule App account request was not approved. "
                                    "Please contact a Float Admin if you have questions."
                                ),
                            )
                            st.toast(f"Rejected {u['FULL_NAME']}." + (" Email sent." if sent else ""), icon="🚫")
                            if not sent and reason != "not_configured":
                                st.toast(f"Email notification failed: {reason}", icon="⚠️")
                            st.rerun()

    with p_col2:
        st.markdown("#### Pending Profile & Clinic Change Requests")
        pending_changes = get_pending_profile_changes()
        if not pending_changes:
            st.info("No pending profile change requests.")
        else:
            for req in pending_changes:
                rid = req["REQUEST_ID"]
                req_loc_ids = [int(x) for x in str(req["REQUESTED_LOCATION_IDS"]).split(",") if x.strip().isdigit()]
                req_loc_names = [locations.get(lid, f"Location {lid}") for lid in req_loc_ids]
                with st.expander(f"{req['FULL_NAME']} ({req['EMAIL']}) — Access Update", expanded=True):
                    st.write(f"**Current Role:** {ROLE_LABELS.get(req['CURRENT_ROLE'], req['CURRENT_ROLE'])}")
                    st.write(f"**Requested Role:** {ROLE_LABELS.get(req['REQUESTED_ROLE'], req['REQUESTED_ROLE'])}")
                    if req_loc_names:
                        st.write(f"**Requested Clinics:** {', '.join(req_loc_names)}")
                    if req.get("NOTES"):
                        st.write(f"**Notes:** {req['NOTES']}")

                    b1, b2, _ = st.columns([1, 1, 2])
                    with b1:
                        if st.button("Approve Change", type="primary", key=f"btn_app_chg_{rid}"):
                            resolve_profile_change_request(rid, "Approved", admin_opid)
                            sent, reason = send_power_automate_notification(
                                to_email=req["EMAIL"],
                                user_name=req["FULL_NAME"],
                                event_type="Profile Change Approved",
                                status="Approved",
                                subject="AHMG Float Pool Schedule App — Profile Change Approved",
                                message=(
                                    f"{req['FULL_NAME']},\n"
                                    f"Your requested profile/clinic access update "
                                    f"({ROLE_LABELS.get(req['REQUESTED_ROLE'], req['REQUESTED_ROLE'])}) has been approved."
                                ),
                            )
                            st.toast(f"Updated profile for {req['FULL_NAME']}." + (" Email sent." if sent else ""), icon="✅")
                            if not sent and reason != "not_configured":
                                st.toast(f"Email notification failed: {reason}", icon="⚠️")
                            st.rerun()
                    with b2:
                        if st.button("Reject Change", key=f"btn_rej_chg_{rid}"):
                            resolve_profile_change_request(rid, "Rejected", admin_opid)
                            sent, reason = send_power_automate_notification(
                                to_email=req["EMAIL"],
                                user_name=req["FULL_NAME"],
                                event_type="Profile Change Rejected",
                                status="Rejected",
                                subject="AHMG Float Pool Schedule App — Profile Change Update",
                                message=(
                                    f"{req['FULL_NAME']},\n"
                                    "Your requested profile/clinic access update was not approved. "
                                    "Please contact a Float Admin if you have questions."
                                ),
                            )
                            st.toast("Change request rejected." + (" Email sent." if sent else ""), icon="🚫")
                            if not sent and reason != "not_configured":
                                st.toast(f"Email notification failed: {reason}", icon="⚠️")
                            st.rerun()

    # 3. Manage All Users
    st.markdown("#### All Users")
    all_users = get_all_users()
    type_filter = st.selectbox(
        "Filter by User Type",
        options=["ALL"] + ROLE_OPTIONS,
        format_func=lambda r: "All User Types" if r == "ALL" else ROLE_LABELS.get(r, r),
        key="admin_users_type_filter",
    )
    filtered_users = sorted(
        all_users if type_filter == "ALL" else [u for u in all_users if u["ROLE"] == type_filter],
        key=lambda u: (str(u.get("FULL_NAME", "")).strip().lower(), str(u.get("EMAIL", "")).strip().lower()),
    )

    if not filtered_users:
        st.info("No users found for the selected filter.")
    else:
        user_options = {
            u["USER_ID"]: (
                f"{u['FULL_NAME']} · {u['EMAIL']} · "
                f"{ROLE_LABELS.get(u['ROLE'], u['ROLE'])} — {u['APPROVAL_STATUS']}"
            )
            for u in filtered_users
        }
        selected_uid = st.selectbox("Select User to Edit", options=list(user_options.keys()), format_func=lambda k: user_options[k])
        target = next(u for u in filtered_users if u["USER_ID"] == selected_uid)

        with st.container(border=True):
            c1, c2 = st.columns(2)
            with c1:
                edit_name = st.text_input("Full Name", value=target["FULL_NAME"], key=f"edit_name_{selected_uid}")
                edit_opid = st.text_input("OPID (Locked)", value=target["OPID"], disabled=True, key=f"edit_opid_{selected_uid}")
            with c2:
                r_idx = ROLE_OPTIONS.index(target["ROLE"]) if target["ROLE"] in ROLE_OPTIONS else 0
                edit_role = st.selectbox(
                    "Role",
                    options=ROLE_OPTIONS,
                    index=r_idx,
                    format_func=lambda r: ROLE_LABELS.get(r, r),
                    key=f"edit_role_{selected_uid}",
                )
                statuses = ["Approved", "Pending", "Rejected", "Disabled"]
                s_idx = statuses.index(target["APPROVAL_STATUS"]) if target["APPROVAL_STATUS"] in statuses else 0
                edit_status = st.selectbox("Status", options=statuses, index=s_idx, key=f"edit_status_{selected_uid}")

            edit_clinics = []
            edit_pref_clinics = []
            edit_nonpref_clinics = []
            if edit_role == "MANAGER":
                default_clinics = [lid for lid in target.get("CLINIC_IDS", []) if lid in locations]
                edit_clinics = st.multiselect(
                    "Assign Clinics",
                    options=loc_ids,
                    default=default_clinics,
                    format_func=lambda lid: locations.get(lid, f"Location {lid}"),
                    key=f"edit_clinics_{selected_uid}",
                )
            elif edit_role in ("CLINICALFLOAT", "NONCLINICALFLOAT"):
                default_pref = [
                    int(x) for x in str(target.get("PREFERRED_CLINICS") or "").split(",")
                    if x.strip().isdigit() and int(x) in locations
                ]
                default_nonpref = [
                    int(x) for x in str(target.get("NON_PREFERRED_CLINICS") or "").split(",")
                    if x.strip().isdigit() and int(x) in locations
                ]
                p1, p2 = st.columns(2)
                with p1:
                    edit_pref_clinics = st.multiselect(
                        "Preferred Clinics",
                        options=loc_ids,
                        default=default_pref,
                        format_func=lambda lid: locations.get(lid, f"Location {lid}"),
                        key=f"edit_pref_clinics_{selected_uid}",
                    )
                with p2:
                    edit_nonpref_clinics = st.multiselect(
                        "Non-Preferred Clinics",
                        options=loc_ids,
                        default=default_nonpref,
                        format_func=lambda lid: locations.get(lid, f"Location {lid}"),
                        key=f"edit_nonpref_clinics_{selected_uid}",
                    )

            b_col, login_col = st.columns([1.2, 2.5], vertical_alignment="center")
            with b_col:
                if st.button("Save User Profile", type="primary", key=f"save_user_btn_{selected_uid}"):
                    clean_name = edit_name.strip()
                    final_clinics = edit_clinics if edit_role == "MANAGER" else []
                    admin_update_user(
                        selected_uid,
                        clean_name,
                        target["OPID"],
                        edit_role,
                        edit_status,
                        final_clinics,
                        admin_opid,
                        preferred_clinics=edit_pref_clinics if edit_role in ("CLINICALFLOAT", "NONCLINICALFLOAT") else [],
                        non_preferred_clinics=edit_nonpref_clinics if edit_role in ("CLINICALFLOAT", "NONCLINICALFLOAT") else [],
                    )
                    old_clinics = set(target.get("CLINIC_IDS", []))
                    new_clinics = set(final_clinics)
                    added_clinics = sorted(locations[lid] for lid in (new_clinics - old_clinics) if lid in locations)
                    sent = False
                    reason = "not_configured"
                    if edit_status == "Approved" and added_clinics:
                        sent, reason = send_power_automate_notification(
                            to_email=target["EMAIL"],
                            user_name=clean_name,
                            event_type="Clinic Access Updated",
                            status=edit_status,
                            subject="AHMG Float Pool Schedule App — Clinic Access Updated",
                            message=(
                                f"{clean_name},\n"
                                f"Your AHMG Float Pool Schedule App account has been updated. "
                                f"You have been granted manager access to: {', '.join(added_clinics)}."
                            ),
                        )
                    elif edit_role != target["ROLE"] or edit_status != target["APPROVAL_STATUS"] or new_clinics != old_clinics:
                        sent, reason = send_power_automate_notification(
                            to_email=target["EMAIL"],
                            user_name=clean_name,
                            event_type="Account Updated",
                            status=edit_status,
                            subject="AHMG Float Pool Schedule App — Account Updated",
                            message=(
                                f"{clean_name},\n"
                                f"Your AHMG Float Pool Schedule App account has been updated "
                                f"(Role: {ROLE_LABELS.get(edit_role, edit_role)}, Status: {edit_status})."
                            ),
                        )
                    st.toast(f"Saved profile for {clean_name}." + (" Email sent." if sent else ""), icon="✅")
                    if not sent and reason != "not_configured":
                        st.toast(f"Email notification failed: {reason}", icon="⚠️")
                    st.rerun()
            with login_col:
                emp_notes = [
                    n for n in get_admin_notes(scope="Employee")
                    if str(n.get("TARGET_OPID") or "") == str(target["OPID"])
                ]
                if emp_notes:
                    notes_html = "<br>".join(
                        f"📌 {html.escape(str(n['NOTE_TEXT']))}" for n in emp_notes
                    )
                    st.markdown(
                        f"<div style='background:#f9fafb; border:1px solid #e5e7eb; border-radius:6px; "
                        f"padding:6px 10px; margin-bottom:6px; font-size:0.88rem; color:#374151;'>"
                        f"<strong>Admin Note(s) (Read-Only):</strong><br>{notes_html}</div>",
                        unsafe_allow_html=True,
                    )
                raw_last_login = target.get("LAST_LOGIN_AT")
                if raw_last_login:
                    try:
                        ll_dt = pd.to_datetime(raw_last_login, utc=True).tz_convert("America/Chicago")
                        ll_str = ll_dt.strftime("%b %d, %Y %I:%M %p CT")
                    except Exception:
                        ll_str = str(raw_last_login)[:19]
                else:
                    ll_str = "Never"
                st.markdown(
                    f"<div style='text-align: right; color: #6b7280; font-size: 0.9rem;'>"
                    f"<strong>Last Logged In:</strong> {ll_str}</div>",
                    unsafe_allow_html=True,
                )

    st.divider()
    if st.button("Manually Add New User", type="primary"):
        admin_add_user_dialog(admin_opid)


def _render_admin_clinics_tab():
    st.subheader("Manually Add Clinic")
    all_locs = get_all_locations(include_inactive=True)
    active_locs = get_all_locations(include_inactive=False)

    with st.container(border=True):
        c1, c2, c3 = st.columns([3, 1.5, 1])
        with c1:
            new_clinic_name = st.text_input("New Clinic / Practice Name", placeholder="e.g., AHMG Winter Park")
        with c2:
            new_clinic_id = st.number_input("Location ID (0 = auto)", min_value=0, step=1, value=0)
        with c3:
            st.write("")
            if st.button("Add Clinic", type="primary", width="stretch"):
                if not new_clinic_name.strip():
                    st.error("Please enter a clinic name.")
                else:
                    assigned_id = add_or_update_location(
                        new_clinic_name.strip(),
                        location_id=int(new_clinic_id) if new_clinic_id > 0 else None,
                    )
                    st.toast(f"Added {new_clinic_name.strip()} (ID {assigned_id}).", icon="✅")
                    st.rerun()

    st.divider()
    st.subheader("Current Clinics in Database")
    approved_managers = [u for u in get_all_users(status_filter="Approved") if u["ROLE"] == "MANAGER"]
    managers_by_loc: dict[int, list[str]] = {}
    for mgr in approved_managers:
        for lid in mgr.get("CLINIC_IDS", []):
            managers_by_loc.setdefault(lid, []).append(mgr["FULL_NAME"])

    rows = [
        {
            "Location ID": lid,
            "Practice Name": name,
            "Assigned Managers / Directors": ", ".join(sorted(managers_by_loc.get(lid, []))) or "None",
            "Active": lid in active_locs,
        }
        for lid, name in sorted(all_locs.items(), key=lambda x: x[1])
    ]
    orig_df = pd.DataFrame(rows)
    edited_df = st.data_editor(
        orig_df,
        hide_index=True,
        width="stretch",
        disabled=["Location ID", "Practice Name", "Assigned Managers / Directors"],
        key="clinics_active_editor",
    )
    if not edited_df.equals(orig_df):
        if st.button("Save Clinic Statuses", type="primary"):
            for _, row in edited_df.iterrows():
                lid = int(row["Location ID"])
                new_active = bool(row["Active"])
                if new_active != (lid in active_locs):
                    set_location_active(lid, new_active)
            st.toast("Clinic statuses updated.", icon="✅")
            st.rerun()


def _render_admin_notes_tab():
    admin_opid = st.session_state.get("current_user_opid", "ADMIN")
    locations = get_all_locations(include_inactive=True)
    all_users = get_all_users(status_filter="Approved")
    user_map = {str(u["OPID"]): f"{u['FULL_NAME']} ({ROLE_LABELS.get(u['ROLE'], u['ROLE'])})" for u in all_users}

    st.subheader("Persistent Admin Notes")
    st.caption("Private notes for Admins to track General, Employee, and Clinic details.")

    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            scope = st.selectbox("Note Category", ["General", "Employee", "Clinic"])
        with c2:
            target_opid = None
            target_loc_id = None
            if scope == "Employee":
                if user_map:
                    target_opid = st.selectbox(
                        "Select Employee",
                        options=list(user_map.keys()),
                        format_func=lambda k: user_map[k],
                    )
                else:
                    st.info("No approved employees found.")
            elif scope == "Clinic":
                if locations:
                    loc_opts = sorted(locations.keys(), key=lambda k: locations[k])
                    target_loc_id = st.selectbox(
                        "Select Clinic",
                        options=loc_opts,
                        format_func=lambda k: locations[k],
                    )
                else:
                    st.info("No clinics found.")

        note_text = st.text_area("Note", placeholder="Enter persistent admin note...")
        if st.button("Save Admin Note", type="primary"):
            if not note_text.strip():
                st.error("Please enter a note.")
            elif scope == "Employee" and not target_opid:
                st.error("Please select an employee.")
            elif scope == "Clinic" and target_loc_id is None:
                st.error("Please select a clinic.")
            else:
                create_admin_note(
                    scope=scope,
                    note_text=note_text,
                    created_by_opid=admin_opid,
                    target_opid=target_opid,
                    target_location_id=target_loc_id,
                    is_public=False,
                    show_on_calendar=False,
                )
                st.toast("Admin note saved.", icon="✅")
                st.rerun()

    st.divider()
    filter_scope = st.selectbox("Filter Notes", ["All", "General", "Employee", "Clinic"])
    notes = get_admin_notes(scope=None if filter_scope == "All" else filter_scope)
    if not notes:
        st.info("No notes found.")
        return

    for n in notes:
        nid = n["NOTE_ID"]
        header = f"**[{n['SCOPE']}]**"
        if n["SCOPE"] == "Employee" and n.get("TARGET_OPID"):
            header += f" {user_map.get(str(n['TARGET_OPID']), n['TARGET_OPID'])}"
        elif n["SCOPE"] == "Clinic" and n.get("TARGET_LOCATION_ID") is not None:
            header += f" {locations.get(int(n['TARGET_LOCATION_ID']), n['TARGET_LOCATION_ID'])}"

        if n.get("SHOW_ON_CALENDAR"):
            vis = "Public" if n.get("IS_PUBLIC") else "Admin Only"
            header += f" · 📅 {str(n.get('START_DATE'))[:10]} to {str(n.get('END_DATE') or n.get('START_DATE'))[:10]} ({vis})"

        with st.container(border=True):
            col_n1, col_n2 = st.columns([5, 1])
            with col_n1:
                st.markdown(header)
                st.write(n["NOTE_TEXT"])
            with col_n2:
                if st.button("Delete", key=f"del_admin_note_{nid}"):
                    delete_admin_note(nid)
                    st.toast("Note deleted.", icon="🗑️")
                    st.rerun()


def _render_admin_instructions_tab():
    st.subheader("Float Admin Guide")
    st.markdown(
        """
        ### 1. Matching & Unmatching Shifts
        1. **To Match:** Click an **Open Request** (🔴 Red = MA, 🟠 Orange = CSS) and an **Available Staff** block (🔵 Blue = MA, 🟣 Purple = CSS) on the **same day** to pair them.
        2. **Half-Day Splitting:**
           - **Full Day Request + Half-Day Staff:** Fills that half and automatically opens a request for the remaining half.
           - **Half-Day Request + Full Day Staff:** Fills that half and leaves the other half available for the employee.
           - AM shifts appear on the **left half**; PM shifts appear on the **right half**.
        3. **To Unmatch or Resolve a Conflict:** Click any **Matched** (🟢 Green = MA, 🟦 Teal = CSS) or **Conflict** (🟡 Yellow) block and choose the **Reason for un-matching** (`Admin Decision`, `Clinic Request`, `Employee Sick`, or `Availability Change`). Every unmatch is logged for reporting.

        ### 2. Calendar Layout & Summary
        - **Daily Order:** Notes & Blocked Days → Matched **MA** (Green) → Matched **CSS** (Teal) → Open **MA** Requests & Staff → Open **CSS** Requests & Staff.
        - **Month Navigation & KPIs:** Use **Today / ◀ / ▶** above the calendar to switch months. The summary metrics reflect the displayed month *(and from today forward for the current month)*.
        - **Export Calendar:** Click **📸 Export Calendar as Image** below the calendar to save a PNG.

        ### 3. Blocking Days & Notes
        - **Block / Unblock Days:** Expand **Block / Unblock Days** to close a date (or click a `🚫 Blocked` block to unblock it).
        - **Calendar Notes:** Click or drag across dates—or click **+ Calendar Note**—to post an **Admin Only** (`🔒`) or **Public** (`📌`) note.
        - **Persistent Notes:** Use the **Admin Notes** tab for private General, Employee, or Clinic notes.

        ### 4. Users, SuperAdmin, Clinics & Data
        - **SuperAdmin Tab:** Directly edit a specific Clinic's requests or Employee's availability (bypasses the 15th cutoff).
        - **User Approvals & Management:** Approve/reject signups and clinic change requests (sends automated email alerts when configured), filter users by role, edit profiles/preferences (OPID is locked), or click **Manually Add New User** to pre-approve someone before their first login.
        - **Clinics Tab:** Add clinics, toggle active status, and see which Managers/Directors are assigned to each clinic.
        - **Data Tab:** View daily/weekly/monthly request & fill-rate averages, **Unmatch & Conflict Tracking**, and download CSV reports.
        """
    )


def _render_superadmin_tab():
    admin_opid = st.session_state.get("current_user_opid", "ADMIN")
    mode = st.radio(
        "Manage Calendar For",
        ["Clinic Requests", "Employee Availability"],
        horizontal=True,
        key="sa_mode_radio",
    )

    _show_save_skip_warnings()
    blocked_days = get_blocked_days()
    public_notes = get_calendar_notes(public_only=True)

    if mode == "Clinic Requests":
        locations = get_all_locations(include_inactive=False)
        if not locations:
            st.info("No active clinics found.")
            return
        user_names = get_all_user_names()
        loc_opts = sorted(locations.keys(), key=lambda k: locations[k])

        c1, c2, c3, c4, c5, c6 = st.columns([2, 1.3, 1.3, 0.9, 1, 1], vertical_alignment="bottom")
        with c1:
            sa_loc_id = st.selectbox(
                "Select Clinic",
                options=loc_opts,
                format_func=lambda k: locations[k],
                key="sa_clinic_select",
            )
        with c2:
            req_type = st.selectbox(
                "Float Position Needed",
                options=["Clinical", "NonClinical"],
                format_func=format_staff_type,
                key="sa_req_type",
            )
        with c3:
            shift_period = st.selectbox(
                "Shift Length",
                options=SHIFT_PERIODS,
                format_func=format_shift_period,
                key="sa_req_shift",
            )
        with c4:
            if st.session_state.pop("_reset_sa_req_count", False):
                st.session_state["sa_req_count"] = 1
            sa_req_count = st.selectbox("Staff Needed", options=[1, 2, 3], index=0, key="sa_req_count")

        if st.session_state.get("sa_loaded_loc_id") != sa_loc_id:
            db_requests = get_requests(location_id=sa_loc_id)
            events = []
            for r in db_requests:
                status = r["STATUS"]
                r_shift = r.get("SHIFT_PERIOD", "Full")
                r_slot = int(r.get("SLOT_INDEX", 1))
                assigned_opid = r.get("ASSIGNED_OPID")
                staff_name = user_names.get(str(assigned_opid), f"OPID {assigned_opid}") if assigned_opid else None
                bg_color = "red" if r["REQUEST_TYPE"] == "Clinical" else "orange"
                if status == "Filled":
                    bg_color = _matched_bg_color(r["REQUEST_TYPE"])
                elif status == "Conflict":
                    bg_color = "yellow"
                p_name = locations.get(r["LOCATION_ID"], f"Location {r['LOCATION_ID']}")
                events.append({
                    "id": f"evt_m_{r['REQUEST_DATE']}_{r['LOCATION_ID']}_{r['REQUEST_TYPE']}_{r_shift}_{r_slot}",
                    "title": _format_manager_title(p_name, r["REQUEST_TYPE"], r_shift, status, staff_name),
                    "start": str(r["REQUEST_DATE"]),
                    "backgroundColor": bg_color,
                    "textColor": "black" if bg_color == "yellow" else "",
                    "classNames": _shift_classes(r_shift),
                    "location_id": r["LOCATION_ID"],
                    "practice_name": p_name,
                    "req_type": r["REQUEST_TYPE"],
                    "shift_period": r_shift,
                    "slot_index": r_slot,
                    "status": status,
                    "assigned_opid": assigned_opid,
                    "staff_name": staff_name,
                    "created_by_opid": r["CREATED_BY_OPID"],
                    "db_id": r["REQUEST_ID"],
                })
            st.session_state.sa_mgr_events = events
            st.session_state.sa_draft_mgr_events = [dict(e) for e in events]
            st.session_state.sa_loaded_loc_id = sa_loc_id

        with c5:
            if st.button("Save Changes", type="primary", width="stretch", key="sa_mgr_save"):
                removed_ids = {e["id"] for e in st.session_state.sa_mgr_events} - {e["id"] for e in st.session_state.sa_draft_mgr_events}
                st.session_state.sa_mgr_events = [dict(e) for e in st.session_state.sa_draft_mgr_events]
                skipped = sync_manager_events(st.session_state.sa_mgr_events, sa_loc_id, removed_ids=removed_ids)
                st.session_state.pop("sa_loaded_loc_id", None)
                st.session_state.pop("admin_events_loaded", None)
                st.session_state.pop("data_tab_requests", None)
                _finish_calendar_save(skipped, f"Saved requests for {locations[sa_loc_id]}.")
                st.rerun()
        with c6:
            if st.button("Cancel", width="stretch", key="sa_mgr_cancel"):
                st.session_state.sa_draft_mgr_events = [dict(e) for e in st.session_state.sa_mgr_events]
                st.session_state.sa_mgr_cal_key = st.session_state.get("sa_mgr_cal_key", 0) + 1
                st.toast("Changes discarded.", icon="↩️")
                st.rerun()

        if st.session_state.sa_mgr_events != st.session_state.sa_draft_mgr_events:
            st.info("You have unsaved changes. Click 'Save Changes' to apply them.")

        cal_events = [dict(e, sort_order=2) for e in st.session_state.sa_draft_mgr_events]
        cal_events.extend(_build_blocked_events(blocked_days))
        cal_events.extend(_build_calendar_note_events(public_notes))
        if "sa_mgr_cal_key" not in st.session_state:
            st.session_state.sa_mgr_cal_key = 0

        _render_month_nav("sa_mgr_cal_initial_date", "sa_mgr_cal_key", "sa_mgr")
        cal_state = calendar(
            events=cal_events,
            options=_with_saved_month({**CALENDAR_OPTIONS, "headerToolbar": False}, "sa_mgr_cal_initial_date"),
            custom_css=CALENDAR_CSS,
            key=f"sa_mgr_cal_{st.session_state.sa_mgr_cal_key}_{sa_loc_id}",
        )
        _sync_calendar_iframe_height()
        _render_calendar_export_button()
        _save_viewed_month(cal_state, "sa_mgr_cal_initial_date")

        sel_date = None
        if cal_state:
            if cal_state.get("dateClick"):
                sel_date = (cal_state["dateClick"].get("dateStr") or cal_state["dateClick"].get("date"))[:10]
            elif cal_state.get("select"):
                sel_date = cal_state["select"].get("start", "")[:10]

        if sel_date:
            action = f"sa_mgr_date_{sel_date}_{sa_loc_id}_{req_type}_{shift_period}_{sa_req_count}"
            if st.session_state.get("sa_last_mgr_action") != action:
                st.session_state.sa_last_mgr_action = action
                if sel_date in blocked_days:
                    st.toast(f"{sel_date} is blocked: {blocked_days[sel_date]}", icon="🚫")
                else:
                    same_day = [
                        e for e in st.session_state.sa_draft_mgr_events
                        if e["start"] == sel_date
                        and e.get("req_type") == req_type
                        and e.get("shift_period", "Full") == shift_period
                    ]
                    used_slots = {int(e.get("slot_index", 1)) for e in same_day}
                    to_add = [s for s in (1, 2, 3) if s not in used_slots][:sa_req_count]
                    if not to_add:
                        st.toast("Maximum of 3 requests per day for this type and shift already reached.", icon="ℹ️")
                    else:
                        bg_color = "red" if req_type == "Clinical" else "orange"
                        p_name = locations[sa_loc_id]
                        for slot_idx in to_add:
                            st.session_state.sa_draft_mgr_events.append({
                                "title": _format_manager_title(p_name, req_type, shift_period, "Open"),
                                "start": sel_date,
                                "backgroundColor": bg_color,
                                "classNames": _shift_classes(shift_period),
                                "location_id": sa_loc_id,
                                "practice_name": p_name,
                                "req_type": req_type,
                                "shift_period": shift_period,
                                "slot_index": slot_idx,
                                "status": "Open",
                                "assigned_opid": None,
                                "staff_name": None,
                                "created_by_opid": admin_opid,
                                "id": f"evt_m_{sel_date}_{sa_loc_id}_{req_type}_{shift_period}_{slot_idx}",
                            })
                        st.session_state.sa_mgr_cal_key += 1
                        if sa_req_count != 1:
                            st.session_state["_reset_sa_req_count"] = True
                        st.rerun()

        if cal_state and cal_state.get("eventClick"):
            eid = cal_state["eventClick"]["event"]["id"]
            action = f"sa_mgr_evt_{eid}"
            if st.session_state.get("sa_last_mgr_action") != action:
                st.session_state.sa_last_mgr_action = action
                evt = next((e for e in st.session_state.sa_draft_mgr_events if e["id"] == eid), None)
                if evt:
                    if evt.get("status") in ("Filled", "Conflict"):
                        st.toast("Unmatch Filled/Conflict shifts from Schedule & Matching.", icon="ℹ️")
                    else:
                        st.session_state.sa_draft_mgr_events = [
                            e for e in st.session_state.sa_draft_mgr_events if e["id"] != eid
                        ]
                        st.session_state.sa_mgr_cal_key += 1
                        if sa_req_count != 1:
                            st.session_state["_reset_sa_req_count"] = True
                        st.rerun()

    else:
        approved_users = [
            u for u in get_all_users(status_filter="Approved")
            if u["ROLE"] in ("CLINICALFLOAT", "NONCLINICALFLOAT")
        ]
        if not approved_users:
            st.info("No approved MA or CSS employees found.")
            return

        emp_map = {str(u["OPID"]): u for u in sorted(approved_users, key=lambda x: x["FULL_NAME"])}
        c1, c2, c3, c4 = st.columns([2.5, 1.8, 1, 1], vertical_alignment="bottom")
        with c1:
            sa_opid = st.selectbox(
                "Select Employee",
                options=list(emp_map.keys()),
                format_func=lambda k: f"{emp_map[k]['FULL_NAME']} ({'MA' if emp_map[k]['ROLE'] == 'CLINICALFLOAT' else 'CSS'}) · OPID {k}",
                key="sa_emp_select",
            )
        with c2:
            shift_period = st.selectbox(
                "Shift Length",
                options=SHIFT_PERIODS,
                format_func=format_shift_period,
                key="sa_emp_shift",
            )

        emp = emp_map[sa_opid]
        emp_name = emp["FULL_NAME"]
        emp_type = AuthManager.get_float_type(emp["ROLE"]) or "Clinical"

        if st.session_state.get("sa_loaded_opid") != sa_opid:
            all_locs = get_all_locations(include_inactive=True)
            db_avail = get_availability(opid=sa_opid)
            events = []
            for a in db_avail:
                status = a["STATUS"]
                a_shift = a.get("SHIFT_PERIOD", "Full")
                assigned_loc_id = a.get("ASSIGNED_LOCATION_ID")
                assigned_clinic = all_locs.get(int(assigned_loc_id)) if assigned_loc_id is not None else None
                bg_color = "blue" if emp_type == "Clinical" else "purple"
                if status == "Assigned":
                    bg_color = _matched_bg_color(emp_type)
                elif status == "Conflict":
                    bg_color = "yellow"
                events.append({
                    "id": f"evt_{a['AVAILABLE_DATE']}_{sa_opid}_{a_shift}",
                    "title": _format_float_title(emp_name, emp_type, a_shift, status, assigned_clinic=assigned_clinic),
                    "start": str(a["AVAILABLE_DATE"]),
                    "backgroundColor": bg_color,
                    "textColor": "black" if bg_color == "yellow" else "white",
                    "classNames": _shift_classes(a_shift, is_clinic=False),
                    "staff_type": emp_type,
                    "shift_period": a_shift,
                    "status": status,
                    "opid": sa_opid,
                    "staff_name": emp_name,
                    "assigned_clinic": assigned_clinic,
                    "matched_req_id": a.get("MATCHED_REQ_ID"),
                    "db_id": a["AVAILABILITY_ID"],
                })
            st.session_state.sa_flt_events = events
            st.session_state.sa_draft_flt_events = [dict(e) for e in events]
            st.session_state.sa_loaded_opid = sa_opid

        with c3:
            if st.button("Save Changes", type="primary", width="stretch", key="sa_flt_save"):
                removed_ids = {e["id"] for e in st.session_state.sa_flt_events} - {e["id"] for e in st.session_state.sa_draft_flt_events}
                st.session_state.sa_flt_events = [dict(e) for e in st.session_state.sa_draft_flt_events]
                skipped = sync_float_events(st.session_state.sa_flt_events, sa_opid, removed_ids=removed_ids)
                st.session_state.pop("sa_loaded_opid", None)
                st.session_state.pop("admin_events_loaded", None)
                _finish_calendar_save(skipped, f"Saved availability for {emp_name}.")
                st.rerun()
        with c4:
            if st.button("Cancel", width="stretch", key="sa_flt_cancel"):
                st.session_state.sa_draft_flt_events = [dict(e) for e in st.session_state.sa_flt_events]
                st.session_state.sa_flt_cal_key = st.session_state.get("sa_flt_cal_key", 0) + 1
                st.toast("Changes discarded.", icon="↩️")
                st.rerun()

        if st.session_state.sa_flt_events != st.session_state.sa_draft_flt_events:
            st.info("You have unsaved changes. Click 'Save Changes' to apply them.")

        cal_events = [dict(e, sort_order=2) for e in st.session_state.sa_draft_flt_events]
        cal_events.extend(_build_blocked_events(blocked_days))
        cal_events.extend(_build_calendar_note_events(public_notes))
        if "sa_flt_cal_key" not in st.session_state:
            st.session_state.sa_flt_cal_key = 0

        _render_month_nav("sa_flt_cal_initial_date", "sa_flt_cal_key", "sa_flt")
        cal_state = calendar(
            events=cal_events,
            options=_with_saved_month({**CALENDAR_OPTIONS, "headerToolbar": False}, "sa_flt_cal_initial_date"),
            custom_css=CALENDAR_CSS,
            key=f"sa_flt_cal_{st.session_state.sa_flt_cal_key}_{sa_opid}",
        )
        _sync_calendar_iframe_height()
        _render_calendar_export_button()
        _save_viewed_month(cal_state, "sa_flt_cal_initial_date")

        sel_date = None
        if cal_state:
            if cal_state.get("dateClick"):
                sel_date = (cal_state["dateClick"].get("dateStr") or cal_state["dateClick"].get("date"))[:10]
            elif cal_state.get("select"):
                sel_date = cal_state["select"].get("start", "")[:10]

        if sel_date:
            action = f"sa_flt_date_{sel_date}_{sa_opid}_{shift_period}"
            if st.session_state.get("sa_last_flt_action") != action:
                st.session_state.sa_last_flt_action = action
                if sel_date in blocked_days:
                    st.toast(f"{sel_date} is blocked: {blocked_days[sel_date]}", icon="🚫")
                else:
                    existing = next(
                        (
                            e for e in st.session_state.sa_draft_flt_events
                            if e["start"] == sel_date and e.get("shift_period", "Full") == shift_period
                        ),
                        None,
                    )
                    if existing:
                        if existing.get("status") in ("Assigned", "Conflict"):
                            st.toast("Unmatch Assigned/Conflict shifts from Schedule & Matching.", icon="ℹ️")
                        else:
                            st.session_state.sa_draft_flt_events = [
                                e for e in st.session_state.sa_draft_flt_events if e["id"] != existing["id"]
                            ]
                            st.session_state.sa_flt_cal_key += 1
                            st.rerun()
                    else:
                        bg_color = "blue" if emp_type == "Clinical" else "purple"
                        st.session_state.sa_draft_flt_events.append({
                            "title": _format_float_title(emp_name, emp_type, shift_period, "Available"),
                            "start": sel_date,
                            "backgroundColor": bg_color,
                            "textColor": "white",
                            "classNames": _shift_classes(shift_period, is_clinic=False),
                            "staff_type": emp_type,
                            "shift_period": shift_period,
                            "id": f"evt_{sel_date}_{sa_opid}_{shift_period}",
                            "status": "Available",
                            "opid": sa_opid,
                            "staff_name": emp_name,
                        })
                        st.session_state.sa_flt_cal_key += 1
                        st.rerun()

        if cal_state and cal_state.get("eventClick"):
            eid = cal_state["eventClick"]["event"]["id"]
            action = f"sa_flt_evt_{eid}"
            if st.session_state.get("sa_last_flt_action") != action:
                st.session_state.sa_last_flt_action = action
                evt = next((e for e in st.session_state.sa_draft_flt_events if e["id"] == eid), None)
                if evt:
                    if evt.get("status") in ("Assigned", "Conflict"):
                        st.toast("Unmatch Assigned/Conflict shifts from Schedule & Matching.", icon="ℹ️")
                    else:
                        st.session_state.sa_draft_flt_events = [
                            e for e in st.session_state.sa_draft_flt_events if e["id"] != eid
                        ]
                        st.session_state.sa_flt_cal_key += 1
                        st.rerun()


def _render_admin_data_tab():
    st.subheader("Request & Fill Rate Report")
    if "data_tab_requests" not in st.session_state:
        st.session_state.data_tab_requests = get_requests()
    raw_requests = st.session_state.data_tab_requests
    if not raw_requests:
        st.info("No request data available to generate a report.")
        return

    locations = get_all_locations(include_inactive=True)
    user_names = get_all_user_names()
    parsed = []
    for r in raw_requests:
        try:
            d = date.fromisoformat(str(r["REQUEST_DATE"])[:10])
        except ValueError:
            continue
        iso = d.isocalendar()
        assigned_opid = r.get("ASSIGNED_OPID")
        parsed.append({
            "date": d,
            "month": d.strftime("%Y-%m"),
            "week": f"{iso.year}-W{iso.week:02d}",
            "week_start": (d - timedelta(days=d.weekday())).isoformat(),
            "clinic": locations.get(r["LOCATION_ID"], f"Location {r['LOCATION_ID']}"),
            "req_type": r["REQUEST_TYPE"],
            "position": format_staff_type(r["REQUEST_TYPE"]),
            "shift": format_shift_period(r.get("SHIFT_PERIOD", "Full")),
            "status": r["STATUS"],
            "assigned_staff": user_names.get(str(assigned_opid), f"OPID {assigned_opid}") if assigned_opid else "",
            "is_filled": r["STATUS"] == "Filled",
        })

    if not parsed:
        st.info("No valid dated requests found.")
        return

    min_d = min(p["date"] for p in parsed)
    max_d = max(p["date"] for p in parsed)
    r_col1, r_col2 = st.columns(2)
    with r_col1:
        start_filter = st.date_input("Report Start Date", value=min_d, min_value=min_d, max_value=max_d, key="rep_start")
    with r_col2:
        end_filter = st.date_input("Report End Date", value=max_d, min_value=min_d, max_value=max_d, key="rep_end")

    if start_filter > end_filter:
        st.warning("Report Start Date must be on or before Report End Date.")
        return

    scoped = [p for p in parsed if start_filter <= p["date"] <= end_filter]
    if not scoped:
        st.info("No requests found in the selected date range.")
        return

    total_days = max(len({p["date"] for p in scoped}), 1)
    total_weeks = max(len({p["week"] for p in scoped}), 1)
    total_months = max(len({p["month"] for p in scoped}), 1)

    summary_rows = []
    for label, subset in [
        ("Medical Assistant", [p for p in scoped if p["req_type"] == "Clinical"]),
        ("CSS", [p for p in scoped if p["req_type"] == "NonClinical"]),
        ("All Positions", scoped),
    ]:
        total_req = len(subset)
        filled = sum(1 for p in subset if p["is_filled"])
        unfilled = total_req - filled
        fill_pct = (filled / total_req * 100.0) if total_req else 0.0
        pos_days = max(len({p["date"] for p in subset}), 1)
        pos_weeks = max(len({p["week"] for p in subset}), 1)
        pos_months = max(len({p["month"] for p in subset}), 1)
        summary_rows.append({
            "Position Type": label,
            "Total Requests": total_req,
            "Total Filled": filled,
            "Total Unfilled": unfilled,
            "Fill Rate (%)": round(fill_pct, 1),
            "Avg Requests / Day": round(total_req / pos_days, 2),
            "Avg Filled / Day": round(filled / pos_days, 2),
            "Avg Unfilled / Day": round(unfilled / pos_days, 2),
            "Avg Requests / Week": round(total_req / pos_weeks, 2),
            "Avg Filled / Week": round(filled / pos_weeks, 2),
            "Avg Unfilled / Week": round(unfilled / pos_weeks, 2),
            "Avg Requests / Month": round(total_req / pos_months, 2),
            "Avg Filled / Month": round(filled / pos_months, 2),
            "Avg Unfilled / Month": round(unfilled / pos_months, 2),
        })

    st.caption(
        f"Averages ignore empty days/weeks/months and only count active periods with requests "
        f"(**{total_days}** day(s), **{total_weeks}** week(s), and **{total_months}** month(s) overall in range)."
    )
    summary_df = pd.DataFrame(summary_rows)
    st.dataframe(
        summary_df,
        hide_index=True,
        width="stretch",
        column_config={"Fill Rate (%)": st.column_config.NumberColumn(format="%.1f%%")},
    )
    detailed_df = pd.DataFrame([
        {
            "Request Date": p["date"].isoformat(),
            "Month": p["month"],
            "Week": p["week"],
            "Clinic": p["clinic"],
            "Position Type": p["position"],
            "Shift Length": p["shift"],
            "Status": p["status"],
            "Assigned Staff": p["assigned_staff"],
        }
        for p in sorted(scoped, key=lambda x: (x["date"], x["clinic"], x["position"]))
    ])
    dl_col1, dl_col2, _ = st.columns([1.4, 1.4, 3])
    with dl_col1:
        st.download_button(
            "Download Summary Report (CSV)",
            data=summary_df.to_csv(index=False).encode("utf-8"),
            file_name=f"float_requests_summary_{start_filter}_{end_filter}.csv",
            mime="text/csv",
            width="stretch",
        )
    with dl_col2:
        st.download_button(
            "Download Detailed Report (CSV)",
            data=detailed_df.to_csv(index=False).encode("utf-8"),
            file_name=f"float_requests_detailed_{start_filter}_{end_filter}.csv",
            mime="text/csv",
            width="stretch",
        )

    with st.expander("Monthly, Weekly & Daily Breakdown by Position Type", expanded=False):
        df_scoped = pd.DataFrame(scoped)
        for heading, period_key, group_cols in [
            ("**By Month**", "monthly", ["month", "position"]),
            ("**By Week**", "weekly", ["week", "week_start", "position"]),
            ("**By Day**", "daily", ["date", "position"]),
        ]:
            grp = (
                df_scoped.groupby(group_cols, as_index=False)
                .agg(
                    Requests=("is_filled", "count"),
                    Filled=("is_filled", "sum"),
                )
            )
            grp["Unfilled"] = grp["Requests"] - grp["Filled"]
            grp["Fill Rate (%)"] = (grp["Filled"] / grp["Requests"] * 100.0).round(1)
            grp_sorted = grp.sort_values(group_cols)
            st.markdown(heading)
            st.dataframe(
                grp_sorted,
                hide_index=True,
                width="stretch",
                column_config={"Fill Rate (%)": st.column_config.NumberColumn(format="%.1f%%")},
            )
            st.download_button(
                f"Download {period_key.title()} Breakdown (CSV)",
                data=grp_sorted.to_csv(index=False).encode("utf-8"),
                file_name=f"float_requests_{period_key}_{start_filter}_{end_filter}.csv",
                mime="text/csv",
                key=f"dl_breakdown_{period_key}",
            )

    st.divider()
    _render_unmatch_tracking_report(start_filter, end_filter)

    if st.session_state.get("real_user_role") == "SUPERADMIN":
        st.divider()
        _render_superadmin_user_analytics()


def _render_unmatch_tracking_report(start_filter: date, end_filter: date):
    st.subheader("Unmatch & Conflict Tracking")
    logs = get_unmatch_logs()
    if not logs:
        st.info("No unmatch or conflict resolution history recorded yet.")
        return

    user_names = get_all_user_names()
    scoped_logs = []
    for row in logs:
        try:
            sdate = date.fromisoformat(str(row["SHIFT_DATE"])[:10])
        except ValueError:
            continue
        if start_filter <= sdate <= end_filter:
            scoped_logs.append(row)

    if not scoped_logs:
        st.info("No unmatch or conflict records in the selected date range.")
        return

    reason_counts: dict[str, int] = {}
    for row in scoped_logs:
        r_label = row["REASON"]
        reason_counts[r_label] = reason_counts.get(r_label, 0) + 1

    summary_rows = [
        {"Reason": r_label, "Initiated / Count": count}
        for r_label, count in sorted(reason_counts.items(), key=lambda x: (-x[1], x[0]))
    ]
    st.dataframe(pd.DataFrame(summary_rows), hide_index=True, width="stretch")

    detail_rows = []
    for row in scoped_logs:
        raw_ts = row.get("UNMATCHED_AT")
        ts_str = str(raw_ts)[:19] if raw_ts else ""
        if raw_ts:
            try:
                ts_str = pd.to_datetime(raw_ts, utc=True).tz_convert("America/Chicago").strftime("%Y-%m-%d %I:%M %p CT")
            except Exception:
                pass
        admin_opid = str(row.get("UNMATCHED_BY_OPID", ""))
        detail_rows.append({
            "Unmatched At": ts_str,
            "Shift Date": str(row["SHIFT_DATE"])[:10],
            "Clinic": row.get("PRACTICE_NAME", ""),
            "Position Type": format_staff_type(row.get("POSITION_TYPE", "")),
            "Shift Length": format_shift_period(row.get("SHIFT_PERIOD", "Full")),
            "Employee": row.get("EMPLOYEE_NAME", ""),
            "Initiated By": row.get("INITIATED_BY", ""),
            "Conflict": "Yes" if row.get("WAS_CONFLICT") else "No",
            "Reason": row.get("REASON", ""),
            "Unmatched By": user_names.get(admin_opid, admin_opid),
        })

    detail_df = pd.DataFrame(detail_rows)
    st.dataframe(detail_df, hide_index=True, width="stretch")
    st.download_button(
        "Download Unmatch & Conflict Report (CSV)",
        data=detail_df.to_csv(index=False).encode("utf-8"),
        file_name=f"unmatch_tracking_{start_filter}_{end_filter}.csv",
        mime="text/csv",
        key="dl_unmatch_tracking_csv",
    )


def _render_superadmin_user_analytics():
    st.subheader("User Analytics (SuperAdmin Only)")
    all_users = get_all_users()
    if not all_users:
        st.info("No user records found.")
        return

    now_utc = pd.Timestamp.now(tz="UTC")
    rows = []
    active_7d = 0
    active_30d = 0
    ever_logged_in = 0
    never_logged_in = 0

    for u in all_users:
        raw_ll = u.get("LAST_LOGIN_AT")
        ll_display = "Never"
        if raw_ll:
            ever_logged_in += 1
            try:
                ll_ts = pd.to_datetime(raw_ll, utc=True)
                delta = now_utc - ll_ts
                if delta <= pd.Timedelta(days=7):
                    active_7d += 1
                if delta <= pd.Timedelta(days=30):
                    active_30d += 1
                ll_display = ll_ts.tz_convert("America/Chicago").strftime("%Y-%m-%d %I:%M %p CT")
            except Exception:
                ll_display = str(raw_ll)[:19]
        else:
            never_logged_in += 1

        raw_created = u.get("CREATED_AT")
        created_display = str(raw_created)[:10] if raw_created else ""
        rows.append({
            "Full Name": u["FULL_NAME"],
            "Email": u["EMAIL"],
            "OPID": u["OPID"],
            "Role": ROLE_LABELS.get(u["ROLE"], u["ROLE"]),
            "Status": u["APPROVAL_STATUS"],
            "Login Count": int(u.get("LOGIN_COUNT") or 0),
            "Last Logged In": ll_display,
            "Created Date": created_display,
        })

    approved_count = sum(1 for u in all_users if u["APPROVAL_STATUS"] == "Approved")
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Total Users", len(all_users))
    m2.metric("Approved Users", approved_count)
    m3.metric("Active (Last 7 Days)", active_7d)
    m4.metric("Active (Last 30 Days)", active_30d)
    m5.metric("Never Logged In", never_logged_in)

    analytics_df = pd.DataFrame(rows)
    st.dataframe(analytics_df, hide_index=True, width="stretch")
    st.download_button(
        "Download User Analytics (CSV)",
        data=analytics_df.to_csv(index=False).encode("utf-8"),
        file_name=f"user_analytics_{date.today().isoformat()}.csv",
        mime="text/csv",
        key="dl_user_analytics_csv",
    )


def admin_dashboard():
    col_title, col_refresh = st.columns([6, 1], vertical_alignment="center")
    with col_title:
        st.header("Float Admin Dashboard")
    with col_refresh:
        if st.button("Refresh", type="primary", width="stretch"):
            st.cache_data.clear()
            st.session_state.pop("admin_events_loaded", None)
            st.session_state.pop("data_tab_requests", None)
            st.session_state.pop("sa_loaded_loc_id", None)
            st.session_state.pop("sa_loaded_opid", None)
            st.rerun()

    sections = [
        "Schedule & Matching",
        "SuperAdmin",
        "Admin Notes",
        "User Approvals & Management",
        "Clinics",
        "Data",
        "Instructions",
    ]
    active_section = st.segmented_control(
        "Admin Section",
        options=sections,
        default="Schedule & Matching",
        label_visibility="collapsed",
        key="admin_active_section",
        width="stretch",
    )
    if not active_section:
        active_section = "Schedule & Matching"

    if active_section == "Schedule & Matching":
        _render_admin_matching_tab()
    elif active_section == "SuperAdmin":
        _render_superadmin_tab()
    elif active_section == "Admin Notes":
        _render_admin_notes_tab()
    elif active_section == "User Approvals & Management":
        _render_admin_users_tab()
    elif active_section == "Clinics":
        _render_admin_clinics_tab()
    elif active_section == "Data":
        _render_admin_data_tab()
    elif active_section == "Instructions":
        _render_admin_instructions_tab()
