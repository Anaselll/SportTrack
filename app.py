"""SportTrack Streamlit application.

UI layer only: delegates business logic, validation, metrics, weekly analysis,
consistency checks, and CSV persistence to modules in ``src/``.
Dates stay ISO strings (YYYY-MM-DD) and durations stay in minutes internally;
minutes are converted to H:MM strictly for display.
"""

from datetime import date
import math
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from src.auth import verify_admin_credentials
from src.consistency import RULES_DOC_PATH, check_session, find_suspicious_sessions
from src.metrics import cumulative_duration, speed_kmh
from src.ml_isolation import (
    DEFAULT_BASELINE_PATH,
    DEFAULT_MODEL_PATH,
    is_anomaly,
    load_models,
    score_session,
)
from src.models import ACTIVITIES, Session
from src.report import DEFAULT_REPORTS_DIR, generate_athlete_report
from src.storage import (
    DEFAULT_CSV_PATH,
    add_user,
    export_sessions_csv,
    get_database_url,
    import_csv_to_db,
    load_sessions,
    load_sessions_with_fallback,
    load_users,
    save_sessions_with_fallback,
)
from src.validation import validate_session
from src.weekly import (
    iso_week_key,
    last_two_iso_weeks,
    weekly_goal_status,
    weekly_series_with_gaps,
)
from ui_style import (
    ACCENT_GREEN,
    ACTIVITY_COLORS,
    apply_style,
    kpi_card,
    render_session_row,
)

DEFAULT_GOAL_MIN = 180
BANNER_PATH = Path(__file__).resolve().parent / "assets" / "banner.svg"
NAV_ITEMS = ["Tableau de bord", "Séances", "Analyse", "Rapport"]

st.set_page_config(
    page_title="SportTrack — Suivi des performances sportives",
    layout="wide",
    initial_sidebar_state="expanded",
)
apply_style()


def format_duration_hm(minutes: float) -> str:
    """Format a duration in minutes as ``H:MM`` for display only."""
    sign = "-" if minutes < 0 else ""
    total_minutes = int(round(abs(minutes)))
    hours, mins = divmod(total_minutes, 60)
    return f"{sign}{hours}:{mins:02d}"


def _session_label(global_idx: int, session: Session) -> str:
    """Build a readable selector label for a session."""
    return (
        f"#{global_idx + 1} · {session.date} · {session.activity} · "
        f"{format_duration_hm(session.duration_min)} · {session.distance_km:.2f} km"
    )


def _init_state() -> None:
    """Initialize all application session-state keys in one place."""
    st.session_state.setdefault("db_url", get_database_url())
    st.session_state.setdefault("storage_backend", "mysql")
    st.session_state.setdefault("load_error", None)
    st.session_state.setdefault("pending_delete_index", None)
    st.session_state.setdefault("action_feedback", None)
    st.session_state.setdefault("weekly_goal_min", DEFAULT_GOAL_MIN)
    st.session_state.setdefault("generated_reports", {})
    st.session_state.setdefault("users", [])

    if "sessions" not in st.session_state:
        try:
            sessions, users, backend = load_sessions_with_fallback(
                st.session_state.db_url,
                DEFAULT_CSV_PATH,
            )
            st.session_state.sessions = sessions
            st.session_state.users = users
            st.session_state.storage_backend = backend
        except ValueError as exc:
            st.session_state.sessions = []
            st.session_state.users = []
            st.session_state.storage_backend = "csv"
            st.session_state.load_error = str(exc)


def _request_delete(global_idx: int) -> None:
    """Stage a session index for deletion confirmation."""
    st.session_state.pending_delete_index = global_idx


def _cancel_delete() -> None:
    """Cancel any pending deletion request."""
    st.session_state.pending_delete_index = None


def _confirm_delete() -> None:
    """Delete the staged session after explicit user confirmation."""
    idx = st.session_state.pending_delete_index
    sessions: list[Session] = st.session_state.sessions
    if idx is not None and 0 <= idx < len(sessions):
        removed = sessions.pop(idx)
        backend = save_sessions_with_fallback(
            sessions, st.session_state.db_url, DEFAULT_CSV_PATH
        )
        st.session_state.storage_backend = backend
        st.session_state.sessions = sessions
        st.session_state.action_feedback = (
            "success",
            (
                f"Séance supprimée pour {removed.athlete} le {removed.date} "
                f"({removed.activity}, {format_duration_hm(removed.duration_min)})."
            ),
        )
    st.session_state.pending_delete_index = None


@st.dialog("Importer CSV vers MySQL")
def _open_import_csv_dialog() -> None:
    """Render a modal dialog to import a CSV file into the MySQL database."""
    uploaded_file = st.file_uploader(
        "Choisir un fichier CSV",
        type=["csv"],
        help="Colonnes requises : athlete, date, activity, duration_min, distance_km.",
    )
    replace_existing = st.checkbox(
        "Remplacer les séances existantes dans MySQL",
        value=False,
    )
    if st.button("Importer vers MySQL", type="primary", width="stretch"):
        if uploaded_file is None:
            st.warning("Veuillez sélectionner un fichier CSV.")
            return
        try:
            count = import_csv_to_db(
                uploaded_file.getvalue(),
                url=st.session_state.db_url,
                replace=replace_existing,
            )
            st.session_state.sessions = load_sessions(st.session_state.db_url)
            st.session_state.users = load_users(st.session_state.db_url)
            st.session_state.load_error = None
            st.session_state.action_feedback = (
                "success",
                f"{count} séance(s) importée(s) dans MySQL.",
            )
            st.rerun()
        except ValueError as exc:
            st.error(str(exc), title="Échec de l'import CSV")


@st.dialog("Ajouter un utilisateur")
def _open_add_user_dialog() -> None:
    """Render a modal dialog form to create a new user in MySQL."""
    with st.form("dialog_add_user_form", clear_on_submit=True):
        new_name = st.text_input(
            "Nom de l'utilisateur",
            placeholder="ex. Nadia",
        )
        submitted = st.form_submit_button("Créer l'utilisateur", type="primary")

    if submitted:
        clean_name = new_name.strip()
        if not clean_name:
            st.error("Le nom de l'utilisateur ne peut pas être vide.")
            return
        if st.session_state.storage_backend == "mysql":
            try:
                created = add_user(clean_name, url=st.session_state.db_url)
                st.session_state.users = load_users(st.session_state.db_url)
                st.session_state.action_feedback = (
                    "success",
                    f"Utilisateur '{created}' ajouté à MySQL.",
                )
                st.rerun()
            except ValueError as exc:
                st.error(str(exc), title="Impossible d'ajouter l'utilisateur")
        else:
            if clean_name in st.session_state.users:
                st.error(f"L'utilisateur '{clean_name}' existe déjà.")
                return
            st.session_state.users = sorted(set(st.session_state.users) | {clean_name})
            st.session_state.action_feedback = (
                "success",
                f"Utilisateur '{clean_name}' ajouté (mode local CSV).",
            )
            st.rerun()


@st.dialog("Ajouter une séance")
def _open_add_dialog(
    default_athlete: str,
    default_date: date,
    available_users: list[str],
) -> None:
    """Render a modal dialog form to add a new validated training session."""
    if not available_users:
        st.warning("Aucun utilisateur enregistré. Ajoutez d'abord un utilisateur.")
        return

    default_idx = (
        available_users.index(default_athlete)
        if default_athlete in available_users
        else 0
    )
    with st.form("dialog_add_session_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            add_athlete = st.selectbox(
                "Utilisateur",
                options=available_users,
                index=default_idx,
            )
            add_date = st.date_input("Date", value=default_date)
            add_activity = st.selectbox("Activité", options=ACTIVITIES)
        with c2:
            add_duration = st.number_input(
                "Durée (minutes)",
                min_value=1.0,
                max_value=2000.0,
                value=45.0,
                step=5.0,
            )
            add_distance = st.number_input(
                "Distance (km)",
                min_value=0.0,
                max_value=1000.0,
                value=8.0,
                step=0.5,
            )
        submitted = st.form_submit_button("Enregistrer", type="primary")

    if submitted:
        new_session = Session(
            athlete=add_athlete.strip(),
            date=add_date.isoformat(),
            activity=add_activity,
            duration_min=float(add_duration),
            distance_km=float(add_distance),
        )
        try:
            validate_session(new_session)
        except ValueError as exc:
            st.error(str(exc), title="Séance invalide")
        else:
            updated = list(st.session_state.sessions) + [new_session]
            updated.sort(key=lambda s: (s.date, s.athlete))
            flags = check_session(new_session)
            backend = save_sessions_with_fallback(
                updated, st.session_state.db_url, DEFAULT_CSV_PATH
            )
            st.session_state.storage_backend = backend
            st.session_state.sessions = updated
            if flags:
                rules_txt = ", ".join(f"{f.rule_id}: {f.reason}" for f in flags)
                st.session_state.action_feedback = (
                    "warning",
                    f"Séance ajoutée pour {new_session.athlete}, mais signalée : {rules_txt}",
                )
            else:
                st.session_state.action_feedback = (
                    "success",
                    (
                        f"Séance ajoutée pour {new_session.athlete} le {new_session.date} "
                        f"({new_session.activity}, {format_duration_hm(new_session.duration_min)})."
                    ),
                )
            st.rerun()


def _build_sparkline(values: list[float], color: str) -> alt.Chart:
    """Build a minimal Altair line sparkline with no axes and no grid."""
    df = pd.DataFrame({"idx": list(range(len(values))), "val": values})
    return (
        alt.Chart(df)
        .mark_line(color=color, strokeWidth=2)
        .encode(
            x=alt.X("idx:Q", axis=None),
            y=alt.Y("val:Q", axis=None, scale=alt.Scale(zero=False)),
        )
        .properties(height=38, background="transparent")
        .configure_view(strokeWidth=0)
    )


def _compute_weekly_metric_series(
    sessions: list[Session],
    start_iso: str,
    end_iso: str,
) -> tuple[list[float], list[float], list[float], list[float]]:
    """Compute weekly series for count, duration, distance, and mean speed."""
    week_keys = list(
        weekly_series_with_gaps(sessions, start_date=start_iso, end_date=end_iso).keys()
    )
    grouped: dict[str, list[Session]] = {w: [] for w in week_keys}
    for session in sessions:
        key = iso_week_key(session.date)
        if key in grouped:
            grouped[key].append(session)

    counts: list[float] = []
    durations: list[float] = []
    distances: list[float] = []
    speeds: list[float] = []

    for week in week_keys:
        wk_sessions = grouped[week]
        counts.append(float(len(wk_sessions)))
        durations.append(cumulative_duration(wk_sessions))
        distances.append(sum(s.distance_km for s in wk_sessions))
        wk_speeds = [spd for s in wk_sessions if (spd := speed_kmh(s)) is not None]
        speeds.append(sum(wk_speeds) / len(wk_speeds) if wk_speeds else 0.0)

    return counts, durations, distances, speeds


def _trend_from_series(values: list[float]) -> tuple[str, str]:
    """Return formatted percentage trend and direction from the last 2 points."""
    if len(values) < 2:
        return "—", "neutral"
    prev_val, curr_val = values[-2], values[-1]
    if prev_val == 0:
        if curr_val == 0:
            return "0 %", "neutral"
        return "+100 %", "up"
    pct = ((curr_val - prev_val) / prev_val) * 100.0
    if pct > 0:
        return f"+{pct:.0f} %", "up"
    if pct < 0:
        return f"{pct:.0f} %", "down"
    return "0 %", "neutral"


def _build_timeline_chart(sessions: list[Session]) -> alt.Chart:
    """Build a swimlane Altair timeline (dates x athletes, sub-lanes per sport)."""
    rows = [
        {
            "date": s.date,
            "athlete": s.athlete,
            "activity": s.activity,
            "duration_min": round(s.duration_min, 1),
            "duration_hm": format_duration_hm(s.duration_min),
            "distance_km": round(s.distance_km, 2),
        }
        for s in sessions
    ]
    df = pd.DataFrame(rows)

    return (
        alt.Chart(df)
        .mark_circle(opacity=0.92, stroke="#0B0F0D", strokeWidth=1.2)
        .encode(
            x=alt.X(
                "date:T",
                title="Date",
                axis=alt.Axis(
                    format="%d %b",
                    tickCount=6,
                    labelColor="#94A89D",
                    titleColor="#94A89D",
                    gridColor="#1F2D26",
                    gridDash=[3, 3],
                    gridOpacity=0.5,
                    domainColor="#1F2D26",
                ),
            ),
            y=alt.Y(
                "athlete:N",
                title="Sportif",
                axis=alt.Axis(
                    labelColor="#E5F2EA",
                    labelFontWeight="bold",
                    titleColor="#94A89D",
                    grid=True,
                    gridColor="#1F2D26",
                    gridWidth=1.5,
                    ticks=False,
                    domainColor="#1F2D26",
                ),
            ),
            yOffset=alt.YOffset("activity:N"),
            size=alt.Size(
                "duration_min:Q",
                scale=alt.Scale(range=[55, 240]),
                legend=None,
            ),
            color=alt.Color(
                "activity:N",
                title="Sport",
                scale=alt.Scale(
                    domain=list(ACTIVITY_COLORS.keys()),
                    range=list(ACTIVITY_COLORS.values()),
                ),
                legend=alt.Legend(
                    orient="top",
                    titleColor="#94A89D",
                    labelColor="#E5F2EA",
                    symbolSize=120,
                ),
            ),
            tooltip=[
                alt.Tooltip("athlete:N", title="Sportif"),
                alt.Tooltip("date:T", title="Date", format="%Y-%m-%d"),
                alt.Tooltip("activity:N", title="Activité"),
                alt.Tooltip("duration_hm:N", title="Durée"),
                alt.Tooltip("distance_km:Q", title="Distance (km)", format=".2f"),
            ],
        )
        .properties(
            title=alt.TitleParams(
                text="Chronologie des séances (taille = durée)",
                color="#E5F2EA",
                fontSize=15,
                anchor="start",
            ),
            height=300,
            background="transparent",
            padding={"top": 8, "bottom": 4, "left": 4, "right": 8},
        )
        .configure_view(strokeWidth=0)
    )


def _find_ml_speed_outliers(sessions: list[Session]) -> list[tuple[Session, float, float]]:
    """Flag per-activity speed outliers (|z| > 2.5) without mixing sports."""
    outliers: list[tuple[Session, float, float]] = []
    for activity in ACTIVITIES:
        act_pairs = [
            (s, spd)
            for s in sessions
            if s.activity == activity and (spd := speed_kmh(s)) is not None
        ]
        if len(act_pairs) < 5:
            continue
        speeds = [spd for _, spd in act_pairs]
        mean_spd = sum(speeds) / len(speeds)
        variance = sum((x - mean_spd) ** 2 for x in speeds) / len(speeds)
        std_spd = math.sqrt(variance)
        if std_spd <= 0:
            continue
        for session, spd in act_pairs:
            z_score = (spd - mean_spd) / std_spd
            if abs(z_score) > 2.5:
                outliers.append((session, spd, z_score))
    return outliers


def _build_speed_over_time_chart(sessions: list[Session]) -> alt.Chart:
    """Build an Altair faceted line chart of speed over time per activity."""
    rows = []
    for s in sorted(sessions, key=lambda item: item.date):
        spd = speed_kmh(s)
        if spd is not None:
            rows.append(
                {
                    "date": s.date,
                    "activity": s.activity,
                    "athlete": s.athlete,
                    "speed_kmh": round(spd, 2),
                }
            )
    df = pd.DataFrame(rows)

    return (
        alt.Chart(df)
        .mark_line(point=True, strokeWidth=2.5)
        .encode(
            x=alt.X(
                "date:T",
                title="Date",
                axis=alt.Axis(
                    labelColor="#94A89D",
                    titleColor="#94A89D",
                    gridColor="#1F2D26",
                    gridOpacity=0.4,
                    domainColor="#1F2D26",
                ),
            ),
            y=alt.Y(
                "speed_kmh:Q",
                title="Vitesse (km/h)",
                axis=alt.Axis(
                    labelColor="#94A89D",
                    titleColor="#94A89D",
                    gridColor="#1F2D26",
                    gridOpacity=0.4,
                    domainColor="#1F2D26",
                ),
            ),
            color=alt.Color(
                "activity:N",
                title="Sport",
                scale=alt.Scale(
                    domain=list(ACTIVITY_COLORS.keys()),
                    range=list(ACTIVITY_COLORS.values()),
                ),
                legend=alt.Legend(
                    orient="top",
                    titleColor="#94A89D",
                    labelColor="#E5F2EA",
                ),
            ),
            tooltip=[
                alt.Tooltip("athlete:N", title="Sportif"),
                alt.Tooltip("date:T", title="Date"),
                alt.Tooltip("activity:N", title="Sport"),
                alt.Tooltip("speed_kmh:Q", title="Vitesse (km/h)", format=".2f"),
            ],
        )
        .properties(width=360, height=200)
        .facet(
            row=alt.Row(
                "activity:N",
                title=None,
                header=alt.Header(labelColor="#E5F2EA", labelFontSize=13),
            )
        )
        .resolve_scale(y="independent")
        .properties(
            title=alt.TitleParams(
                text="Évolution de la vitesse par sport",
                color="#E5F2EA",
                fontSize=15,
                anchor="start",
            ),
            background="transparent",
        )
        .configure_view(strokeWidth=0)
    )


def _build_week_comparison_chart(
    sessions: list[Session],
    reference_date_iso: str,
) -> alt.Chart:
    """Build a grouped bar chart comparing this week vs previous week per activity."""
    prev_week, curr_week = last_two_iso_weeks(reference_date_iso)
    totals: dict[tuple[str, str], float] = {}
    for session in sessions:
        wk = iso_week_key(session.date)
        if wk in (prev_week, curr_week):
            key = (session.activity, wk)
            totals[key] = totals.get(key, 0.0) + session.duration_min

    rows = []
    for activity in ACTIVITIES:
        rows.append(
            {
                "activity": activity,
                "period": "Semaine précédente",
                "minutes": round(totals.get((activity, prev_week), 0.0), 1),
            }
        )
        rows.append(
            {
                "activity": activity,
                "period": "Cette semaine",
                "minutes": round(totals.get((activity, curr_week), 0.0), 1),
            }
        )
    df = pd.DataFrame(rows)

    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
        .encode(
            x=alt.X(
                "activity:N",
                sort=ACTIVITIES,
                title="Sport",
                axis=alt.Axis(
                    labelColor="#E5F2EA",
                    titleColor="#94A89D",
                    grid=False,
                    domainColor="#1F2D26",
                ),
            ),
            xOffset=alt.XOffset("period:N"),
            y=alt.Y(
                "minutes:Q",
                title="Durée (min)",
                axis=alt.Axis(
                    labelColor="#94A89D",
                    titleColor="#94A89D",
                    gridColor="#1F2D26",
                    gridOpacity=0.4,
                    domainColor="#1F2D26",
                ),
            ),
            color=alt.Color(
                "period:N",
                title="Période",
                scale=alt.Scale(
                    domain=["Semaine précédente", "Cette semaine"],
                    range=["#475569", ACCENT_GREEN],
                ),
                legend=alt.Legend(
                    orient="top",
                    titleColor="#94A89D",
                    labelColor="#E5F2EA",
                ),
            ),
            tooltip=[
                alt.Tooltip("activity:N", title="Sport"),
                alt.Tooltip("period:N", title="Période"),
                alt.Tooltip("minutes:Q", title="Durée (min)", format=".0f"),
            ],
        )
        .properties(
            title=alt.TitleParams(
                text="Comparaison hebdomadaire par sport",
                color="#E5F2EA",
                fontSize=15,
                anchor="start",
            ),
            height=290,
            background="transparent",
        )
        .configure_view(strokeWidth=0)
    )


def _render_login_gate() -> None:
    """Render the login screen and halt execution until authenticated."""
    st.session_state.setdefault("authenticated", False)
    st.session_state.setdefault("auth_username", "")

    if st.session_state.authenticated:
        return

    _, center_col, _ = st.columns([1.2, 1.4, 1.2])
    with center_col:
        st.title("SportTrack", anchor=False)
        st.markdown(
            '<p class="banner-subtitle">Connexion requise pour accéder au tableau de bord</p>',
            unsafe_allow_html=True,
        )
        with st.form("dashboard_login_form", clear_on_submit=False):
            username = st.text_input("Identifiant", placeholder="admin", key="login_user")
            password = st.text_input("Mot de passe", type="password", key="login_pass")
            submitted = st.form_submit_button("Se connecter", type="primary", width="stretch")

        if submitted:
            if verify_admin_credentials(username, password):
                st.session_state.authenticated = True
                st.session_state.auth_username = username.strip()
                st.rerun()
            else:
                st.error("Identifiant ou mot de passe incorrect.")

    st.stop()


_render_login_gate()
_init_state()

all_sessions: list[Session] = st.session_state.sessions
athletes = sorted(set(st.session_state.users) | {s.athlete for s in all_sessions})

# Date bounds for filters
if all_sessions:
    min_date_obj = date.fromisoformat(min(s.date for s in all_sessions))
    max_date_obj = date.fromisoformat(max(s.date for s in all_sessions))
else:
    min_date_obj = date.today()
    max_date_obj = date.today()

# Sidebar navigation and filters
with st.sidebar:
    st.markdown('<div class="sidebar-brand">SportTrack</div>', unsafe_allow_html=True)
    current_page = st.radio(
        "Navigation",
        options=NAV_ITEMS,
        key="nav_page",
    )

    st.divider()

    athlete_options = ["Tous"] + athletes
    selected_athlete = st.selectbox(
        "Athlète",
        options=athlete_options,
        index=0,
        key="filter_athlete",
    )

    selected_activities = st.multiselect(
        "Activités",
        options=ACTIVITIES,
        default=ACTIVITIES,
        key="filter_activities",
    )

    date_selection = st.date_input(
        "Plage de dates",
        value=(min_date_obj, max_date_obj),
        min_value=min_date_obj,
        max_value=max_date_obj,
        key="filter_dates",
    )
    if isinstance(date_selection, tuple) and len(date_selection) == 2:
        filter_start, filter_end = date_selection
    elif isinstance(date_selection, tuple) and len(date_selection) == 1:
        filter_start = filter_end = date_selection[0]
    else:
        filter_start = filter_end = date_selection

    filter_start_iso = filter_start.isoformat()
    filter_end_iso = filter_end.isoformat()

    weekly_goal_min = int(
        st.number_input(
            "Objectif hebdomadaire (min)",
            min_value=15,
            max_value=2400,
            step=15,
            key="weekly_goal_min",
        )
    )

    athlete_scoped = [
        s
        for s in all_sessions
        if selected_athlete == "Tous" or s.athlete == selected_athlete
    ]
    goal_status = weekly_goal_status(
        athlete_scoped,
        goal_min=float(weekly_goal_min),
        reference_date=filter_end_iso,
    )
    st.markdown(
        f"""
        <div class="sidebar-goal-card">
            <div class="sidebar-goal-title">Objectif hebdomadaire ({goal_status.week})</div>
            <div class="sidebar-goal-value">{format_duration_hm(goal_status.done_min)} / {format_duration_hm(goal_status.goal_min)} ({goal_status.progress_pct:.0f} %)</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.progress(min(1.0, goal_status.progress_pct / 100.0))

    backend_label = (
        "MySQL" if st.session_state.storage_backend == "mysql" else "CSV local (fallback)"
    )
    st.caption(f"Stockage actif : **{backend_label}**")

    with st.expander("Connexion MySQL"):
        db_url_input = st.text_input(
            "URL SQLAlchemy MySQL",
            value=st.session_state.db_url,
            type="default",
            key="mysql_url_input",
        )
        if st.button("Connecter / Recharger", width="stretch"):
            st.session_state.db_url = db_url_input.strip()
            try:
                st.session_state.sessions = load_sessions(st.session_state.db_url)
                st.session_state.users = load_users(st.session_state.db_url)
                st.session_state.storage_backend = "mysql"
                st.session_state.load_error = None
                st.session_state.action_feedback = (
                    "success",
                    "Connexion MySQL réussie et séances rechargées.",
                )
            except ValueError as exc:
                sessions, users, backend = load_sessions_with_fallback(
                    st.session_state.db_url, DEFAULT_CSV_PATH
                )
                st.session_state.sessions = sessions
                st.session_state.users = users
                st.session_state.storage_backend = backend
                st.session_state.load_error = str(exc)
            st.rerun()

    st.divider()
    st.caption(f"Connecté : **{st.session_state.get('auth_username', 'admin')}**")
    if st.button("Se déconnecter", width="stretch", key="logout_btn"):
        st.session_state.authenticated = False
        st.session_state.auth_username = ""
        st.rerun()

# Apply filters
filtered_indexed: list[tuple[int, Session]] = [
    (idx, s)
    for idx, s in enumerate(all_sessions)
    if (selected_athlete == "Tous" or s.athlete == selected_athlete)
    and (s.activity in selected_activities)
    and (filter_start_iso <= s.date <= filter_end_iso)
]
filtered_sessions = [s for _, s in filtered_indexed]

# Header banner on Tableau de bord
if current_page == "Tableau de bord" and BANNER_PATH.exists():
    st.image(str(BANNER_PATH), use_container_width=True)

# Top bar
top_left, top_user, top_mid, top_right = st.columns(
    [2.8, 1.15, 1.05, 1.2], vertical_alignment="center"
)
with top_left:
    if current_page == "Tableau de bord":
        st.title("SportTrack", anchor=False)
        st.markdown(
            '<p class="banner-subtitle">Suivi des performances sportives</p>',
            unsafe_allow_html=True,
        )
    else:
        st.title(current_page, anchor=False)
    st.caption(f"Période du {filter_start_iso} au {filter_end_iso}")

with top_user:
    if st.button("Ajouter utilisateur", width="stretch"):
        _open_add_user_dialog()

with top_mid:
    if st.button("Importer CSV", width="stretch"):
        _open_import_csv_dialog()

with top_right:
    if st.button("Ajouter une séance", type="primary", width="stretch"):
        default_ath = "" if selected_athlete == "Tous" else selected_athlete
        _open_add_dialog(default_ath, filter_end, athletes)

if st.session_state.load_error:
    st.error(st.session_state.load_error, title="Erreur de chargement SQL")

if st.session_state.action_feedback:
    level, message = st.session_state.action_feedback
    if level == "success":
        st.success(message)
    elif level == "warning":
        st.warning(message)
    else:
        st.info(message)
    st.session_state.action_feedback = None

st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Page: Tableau de bord
# ---------------------------------------------------------------------------
if current_page == "Tableau de bord":
    total_sessions = len(filtered_sessions)
    total_min = cumulative_duration(filtered_sessions)
    total_km = sum(s.distance_km for s in filtered_sessions)
    valid_speeds = [spd for s in filtered_sessions if (spd := speed_kmh(s)) is not None]
    avg_speed = sum(valid_speeds) / len(valid_speeds) if valid_speeds else None

    if filtered_sessions:
        cnt_series, dur_series, dist_series, spd_series = _compute_weekly_metric_series(
            filtered_sessions, filter_start_iso, filter_end_iso
        )
    else:
        cnt_series, dur_series, dist_series, spd_series = [], [], [], []

    cnt_trend, cnt_dir = _trend_from_series(cnt_series)
    dur_trend, dur_dir = _trend_from_series(dur_series)
    dist_trend, dist_dir = _trend_from_series(dist_series)
    spd_trend, spd_dir = _trend_from_series(spd_series)

    k1, k2, k3, k4 = st.columns(4, gap="medium")
    with k1:
        kpi_card("Séances", str(total_sessions), cnt_trend, cnt_dir)
        if len(cnt_series) >= 2:
            st.altair_chart(_build_sparkline(cnt_series, ACCENT_GREEN), width="stretch")
    with k2:
        kpi_card("Durée totale", format_duration_hm(total_min), dur_trend, dur_dir)
        if len(dur_series) >= 2:
            st.altair_chart(_build_sparkline(dur_series, ACCENT_GREEN), width="stretch")
    with k3:
        kpi_card("Distance", f"{total_km:.1f} km", dist_trend, dist_dir)
        if len(dist_series) >= 2:
            st.altair_chart(_build_sparkline(dist_series, ACCENT_GREEN), width="stretch")
    with k4:
        spd_val = f"{avg_speed:.1f} km/h" if avg_speed is not None else "—"
        kpi_card("Vitesse moyenne", spd_val, spd_trend, spd_dir)
        if len(spd_series) >= 2:
            st.altair_chart(_build_sparkline(spd_series, ACCENT_GREEN), width="stretch")

    st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)

    # Two-column section: Dernières séances + Chronologie
    col_recent, col_timeline = st.columns([1, 1.35], gap="large")
    with col_recent:
        st.subheader("Dernières séances", anchor=False)
        recent_sessions = sorted(
            filtered_sessions, key=lambda s: (s.date, s.athlete), reverse=True
        )[:5]
        if not recent_sessions:
            st.write("Aucune séance")
        else:
            for session in recent_sessions:
                is_clean = len(check_session(session)) == 0
                render_session_row(
                    athlete=session.athlete,
                    date_iso=session.date,
                    activity=session.activity,
                    duration_hm=format_duration_hm(session.duration_min),
                    is_consistent=is_clean,
                    dot_color=ACTIVITY_COLORS.get(session.activity, ACCENT_GREEN),
                )

    with col_timeline:
        st.subheader("Chronologie", anchor=False)
        if not filtered_sessions:
            st.write("Aucune séance")
        else:
            st.altair_chart(_build_timeline_chart(filtered_sessions), width="stretch")

    st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)

    # Full-width section: Résumé par sportif
    st.subheader("Résumé par sportif", anchor=False)
    summary_athletes = sorted({s.athlete for s in filtered_sessions})
    if not summary_athletes:
        st.write("Aucune séance")
    else:
        summary_rows = []
        for ath in summary_athletes:
            ath_sessions = [s for s in filtered_sessions if s.athlete == ath]
            ath_dur = cumulative_duration(ath_sessions)
            ath_km = sum(s.distance_km for s in ath_sessions)
            ath_goal = weekly_goal_status(
                ath_sessions,
                goal_min=float(weekly_goal_min),
                reference_date=filter_end_iso,
            )
            summary_rows.append(
                {
                    "Sportif": ath,
                    "Séances": len(ath_sessions),
                    "Durée": format_duration_hm(ath_dur),
                    "Distance": round(ath_km, 2),
                    "Objectif": f"{format_duration_hm(ath_goal.done_min)} / {format_duration_hm(ath_goal.goal_min)}",
                    "Progression": min(100, int(round(ath_goal.progress_pct))),
                }
            )
        st.dataframe(
            pd.DataFrame(summary_rows),
            hide_index=True,
            width="stretch",
            column_config={
                "Distance": st.column_config.NumberColumn(format="%.2f km"),
                "Progression": st.column_config.ProgressColumn(
                    "Progression",
                    min_value=0,
                    max_value=100,
                    format="%d %%",
                ),
            },
        )

    st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)

    # Full-width section: Alertes
    st.subheader("Alertes", anchor=False)
    alert_left, alert_right = st.columns(2, gap="large")
    with alert_left:
        st.markdown("**Règles**")
        st.info(
            f"Vérification des seuils métier définis dans `{RULES_DOC_PATH}` "
            "(durée, distance et vitesse maximale par sport)."
        )
        rule_flags = find_suspicious_sessions(filtered_sessions)
        if not rule_flags:
            st.write("Aucune alerte")
        else:
            for flag in rule_flags:
                st.warning(
                    f"{flag.session.athlete} · {flag.session.date} · "
                    f"{flag.session.activity} ({flag.rule_id}) : {flag.reason}"
                )

    with alert_right:
        st.markdown("**Modèle ML**")
        st.info("IsolationForest entraîné sur la baseline normale (WHO).")
        if not filtered_sessions:
            st.write("Aucune alerte")
        else:
            ml_models = load_models(
                path=DEFAULT_MODEL_PATH,
                baseline_path=DEFAULT_BASELINE_PATH,
            )
            ml_flags: list[tuple[Session, float]] = []
            for session in filtered_sessions:
                if is_anomaly(ml_models, session):
                    sc = score_session(ml_models, session)
                    ml_flags.append((session, sc if sc is not None else 0.0))

            if not ml_flags:
                st.write("Aucune alerte")
            else:
                for session, sc in ml_flags:
                    spd = speed_kmh(session)
                    spd_txt = f"{spd:.1f} km/h" if spd is not None else "vitesse N/A"
                    st.warning(
                        f"{session.athlete} · {session.date} · {session.activity} : "
                        f"{session.duration_min:.0f} min, {session.distance_km:.1f} km, "
                        f"{spd_txt} (score = {sc:.3f})."
                    )

# ---------------------------------------------------------------------------
# Page: Séances
# ---------------------------------------------------------------------------
elif current_page == "Séances":
    st.subheader("Liste des séances", anchor=False)
    if not filtered_sessions:
        st.write("Aucune séance")
    else:
        table_rows = []
        for _, session in sorted(
            filtered_indexed, key=lambda pair: pair[1].date, reverse=True
        ):
            row_flags = check_session(session)
            spd = speed_kmh(session)
            table_rows.append(
                {
                    "Sportif": session.athlete,
                    "Date": session.date,
                    "Semaine ISO": iso_week_key(session.date),
                    "Activité": session.activity,
                    "Durée": format_duration_hm(session.duration_min),
                    "Distance": round(session.distance_km, 2),
                    "Vitesse": round(spd, 2) if spd is not None else None,
                    "Statut": "À vérifier" if row_flags else "Cohérente",
                }
            )
        st.dataframe(
            pd.DataFrame(table_rows),
            hide_index=True,
            width="stretch",
            column_config={
                "Distance": st.column_config.NumberColumn(format="%.2f km"),
                "Vitesse": st.column_config.NumberColumn(format="%.2f km/h"),
            },
        )

    st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)
    st.subheader("Gérer les séances", anchor=False)
    manage_action = st.segmented_control(
        "Action",
        options=["Ajouter", "Modifier", "Supprimer"],
        default="Ajouter",
        required=True,
        key="manage_action",
    )

    if manage_action == "Ajouter":
        if not athletes:
            st.warning(
                "Aucun utilisateur disponible. Cliquez sur 'Ajouter utilisateur' en haut "
                "pour créer un profil avant d'ajouter une séance."
            )
        else:
            default_idx = (
                athletes.index(selected_athlete)
                if selected_athlete in athletes
                else 0
            )
            with st.form("add_session_form", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                with c1:
                    add_athlete = st.selectbox(
                        "Utilisateur",
                        options=athletes,
                        index=default_idx,
                    )
                    add_date = st.date_input("Date de la séance", value=filter_end)
                with c2:
                    add_activity = st.selectbox("Activité", options=ACTIVITIES)
                    add_duration = st.number_input(
                        "Durée (minutes)",
                        min_value=1.0,
                        max_value=2000.0,
                        value=45.0,
                        step=5.0,
                    )
                with c3:
                    add_distance = st.number_input(
                        "Distance (km)",
                        min_value=0.0,
                        max_value=1000.0,
                        value=8.0,
                        step=0.5,
                    )
                submitted = st.form_submit_button("Ajouter la séance", type="primary")

            if submitted:
                new_session = Session(
                    athlete=add_athlete.strip(),
                    date=add_date.isoformat(),
                    activity=add_activity,
                    duration_min=float(add_duration),
                    distance_km=float(add_distance),
                )
                try:
                    validate_session(new_session)
                except ValueError as exc:
                    st.error(str(exc), title="Séance invalide")
                else:
                    updated = list(all_sessions) + [new_session]
                    updated.sort(key=lambda s: (s.date, s.athlete))
                    flags = check_session(new_session)
                    backend = save_sessions_with_fallback(
                        updated, st.session_state.db_url, DEFAULT_CSV_PATH
                    )
                    st.session_state.storage_backend = backend
                    st.session_state.sessions = updated
                    if flags:
                        rules_txt = ", ".join(f"{f.rule_id}: {f.reason}" for f in flags)
                        st.session_state.action_feedback = (
                            "warning",
                            f"Séance ajoutée pour {new_session.athlete}, mais signalée : {rules_txt}",
                        )
                    else:
                        st.session_state.action_feedback = (
                            "success",
                            (
                                f"Séance ajoutée pour {new_session.athlete} le {new_session.date} "
                                f"({new_session.activity}, {format_duration_hm(new_session.duration_min)})."
                            ),
                        )
                    st.rerun()

    elif manage_action == "Modifier":
        if not filtered_indexed:
            st.info("Aucune séance disponible à modifier avec les filtres actuels.")
        else:
            ordered_pairs = sorted(
                filtered_indexed, key=lambda pair: pair[1].date, reverse=True
            )
            labels = [_session_label(idx, s) for idx, s in ordered_pairs]
            label_to_pair = dict(zip(labels, ordered_pairs))
            chosen_label = st.selectbox(
                "Sélectionner la séance à modifier",
                options=labels,
                key="edit_session_select",
            )
            edit_idx, current = label_to_pair[chosen_label]

            with st.form(f"edit_session_form_{edit_idx}"):
                c1, c2, c3 = st.columns(3)
                with c1:
                    edit_user_options = sorted(set(athletes) | {current.athlete})
                    edit_athlete = st.selectbox(
                        "Utilisateur",
                        options=edit_user_options,
                        index=edit_user_options.index(current.athlete),
                    )
                    edit_date = st.date_input(
                        "Date de la séance",
                        value=date.fromisoformat(current.date),
                    )
                with c2:
                    edit_activity = st.selectbox(
                        "Activité",
                        options=ACTIVITIES,
                        index=ACTIVITIES.index(current.activity)
                        if current.activity in ACTIVITIES
                        else 0,
                    )
                    edit_duration = st.number_input(
                        "Durée (minutes)",
                        min_value=1.0,
                        max_value=2000.0,
                        value=max(1.0, float(current.duration_min)),
                        step=5.0,
                    )
                with c3:
                    edit_distance = st.number_input(
                        "Distance (km)",
                        min_value=0.0,
                        max_value=1000.0,
                        value=max(0.0, float(current.distance_km)),
                        step=0.5,
                    )
                save_clicked = st.form_submit_button(
                    "Enregistrer les modifications",
                    type="primary",
                )

            if save_clicked:
                edited_session = Session(
                    athlete=edit_athlete.strip(),
                    date=edit_date.isoformat(),
                    activity=edit_activity,
                    duration_min=float(edit_duration),
                    distance_km=float(edit_distance),
                )
                try:
                    validate_session(edited_session)
                except ValueError as exc:
                    st.error(str(exc), title="Modification invalide")
                else:
                    updated = list(all_sessions)
                    updated[edit_idx] = edited_session
                    updated.sort(key=lambda s: (s.date, s.athlete))
                    flags = check_session(edited_session)
                    backend = save_sessions_with_fallback(
                        updated, st.session_state.db_url, DEFAULT_CSV_PATH
                    )
                    st.session_state.storage_backend = backend
                    st.session_state.sessions = updated
                    if flags:
                        rules_txt = ", ".join(f"{f.rule_id}: {f.reason}" for f in flags)
                        st.session_state.action_feedback = (
                            "warning",
                            f"Séance modifiée, mais signalée : {rules_txt}",
                        )
                    else:
                        st.session_state.action_feedback = (
                            "success",
                            (
                                f"Séance modifiée pour {edited_session.athlete} le "
                                f"{edited_session.date} ({format_duration_hm(edited_session.duration_min)})."
                            ),
                        )
                    st.rerun()

    elif manage_action == "Supprimer":
        if not filtered_indexed:
            st.info("Aucune séance disponible à supprimer avec les filtres actuels.")
        else:
            ordered_pairs = sorted(
                filtered_indexed, key=lambda pair: pair[1].date, reverse=True
            )
            labels = [_session_label(idx, s) for idx, s in ordered_pairs]
            label_to_idx = {label: pair[0] for label, pair in zip(labels, ordered_pairs)}
            chosen_label = st.selectbox(
                "Sélectionner la séance à supprimer",
                options=labels,
                key="delete_session_select",
            )
            chosen_idx = label_to_idx[chosen_label]
            st.button(
                "Supprimer la séance sélectionnée",
                on_click=_request_delete,
                args=(chosen_idx,),
            )

    pending_idx = st.session_state.pending_delete_index
    if pending_idx is not None and 0 <= pending_idx < len(all_sessions):
        pending = all_sessions[pending_idx]
        st.warning(
            (
                f"Vous êtes sur le point de supprimer définitivement la séance de "
                f"**{pending.athlete}** du **{pending.date}** ({pending.activity}, "
                f"{format_duration_hm(pending.duration_min)}, {pending.distance_km:.2f} km)."
            ),
            title="Confirmer la suppression",
        )
        with st.container(horizontal=True):
            st.button(
                "Confirmer la suppression",
                type="primary",
                on_click=_confirm_delete,
            )
            st.button("Annuler", on_click=_cancel_delete)

# ---------------------------------------------------------------------------
# Page: Analyse
# ---------------------------------------------------------------------------
elif current_page == "Analyse":
    if not filtered_sessions:
        st.write("Aucune séance")
    else:
        st.subheader("Vitesse dans le temps par sport", anchor=False)
        st.caption("Chaque sport possède son propre axe afin de ne jamais mélanger les vitesses.")
        st.altair_chart(_build_speed_over_time_chart(filtered_sessions), width="stretch")

        st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)
        st.subheader("Comparaison des 2 dernières semaines", anchor=False)
        st.altair_chart(
            _build_week_comparison_chart(filtered_sessions, filter_end_iso),
            width="stretch",
        )

# ---------------------------------------------------------------------------
# Page: Rapport
# ---------------------------------------------------------------------------
elif current_page == "Rapport":
    st.subheader("Export PDF par sportif", anchor=False)
    if not athletes:
        st.write("Aucune séance")
    else:
        target_athlete = (
            selected_athlete
            if selected_athlete != "Tous"
            else st.selectbox("Choisir un sportif", options=athletes, key="report_athlete")
        )
        st.write(
            f"Générer le rapport PDF individuel pour **{target_athlete}** "
            f"(enregistré dans `{DEFAULT_REPORTS_DIR}/`)."
        )
        col_btn, col_dl = st.columns([1, 1])
        with col_btn:
            if st.button("Générer le PDF", type="primary", key="generate_pdf_btn"):
                with st.spinner(f"Génération du rapport pour {target_athlete}..."):
                    report_path = generate_athlete_report(
                        target_athlete,
                        all_sessions,
                        goal_min=float(weekly_goal_min),
                        reference_date=filter_end_iso,
                        output_dir=DEFAULT_REPORTS_DIR,
                    )
                st.session_state.generated_reports[target_athlete] = str(report_path)
                st.success(f"Rapport enregistré : `{report_path}`.")

        with col_dl:
            report_path_str = st.session_state.generated_reports.get(target_athlete)
            if report_path_str:
                report_file = Path(report_path_str)
                if report_file.exists():
                    st.download_button(
                        "Télécharger le PDF",
                        data=report_file.read_bytes(),
                        file_name=report_file.name,
                        mime="application/pdf",
                        key="download_pdf_btn",
                    )

        st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)
        st.subheader("Export CSV des données", anchor=False)
        athlete_csv_sessions = [s for s in all_sessions if s.athlete == target_athlete]
        c_csv1, c_csv2 = st.columns(2)
        with c_csv1:
            st.download_button(
                f"Télécharger CSV ({target_athlete})",
                data=export_sessions_csv(athlete_csv_sessions),
                file_name=f"sessions_{target_athlete.lower().replace(' ', '_')}.csv",
                mime="text/csv",
                key="download_athlete_csv_btn",
            )
        with c_csv2:
            st.download_button(
                "Télécharger CSV (tous les sportifs)",
                data=export_sessions_csv(all_sessions),
                file_name="sessions_export.csv",
                mime="text/csv",
                key="download_all_csv_btn",
            )
