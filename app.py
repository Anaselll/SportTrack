"""SportTrack Streamlit application.

UI layer only: delegates business logic, validation, metrics, weekly analysis,
consistency checks, and CSV persistence to modules in ``src/``.
Dates stay ISO strings (YYYY-MM-DD) and durations stay in minutes internally;
minutes are converted to H:MM strictly for display.
"""

from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from src.consistency import RULES_DOC_PATH, check_session, find_suspicious_sessions
from src.metrics import cumulative_duration, progress_per_activity, speed_kmh
from src.models import ACTIVITIES, Session
from src.report import DEFAULT_REPORTS_DIR, generate_athlete_report
from src.storage import DEFAULT_SESSIONS_PATH, load_sessions, save_sessions
from src.validation import validate_session
from src.weekly import (
    compare_last_two_weeks,
    iso_week_key,
    weekly_goal_status,
    weekly_series_with_gaps,
)
from ui_style import (
    ACTIVITY_COLORS,
    DEFAULT_ACCENT,
    apply_style,
    kpi_card,
    render_sport_legend,
)

DEFAULT_GOAL_MIN = 180
WEEKDAYS_FR = [
    "Lundi",
    "Mardi",
    "Mercredi",
    "Jeudi",
    "Vendredi",
    "Samedi",
    "Dimanche",
]

st.set_page_config(
    page_title="SportTrack — Suivi des performances sportives",
    page_icon=":material/directions_run:",
    layout="wide",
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
    if "sessions" not in st.session_state:
        try:
            st.session_state.sessions = load_sessions(DEFAULT_SESSIONS_PATH)
        except FileNotFoundError:
            st.session_state.sessions = []
        except ValueError as exc:
            st.session_state.sessions = []
            st.session_state.load_error = str(exc)

    st.session_state.setdefault("load_error", None)
    st.session_state.setdefault("pending_delete_index", None)
    st.session_state.setdefault("action_feedback", None)
    st.session_state.setdefault("weekly_goal_min", DEFAULT_GOAL_MIN)
    st.session_state.setdefault("selected_athlete", None)
    st.session_state.setdefault("generated_reports", {})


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
        save_sessions(sessions, DEFAULT_SESSIONS_PATH)
        st.session_state.sessions = sessions
        st.session_state.action_feedback = (
            "success",
            (
                f"Séance supprimée pour {removed.athlete} le {removed.date} "
                f"({removed.activity}, {format_duration_hm(removed.duration_min)})."
            ),
        )
    st.session_state.pending_delete_index = None


def _reload_from_disk() -> None:
    """Reload sessions from data/sessions.csv."""
    try:
        st.session_state.sessions = load_sessions(DEFAULT_SESSIONS_PATH)
        st.session_state.load_error = None
        st.session_state.pending_delete_index = None
        st.session_state.action_feedback = ("info", "Données rechargées depuis le CSV.")
    except (FileNotFoundError, ValueError) as exc:
        st.session_state.load_error = str(exc)


def _build_goal_ring_chart(
    done_min: float,
    goal_min: float,
    progress_pct: float,
    has_week_sessions: bool,
) -> alt.LayerChart:
    """Build an Altair arc chart showing weekly goal completion."""
    clamped_pct = min(100.0, max(0.0, progress_pct)) if has_week_sessions else 0.0
    ring_color = "#10B981" if progress_pct >= 100.0 and has_week_sessions else "#06B6D4"

    ring_df = pd.DataFrame(
        [
            {"segment": "Réalisé", "value": clamped_pct, "order": 1},
            {"segment": "Restant", "value": max(0.0, 100.0 - clamped_pct), "order": 2},
        ]
    )

    arc = (
        alt.Chart(ring_df)
        .mark_arc(innerRadius=68, outerRadius=94, cornerRadius=6)
        .encode(
            theta=alt.Theta("value:Q", stack=True),
            order=alt.Order("order:Q"),
            color=alt.Color(
                "segment:N",
                scale=alt.Scale(
                    domain=["Réalisé", "Restant"],
                    range=[ring_color, "#1E293B"],
                ),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("segment:N", title="État"),
                alt.Tooltip("value:Q", title="Part (%)", format=".0f"),
            ],
        )
    )

    pct_label = f"{progress_pct:.0f} %" if has_week_sessions else "0 %"
    sub_label = (
        f"({int(round(done_min))} / {int(round(goal_min))} min)"
        if has_week_sessions
        else "Aucune séance"
    )
    center_df = pd.DataFrame([{"pct": pct_label, "sub": sub_label}])

    pct_text = (
        alt.Chart(center_df)
        .mark_text(dy=-8, fontSize=28, fontWeight="bold", color="#E2E8F0")
        .encode(text="pct:N")
    )
    sub_text = (
        alt.Chart(center_df)
        .mark_text(dy=18, fontSize=12, color="#94A3B8")
        .encode(text="sub:N")
    )

    return (
        alt.layer(arc, pct_text, sub_text)
        .properties(
            title=alt.TitleParams(
                text="Objectif hebdomadaire",
                color="#F1F5F9",
                fontSize=15,
                anchor="start",
            ),
            height=250,
            background="transparent",
        )
        .configure_view(strokeWidth=0)
    )


def _build_heatmap_chart(
    sessions: list[Session],
    reference_date_iso: str,
) -> alt.Chart:
    """Build an Altair training heatmap (weeks x weekdays) including empty days."""
    first_day = min(date.fromisoformat(s.date) for s in sessions)
    last_day = max(
        date.fromisoformat(reference_date_iso),
        max(date.fromisoformat(s.date) for s in sessions),
    )

    start_monday = first_day - timedelta(days=first_day.isoweekday() - 1)
    end_sunday = last_day + timedelta(days=7 - last_day.isoweekday())

    daily_totals: dict[str, float] = {}
    for session in sessions:
        daily_totals[session.date] = (
            daily_totals.get(session.date, 0.0) + session.duration_min
        )

    rows: list[dict[str, object]] = []
    week_order: list[str] = []
    cursor = start_monday
    while cursor <= end_sunday:
        iso_str = cursor.isoformat()
        week_key = iso_week_key(iso_str)
        if week_key not in week_order:
            week_order.append(week_key)
        rows.append(
            {
                "date": iso_str,
                "week": week_key,
                "weekday": WEEKDAYS_FR[cursor.isoweekday() - 1],
                "minutes": round(daily_totals.get(iso_str, 0.0), 1),
            }
        )
        cursor += timedelta(days=1)

    heatmap_df = pd.DataFrame(rows)
    max_minutes = max(float(heatmap_df["minutes"].max()), 1.0)

    return (
        alt.Chart(heatmap_df)
        .mark_rect(cornerRadius=4, stroke="#0B1220", strokeWidth=2)
        .encode(
            x=alt.X(
                "week:N",
                sort=week_order,
                title="Semaine ISO",
                axis=alt.Axis(
                    labelColor="#94A3B8",
                    titleColor="#94A3B8",
                    labelAngle=-35,
                    grid=False,
                    domain=False,
                    ticks=False,
                ),
            ),
            y=alt.Y(
                "weekday:N",
                sort=WEEKDAYS_FR,
                title="Jour de la semaine",
                axis=alt.Axis(
                    labelColor="#94A3B8",
                    titleColor="#94A3B8",
                    grid=False,
                    domain=False,
                    ticks=False,
                ),
            ),
            color=alt.condition(
                alt.datum.minutes > 0,
                alt.Color(
                    "minutes:Q",
                    title="Minutes",
                    scale=alt.Scale(
                        domain=[1, max_minutes],
                        range=["#155E75", "#06B6D4", "#38BDF8"],
                    ),
                    legend=alt.Legend(
                        titleColor="#94A3B8",
                        labelColor="#94A3B8",
                        orient="bottom",
                    ),
                ),
                alt.value("#16233F"),
            ),
            tooltip=[
                alt.Tooltip("date:N", title="Date"),
                alt.Tooltip("minutes:Q", title="Durée (min)", format=".0f"),
            ],
        )
        .properties(
            title=alt.TitleParams(
                text="Calendrier d'entraînement",
                color="#F1F5F9",
                fontSize=15,
                anchor="start",
            ),
            height=250,
            background="transparent",
        )
        .configure_view(strokeWidth=0)
    )


def _build_sport_breakdown_chart(sessions: list[Session]) -> alt.Chart:
    """Build an Altair bar chart of total minutes per sport using ACTIVITY_COLORS."""
    totals_by_sport = {activity: 0.0 for activity in ACTIVITIES}
    for session in sessions:
        if session.activity in totals_by_sport:
            totals_by_sport[session.activity] += session.duration_min

    sport_df = pd.DataFrame(
        [
            {"activity": activity, "minutes": round(minutes, 1)}
            for activity, minutes in totals_by_sport.items()
        ]
    )

    return (
        alt.Chart(sport_df)
        .mark_bar(cornerRadiusTopRight=6, cornerRadiusBottomRight=6)
        .encode(
            y=alt.Y(
                "activity:N",
                sort=ACTIVITIES,
                title="Activité",
                axis=alt.Axis(
                    labelColor="#E2E8F0",
                    titleColor="#94A3B8",
                    grid=False,
                    domain=False,
                    ticks=False,
                ),
            ),
            x=alt.X(
                "minutes:Q",
                title="Durée cumulée (min)",
                axis=alt.Axis(
                    labelColor="#94A3B8",
                    titleColor="#94A3B8",
                    grid=False,
                    domain=False,
                    ticks=False,
                ),
            ),
            color=alt.Color(
                "activity:N",
                scale=alt.Scale(
                    domain=list(ACTIVITY_COLORS.keys()),
                    range=list(ACTIVITY_COLORS.values()),
                ),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("activity:N", title="Activité"),
                alt.Tooltip("minutes:Q", title="Durée (min)", format=".0f"),
            ],
        )
        .properties(
            title=alt.TitleParams(
                text="Répartition par sport",
                color="#F1F5F9",
                fontSize=15,
                anchor="start",
            ),
            height=220,
            background="transparent",
        )
        .configure_view(strokeWidth=0)
    )


def _build_weekly_trend_chart(
    sessions: list[Session],
    reference_date_iso: str,
) -> alt.Chart:
    """Build an Altair stacked bar chart of weekly minutes colored by sport."""
    start_date = min(s.date for s in sessions)
    end_date = max(reference_date_iso, max(s.date for s in sessions))
    all_weeks = list(
        weekly_series_with_gaps(sessions, start_date=start_date, end_date=end_date).keys()
    )

    week_sport: dict[tuple[str, str], float] = {}
    for session in sessions:
        key = (iso_week_key(session.date), session.activity)
        week_sport[key] = week_sport.get(key, 0.0) + session.duration_min

    rows = [
        {
            "week": week,
            "activity": activity,
            "minutes": round(week_sport.get((week, activity), 0.0), 1),
        }
        for week in all_weeks
        for activity in ACTIVITIES
    ]
    trend_df = pd.DataFrame(rows)

    return (
        alt.Chart(trend_df)
        .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
        .encode(
            x=alt.X(
                "week:N",
                sort=all_weeks,
                title="Semaine ISO",
                axis=alt.Axis(
                    labelColor="#94A3B8",
                    titleColor="#94A3B8",
                    labelAngle=-35,
                    grid=False,
                    domain=False,
                    ticks=False,
                ),
            ),
            y=alt.Y(
                "minutes:Q",
                title="Durée (min)",
                axis=alt.Axis(
                    labelColor="#94A3B8",
                    titleColor="#94A3B8",
                    grid=False,
                    domain=False,
                    ticks=False,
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
                    titleColor="#94A3B8",
                    labelColor="#E2E8F0",
                    orient="bottom",
                ),
            ),
            tooltip=[
                alt.Tooltip("week:N", title="Semaine"),
                alt.Tooltip("activity:N", title="Sport"),
                alt.Tooltip("minutes:Q", title="Durée (min)", format=".0f"),
            ],
        )
        .properties(
            title=alt.TitleParams(
                text="Volume hebdomadaire par sport",
                color="#F1F5F9",
                fontSize=15,
                anchor="start",
            ),
            height=220,
            background="transparent",
        )
        .configure_view(strokeWidth=0)
    )


_init_state()

all_sessions: list[Session] = st.session_state.sessions
athletes = sorted({s.athlete for s in all_sessions})

# Header: at most one icon in the title and none in the body
with st.container(horizontal=True, vertical_alignment="center"):
    st.title("SportTrack", icon=":material/directions_run:", anchor=False)
    st.button("Recharger CSV", type="tertiary", on_click=_reload_from_disk)

st.markdown(
    '<p class="st-subtitle">Suivi des performances sportives</p>',
    unsafe_allow_html=True,
)

if st.session_state.load_error:
    st.error(st.session_state.load_error, title="Impossible de charger le fichier CSV")

if st.session_state.action_feedback:
    level, message = st.session_state.action_feedback
    if level == "success":
        st.success(message)
    elif level == "warning":
        st.warning(message)
    else:
        st.info(message)
    st.session_state.action_feedback = None

# Sidebar controls
with st.sidebar:
    st.header("Filtres et objectif", anchor=False)
    if athletes:
        default_athlete = (
            st.session_state.selected_athlete
            if st.session_state.selected_athlete in athletes
            else athletes[0]
        )
        selected_athlete = st.selectbox(
            "Athlète",
            options=athletes,
            index=athletes.index(default_athlete),
            key="athlete_picker",
        )
        st.session_state.selected_athlete = selected_athlete
    else:
        selected_athlete = None
        st.info("Aucune séance chargée. Ajoutez une séance dans l'onglet Séances.")

    latest_iso = max((s.date for s in all_sessions), default=date.today().isoformat())
    ref_date_obj = st.date_input(
        "Date de référence (semaine ISO)",
        value=date.fromisoformat(latest_iso),
        help=(
            "Les deux dernières semaines ISO et l'objectif hebdomadaire sont "
            "calculés par rapport à cette date."
        ),
        key="reference_date",
    )
    reference_date_iso = ref_date_obj.isoformat()

    weekly_goal_min = int(
        st.number_input(
            "Objectif hebdomadaire (minutes)",
            min_value=15,
            max_value=2400,
            step=15,
            key="weekly_goal_min",
            help="Stocké en minutes ; affiché au format h:mm sur le tableau de bord.",
        )
    )
    st.caption(f"Cible hebdomadaire : **{format_duration_hm(weekly_goal_min)}** (h:mm)")

    st.divider()
    st.caption(f"Règles de cohérence : `{RULES_DOC_PATH}`")

athlete_indexed: list[tuple[int, Session]] = [
    (idx, s) for idx, s in enumerate(all_sessions) if s.athlete == selected_athlete
]
athlete_sessions = [s for _, s in athlete_indexed]

tab_dashboard, tab_sessions, tab_report = st.tabs(
    ["Tableau de bord", "Séances", "Rapport PDF"]
)

with tab_dashboard:
    if selected_athlete is None:
        st.info("Sélectionnez ou ajoutez un athlète pour afficher le tableau de bord.")
    else:
        render_sport_legend()

        total_min = cumulative_duration(athlete_sessions)
        total_distance = sum(s.distance_km for s in athlete_sessions)
        if athlete_sessions:
            fav_sport = Counter(s.activity for s in athlete_sessions).most_common(1)[0][0]
            fav_display = fav_sport.capitalize()
            fav_accent = ACTIVITY_COLORS.get(fav_sport, DEFAULT_ACCENT)
        else:
            fav_display = "—"
            fav_accent = DEFAULT_ACCENT

        # KPI row
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            kpi_card("Séances", str(len(athlete_sessions)), "#06B6D4")
        with col2:
            kpi_card("Durée totale", format_duration_hm(total_min), "#38BDF8")
        with col3:
            kpi_card("Distance totale", f"{total_distance:.1f} km", "#10B981")
        with col4:
            kpi_card("Sport favori", fav_display, fav_accent)

        # Weekly goal ring & training heatmap
        goal_status = weekly_goal_status(
            athlete_sessions,
            goal_min=float(weekly_goal_min),
            reference_date=reference_date_iso,
        )
        has_week_sessions = any(
            iso_week_key(s.date) == goal_status.week for s in athlete_sessions
        )

        ring_col, heat_col = st.columns([1, 2], gap="medium")
        with ring_col:
            ring_chart = _build_goal_ring_chart(
                done_min=goal_status.done_min,
                goal_min=goal_status.goal_min,
                progress_pct=goal_status.progress_pct,
                has_week_sessions=has_week_sessions,
            )
            st.altair_chart(ring_chart, width="stretch")

        with heat_col:
            if athlete_sessions:
                heatmap_chart = _build_heatmap_chart(
                    athlete_sessions,
                    reference_date_iso=reference_date_iso,
                )
                st.altair_chart(heatmap_chart, width="stretch")
            else:
                st.info("Aucune séance enregistrée pour générer le calendrier.")

        # Weekly trend & sport breakdown
        if athlete_sessions:
            trend_col, sport_col = st.columns([2, 1], gap="medium")
            with trend_col:
                st.altair_chart(
                    _build_weekly_trend_chart(athlete_sessions, reference_date_iso),
                    width="stretch",
                )
            with sport_col:
                st.altair_chart(
                    _build_sport_breakdown_chart(athlete_sessions),
                    width="stretch",
                )

            # Progression per activity (never compare speed across different activities)
            st.subheader("Progression par sport", anchor=False)
            st.caption(
                "La progression de vitesse est calculée strictement au sein de chaque sport."
            )
            prog_cols = st.columns(len(ACTIVITIES))
            for col, activity in zip(prog_cols, ACTIVITIES):
                act_sessions = sorted(
                    (s for s in athlete_sessions if s.activity == activity),
                    key=lambda s: s.date,
                )
                pct = progress_per_activity(athlete_sessions, activity)
                latest_spd = speed_kmh(act_sessions[-1]) if act_sessions else None
                if latest_spd is not None and pct is not None:
                    card_val = f"{latest_spd:.1f} km/h ({pct:+.1f}%)"
                elif latest_spd is not None:
                    card_val = f"{latest_spd:.1f} km/h"
                else:
                    card_val = "Aucune donnée"
                with col:
                    kpi_card(
                        activity.upper(),
                        card_val,
                        ACTIVITY_COLORS.get(activity, DEFAULT_ACCENT),
                    )

            comparison = compare_last_two_weeks(
                athlete_sessions,
                reference_date=reference_date_iso,
            )
            delta_prefix = "+" if comparison.delta_min >= 0 else ""
            delta_pct_str = (
                f" ({comparison.delta_pct:+.0f}%)"
                if comparison.delta_pct is not None
                else ""
            )
            st.caption(
                f"Comparaison des 2 dernières semaines ISO : "
                f"{comparison.previous_week} ({format_duration_hm(comparison.previous_total_min)}) → "
                f"{comparison.current_week} ({format_duration_hm(comparison.current_total_min)}), "
                f"écart {delta_prefix}{format_duration_hm(comparison.delta_min)}{delta_pct_str}."
            )

with tab_sessions:
    if selected_athlete is not None:
        athlete_flags = find_suspicious_sessions(athlete_sessions)
        st.subheader("Contrôles de cohérence", anchor=False)
        if athlete_flags:
            st.warning(
                f"{len(athlete_flags)} anomalie(s) détectée(s) pour {selected_athlete}. "
                f"Consultez `{RULES_DOC_PATH}` pour les seuils.",
                title="Séances suspectes détectées",
            )
            flag_rows = [
                {
                    "Règle": f"{flag.rule_id} ({flag.rule_name})",
                    "Date": flag.session.date,
                    "Activité": flag.session.activity,
                    "Durée (h:mm)": format_duration_hm(flag.session.duration_min),
                    "Distance (km)": round(flag.session.distance_km, 2),
                    "Motif": flag.reason,
                }
                for flag in athlete_flags
            ]
            st.dataframe(pd.DataFrame(flag_rows), hide_index=True)
        else:
            st.success(
                f"Les {len(athlete_sessions)} séances de {selected_athlete} respectent "
                f"toutes les règles de cohérence.",
                title="Aucune anomalie",
            )

        all_flags = find_suspicious_sessions(all_sessions)
        if len(all_flags) > len(athlete_flags):
            with st.expander(f"Toutes les anomalies ({len(all_flags)} au total)"):
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Athlète": f.session.athlete,
                                "Règle": f"{f.rule_id} ({f.rule_name})",
                                "Date": f.session.date,
                                "Activité": f.session.activity,
                                "Durée (h:mm)": format_duration_hm(f.session.duration_min),
                                "Distance (km)": round(f.session.distance_km, 2),
                                "Motif": f.reason,
                            }
                            for f in all_flags
                        ]
                    ),
                    hide_index=True,
                )

        st.subheader(f"Historique des séances — {selected_athlete}", anchor=False)
        table_rows = []
        for _, session in sorted(
            athlete_indexed, key=lambda pair: pair[1].date, reverse=True
        ):
            row_flags = check_session(session)
            spd = speed_kmh(session)
            table_rows.append(
                {
                    "Date": session.date,
                    "Semaine ISO": iso_week_key(session.date),
                    "Activité": session.activity,
                    "Durée (h:mm)": format_duration_hm(session.duration_min),
                    "Distance (km)": round(session.distance_km, 2),
                    "Vitesse (km/h)": round(spd, 2) if spd is not None else None,
                    "Statut": (
                        "Signalée : " + ", ".join(f.rule_id for f in row_flags)
                        if row_flags
                        else "OK"
                    ),
                }
            )
        st.dataframe(
            pd.DataFrame(table_rows),
            hide_index=True,
            column_config={
                "Distance (km)": st.column_config.NumberColumn(format="%.2f km"),
                "Vitesse (km/h)": st.column_config.NumberColumn(format="%.2f km/h"),
            },
        )

    # Manage sessions: Add / Edit / Delete
    st.subheader("Gérer les séances", anchor=False)
    manage_action = st.segmented_control(
        "Action",
        options=["Ajouter", "Modifier", "Supprimer"],
        default="Ajouter",
        required=True,
        key="manage_action",
    )

    if manage_action == "Ajouter":
        with st.form("add_session_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            with c1:
                add_athlete = st.text_input(
                    "Nom de l'athlète",
                    value=selected_athlete or "",
                    placeholder="ex. Ali",
                )
                add_date = st.date_input("Date de la séance", value=ref_date_obj)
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
                save_sessions(updated, DEFAULT_SESSIONS_PATH)
                st.session_state.sessions = updated
                st.session_state.selected_athlete = new_session.athlete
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
        if not athlete_indexed:
            st.info("Aucune séance disponible à modifier pour cet athlète.")
        else:
            ordered_pairs = sorted(
                athlete_indexed, key=lambda pair: pair[1].date, reverse=True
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
                    edit_athlete = st.text_input("Nom de l'athlète", value=current.athlete)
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
                    save_sessions(updated, DEFAULT_SESSIONS_PATH)
                    st.session_state.sessions = updated
                    st.session_state.selected_athlete = edited_session.athlete
                    if flags:
                        rules_txt = ", ".join(
                            f"{f.rule_id}: {f.reason}" for f in flags
                        )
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
        if not athlete_indexed:
            st.info("Aucune séance disponible à supprimer pour cet athlète.")
        else:
            ordered_pairs = sorted(
                athlete_indexed, key=lambda pair: pair[1].date, reverse=True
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

with tab_report:
    if selected_athlete is None:
        st.info("Sélectionnez un athlète pour générer un rapport PDF.")
    else:
        st.subheader("Rapport PDF individuel", anchor=False)
        with st.container(border=True):
            report_col_left, report_col_right = st.columns(
                [3, 2], vertical_alignment="center"
            )
            with report_col_left:
                st.write(
                    f"Générer un rapport PDF pour **{selected_athlete}** incluant le "
                    "résumé des indicateurs, la comparaison des 2 dernières semaines ISO, "
                    "l'objectif hebdomadaire, les graphiques par sport et le journal des séances."
                )
                st.caption(f"Enregistré dans `{DEFAULT_REPORTS_DIR}/`")
            with report_col_right:
                with st.container(horizontal=True, vertical_alignment="center"):
                    if st.button(
                        "Générer le PDF",
                        type="primary",
                        key="generate_pdf_btn",
                    ):
                        with st.spinner(
                            f"Création du rapport PDF pour {selected_athlete}..."
                        ):
                            report_path = generate_athlete_report(
                                selected_athlete,
                                all_sessions,
                                goal_min=float(weekly_goal_min),
                                reference_date=reference_date_iso,
                                output_dir=DEFAULT_REPORTS_DIR,
                            )
                        st.session_state.generated_reports[selected_athlete] = str(
                            report_path
                        )
                        st.success(f"Rapport enregistré : `{report_path}`.")

                    report_path_str = st.session_state.generated_reports.get(
                        selected_athlete
                    )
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
