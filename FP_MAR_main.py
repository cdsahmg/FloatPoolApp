import base64
from pathlib import Path
import streamlit as st
from FP_MAR_dashboards import manager_dashboard, float_dashboard, admin_dashboard
from FP_MAR_database import (
    init_db,
    get_all_locations,
    get_all_users,
    get_total_user_count,
    get_user_by_identity,
    link_user_oauth_sub,
    record_user_login,
    get_user_clinics,
    register_user,
    submit_profile_change_request,
)
from FP_MAR_utils import AuthManager, ROLE_OPTIONS, ROLE_LABELS


@st.dialog("My Profile")
def profile_change_dialog(user: dict, current_clinic_ids: list[int]):
    locations = get_all_locations()
    st.write(f"**Name:** {user['FULL_NAME']}")
    st.write(f"**Email:** {user['EMAIL']}")
    st.write(f"**OPID:** {user['OPID']}")
    st.write(f"**Current Role:** {ROLE_LABELS.get(user['ROLE'], user['ROLE'])}")

    if user["ROLE"] == "MANAGER":
        approved_names = [locations[lid] for lid in current_clinic_ids if lid in locations]
        st.write(f"**Approved Clinics:** {', '.join(approved_names) if approved_names else 'None'}")

        st.divider()
        st.write("**Request Access** (requires Admin approval):")

        loc_ids = list(locations.keys())
        default_locs = [lid for lid in current_clinic_ids if lid in locations]
        req_clinics = st.multiselect(
            "Requested Clinics",
            options=loc_ids,
            default=default_locs,
            format_func=lambda lid: locations.get(lid, f"Location {lid}"),
        )
        notes = st.text_area("Notes for Admin (optional)", placeholder="e.g., Added coverage for Clinic B")

        col1, col2 = st.columns([2, 3])
        with col1:
            if st.button("Submit Request", type="primary"):
                if not req_clinics:
                    st.error("Please select at least one clinic.")
                else:
                    submit_profile_change_request(user["USER_ID"], "MANAGER", req_clinics, notes)
                    st.toast("Access change request sent to Admin for approval.", icon="✅")
                    st.rerun()
        with col2:
            if st.button("Close"):
                st.rerun()
    else:
        if st.button("Close"):
            st.rerun()


def _resolve_identity() -> tuple[str | None, str | None, str | None, bool]:
    """
    Returns (oauth_sub, email, display_name, is_dev_mode).
    Uses Microsoft OAuth (st.login / st.user) in production, or a sidebar
    simulator when [app].dev_mode = true in secrets.toml.
    """
    dev_mode = bool(st.secrets.get("app", {}).get("dev_mode", False))

    if not dev_mode:
        if not st.user.is_logged_in:
            st.title("AHMG Float Pool Schedule App")
            st.info("Sign in with your organization Microsoft account to continue.")
            if st.button("Sign in with Microsoft", type="primary"):
                st.login("microsoft")
            return None, None, None, False

        oauth_sub = getattr(st.user, "sub", None) or getattr(st.user, "email", None)
        email = getattr(st.user, "email", "")
        name = getattr(st.user, "name", email)
        return oauth_sub, email, name, False

    # Dev Mode Simulator (local testing without Azure Entra ID)
    st.sidebar.title("Dev Mode Identity")
    st.sidebar.caption("Set `dev_mode = false` in secrets for Microsoft OAuth.")

    existing_users = get_all_users()
    user_choices = ["__NEW__"] + [u["EMAIL"] for u in existing_users]
    user_labels = {"__NEW__": "Custom / New User"}
    for u in existing_users:
        role_label = ROLE_LABELS.get(u["ROLE"], u["ROLE"])
        user_labels[u["EMAIL"]] = f"{u['FULL_NAME']} ({role_label} · {u['APPROVAL_STATUS']})"

    selected_choice = st.sidebar.selectbox(
        "Quick Switch Identity",
        options=user_choices,
        format_func=lambda k: user_labels.get(k, k),
    )

    if selected_choice == "__NEW__":
        email = st.sidebar.text_input("Simulated Email", value="new.user@example.com").strip()
        name = st.sidebar.text_input("Simulated Name", value="New User").strip()
        oauth_sub = f"dev_{email.lower()}"
    else:
        matched = next(u for u in existing_users if u["EMAIL"] == selected_choice)
        email = matched["EMAIL"]
        name = matched["FULL_NAME"]
        oauth_sub = matched["OAUTH_SUB"] or f"dev_{email.lower()}"

    return oauth_sub, email, name, True


def _render_onboarding(oauth_sub: str, email: str, default_name: str):
    is_first_user = get_total_user_count() == 0
    locations = get_all_locations()
    loc_ids = list(locations.keys())

    _, center_col, _ = st.columns([1, 2, 1])
    with center_col:
        st.subheader("Account Setup")
        if is_first_user:
            st.info(
                "No users exist yet in the database. Complete this form to initialize the first **Admin** account."
            )
        else:
            st.write("Complete your profile below. An Admin will review and approve your access.")

        with st.container(border=True):
            full_name = st.text_input("Full Name", value=default_name or "")
            work_email = st.text_input("Work Email", value=email or "", placeholder="name@yourdomain.com")
            opid = st.text_input("OPID (Work ID)", placeholder="e.g., 12345")

            if is_first_user:
                role = "ADMIN"
                st.text_input("Role", value=ROLE_LABELS["ADMIN"], disabled=True)
                selected_clinics = []
            else:
                signup_roles = [r for r in ROLE_OPTIONS if r != "ADMIN"]
                role = st.radio(
                    "Requested Role",
                    options=signup_roles,
                    index=None,
                    horizontal=True,
                    format_func=lambda r: ROLE_LABELS.get(r, r),
                )
                selected_clinics = []
                if role == "MANAGER":
                    selected_clinics = st.multiselect(
                        "Clinics You Manage",
                        options=loc_ids,
                        format_func=lambda lid: locations.get(lid, f"Location {lid}"),
                    )

            submitted = st.button(
                "Create Admin Account" if is_first_user else "Submit for Admin Approval",
                type="primary",
                width="stretch",
            )

        if submitted:
            if not full_name.strip() or not work_email.strip() or not opid.strip():
                st.error("Please enter your Full Name, Work Email, and OPID.")
                return
            if "@" not in work_email:
                st.error("Please enter a valid Work Email address.")
                return
            if not AuthManager.is_allowed_domain(work_email):
                st.error("Your work email domain is not authorized for this application.")
                return
            if not role:
                st.error("Please select your Requested Role.")
                return
            if role == "MANAGER" and not selected_clinics:
                st.error("Managers / Directors must select at least one clinic.")
                return

            register_user(
                oauth_sub=oauth_sub,
                email=work_email.strip(),
                opid=opid,
                full_name=full_name,
                role=role,
                clinic_ids=selected_clinics,
                auto_approve=is_first_user,
            )
            st.toast("Profile submitted!" if not is_first_user else "Admin account created!", icon="✅")
            st.rerun()


def _render_brand_header():
    logo_candidates = [
        Path(__file__).parent / "assets" / "ahmg_logo.jpg",
        Path(r"C:\Users\cds9b7\Downloads\9e77fdc4-9e9a-4262-8454-342530dc7a29_thumb.jpg"),
    ]
    logo_path = next((p for p in logo_candidates if p.exists()), None)
    img_html = ""
    if logo_path is not None:
        b64 = base64.b64encode(logo_path.read_bytes()).decode("utf-8")
        img_html = f'<img src="data:image/jpeg;base64,{b64}" style="height: 44px; width: auto;" alt="AdventHealth Logo" />'

    st.markdown(
        f"""
        <div style="text-align: center; margin-bottom: 0.75rem;">
            <div style="display: flex; align-items: center; justify-content: center; gap: 12px;">
                {img_html}
                <span style="font-size: 1.65rem; font-weight: 700; line-height: 1.2;">
                    AdventHealth Medical Group Mid-America
                </span>
            </div>
            <div style="font-size: 1.15rem; font-weight: 600; color: #4b5563; margin-top: 2px;">
                Float Pool Schedule App
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def main():
    dev_mode = bool(st.secrets.get("app", {}).get("dev_mode", False))
    st.set_page_config(
        page_title="AHMG Float Pool Schedule App",
        layout="wide",
        initial_sidebar_state="expanded" if dev_mode else "collapsed",
    )
    sidebar_css = "" if dev_mode else "[data-testid='stSidebar'], [data-testid='collapsedControl'] { display: none; }"
    st.markdown(
        f"<style>.block-container {{ padding-top: 3.5rem; }} hr {{ margin: 0.75rem 0 !important; }} {sidebar_css}</style>",
        unsafe_allow_html=True,
    )
    _render_brand_header()
    init_db()

    oauth_sub, email, display_name, is_dev_mode = _resolve_identity()
    if not oauth_sub:
        return

    if not AuthManager.is_allowed_domain(email):
        st.error("Access denied: your email domain is not authorized for this application.")
        if not is_dev_mode and st.button("Log out"):
            st.logout()
        return

    # Clear cached drafts if switching users in the same browser session
    if st.session_state.get("_active_oauth_sub") != oauth_sub:
        AuthManager.clear_calendar_drafts()
        st.session_state["_active_oauth_sub"] = oauth_sub

    user = get_user_by_identity(oauth_sub=oauth_sub, email=email)

    if user is None:
        _render_onboarding(oauth_sub, email, display_name)
        return

    if not is_dev_mode and oauth_sub and not user.get("OAUTH_SUB"):
        link_user_oauth_sub(user["USER_ID"], oauth_sub)
        user["OAUTH_SUB"] = oauth_sub

    st.session_state.real_user_role = user["ROLE"]
    if st.session_state.get("_login_recorded_uid") != user["USER_ID"]:
        record_user_login(user["USER_ID"])
        st.session_state["_login_recorded_uid"] = user["USER_ID"]

    status = user["APPROVAL_STATUS"]
    if status == "Pending":
        st.title("Account Pending Approval")
        st.info(
            f"Hi **{user['FULL_NAME']}**, your account request (**{ROLE_LABELS.get(user['ROLE'], user['ROLE'])}**) "
            "is waiting for Admin approval."
        )
        if st.button("Refresh Status", type="primary"):
            st.rerun()
        if not is_dev_mode and st.button("Log out"):
            st.logout()
        return

    if status in ("Rejected", "Disabled"):
        st.error(f"Your account status is **{status}**. Please contact a Float Admin for assistance.")
        if not is_dev_mode and st.button("Log out"):
            st.logout()
        return

    # SuperAdmin-only user switcher (impersonate any approved user to inspect their experience)
    active_user = user
    if user["ROLE"] == "SUPERADMIN":
        switchable_users = get_all_users(status_filter="Approved")
        user_map = {u["USER_ID"]: u for u in switchable_users}
        if st.session_state.pop("_reset_sa_imp", False) or st.session_state.get("superadmin_impersonate_select") not in user_map:
            st.session_state["superadmin_impersonate_select"] = None

        sa_c1, sa_c2 = st.columns([4.5, 1], vertical_alignment="bottom")
        with sa_c1:
            selected_imp = st.selectbox(
                "SuperAdmin: View App As User",
                options=[None] + list(user_map.keys()),
                format_func=lambda uid: (
                    f"Myself ({user['FULL_NAME']} — Super Admin)"
                    if uid is None
                    else f"{user_map[uid]['FULL_NAME']} · {ROLE_LABELS.get(user_map[uid]['ROLE'], user_map[uid]['ROLE'])} · {user_map[uid]['EMAIL']}"
                ),
                key="superadmin_impersonate_select",
            )
        with sa_c2:
            if selected_imp is not None and st.button("Exit User View", width="stretch", key="sa_exit_view"):
                st.session_state["_reset_sa_imp"] = True
                st.session_state["_prev_sa_imp_uid"] = None
                AuthManager.clear_calendar_drafts()
                st.rerun()

        if st.session_state.get("_prev_sa_imp_uid") != selected_imp:
            st.session_state["_prev_sa_imp_uid"] = selected_imp
            AuthManager.clear_calendar_drafts()

        if selected_imp is not None and selected_imp in user_map:
            active_user = user_map[selected_imp]
            st.warning(
                f"Viewing as **{active_user['FULL_NAME']}** "
                f"({ROLE_LABELS.get(active_user['ROLE'], active_user['ROLE'])}) — "
                "changes you save will affect this user's schedule."
            )

    # Approved user: populate session context
    role_code = active_user["ROLE"]
    internal_role = AuthManager.map_permission_to_role(role_code)
    approved_clinics = get_user_clinics(active_user["USER_ID"])

    st.session_state.current_user_id = active_user["USER_ID"]
    st.session_state.current_opid = str(active_user["OPID"])
    st.session_state.current_user_opid = str(active_user["OPID"])
    st.session_state.current_user_name = active_user["FULL_NAME"]
    st.session_state.user_role = internal_role
    st.session_state.user_type = AuthManager.get_float_type(role_code)
    st.session_state.approved_clinic_ids = approved_clinics

    # Route to role dashboard
    if internal_role == "Manager":
        manager_dashboard()
    elif internal_role == "Float":
        float_dashboard()
    elif internal_role == "FloatAdmin":
        admin_dashboard()
    else:
        st.error("Unknown role mapping. Please contact an Admin.")

    # Bottom footer with account summary, My Profile, and Log out
    st.divider()
    col_f1, col_f2, col_f3 = st.columns([4.5, 1, 1], vertical_alignment="center")
    with col_f1:
        prefix = "Viewing as" if active_user["USER_ID"] != user["USER_ID"] else "Signed in as"
        st.caption(f"{prefix} **{active_user['FULL_NAME']}** · {ROLE_LABELS.get(role_code, role_code)} · OPID `{active_user['OPID']}`")
    with col_f2:
        if st.button("My Profile", width="stretch"):
            profile_change_dialog(active_user, approved_clinics)
    with col_f3:
        if not is_dev_mode and st.button("Log out", width="stretch"):
            st.logout()


if __name__ == "__main__":
    main()
