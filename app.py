"""SportTrack Streamlit application.

UI layer only: delegates business logic, validation, metrics, weekly analysis,
consistency checks, and CSV persistence to modules in ``src/``.
Dates stay ISO strings (YYYY-MM-DD) and durations stay in minutes internally;
minutes are converted to H:MM strictly for display.
"""

from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from src.consistency import check_session, find_suspicious_sessions, RULES_DOC_PATH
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

DEFAULT_GOAL_MIN = 180

st.set_page_config(
    page_title="SportTrack — Athlete training tracker",
    page_icon=":material/directions_run:",
    layout="wide",
)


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
                f"Deleted session for {removed.athlete} on {removed.date} "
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
        st.session_state.action_feedback = ("info", "Reloaded sessions from CSV.")
    except (FileNotFoundError, ValueError) as exc:
        st.session_state.load_error = str(exc)


_init_state()

all_sessions: list[Session] = st.session_state.sessions
athletes = sorted({s.athlete for s in all_sessions})

# Header
with st.container(horizontal=True, vertical_alignment="center"):
    st.title("SportTrack", icon=":material/directions_run:", anchor=False)
    st.button(
        "Reload CSV",
        icon=":material/refresh:",
        type="tertiary",
        on_click=_reload_from_disk,
    )

st.caption(
    "Compare the last 2 ISO weeks, track a weekly training goal, flag inconsistent "
    "sessions, and manage athlete records stored in `data/sessions.csv`."
)

if st.session_state.load_error:
    st.error(st.session_state.load_error, title="Could not load sessions CSV")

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
    st.header("Filters & goal", anchor=False)
    if athletes:
        default_athlete = (
            st.session_state.selected_athlete
            if st.session_state.selected_athlete in athletes
            else athletes[0]
        )
        selected_athlete = st.selectbox(
            "Athlete",
            options=athletes,
            index=athletes.index(default_athlete),
            key="athlete_picker",
        )
        st.session_state.selected_athlete = selected_athlete
    else:
        selected_athlete = None
        st.info("No sessions loaded yet. Add a session below to get started.")

    latest_iso = max((s.date for s in all_sessions), default=date.today().isoformat())
    ref_date_obj = st.date_input(
        "Reference date (selects ISO week)",
        value=date.fromisoformat(latest_iso),
        help=(
            "The last 2 ISO weeks and weekly goal are computed relative to this date. "
            "Defaults to the latest recorded session date."
        ),
        key="reference_date",
    )
    reference_date_iso = ref_date_obj.isoformat()

    weekly_goal_min = int(
        st.number_input(
            "Weekly goal (minutes)",
            min_value=15,
            max_value=2400,
            step=15,
            key="weekly_goal_min",
            help="Stored internally in minutes; displayed as H:MM on the dashboard.",
        )
    )
    st.caption(f"Target per week: **{format_duration_hm(weekly_goal_min)}** (h:mm)")

    st.divider()
    st.caption(f"Consistency rules reference: `{RULES_DOC_PATH}`")

athlete_indexed: list[tuple[int, Session]] = [
    (idx, s) for idx, s in enumerate(all_sessions) if s.athlete == selected_athlete
]
athlete_sessions = [s for _, s in athlete_indexed]

if selected_athlete is not None:
    st.subheader(f"Overview — {selected_athlete}", anchor=False)

    comparison = compare_last_two_weeks(athlete_sessions, reference_date=reference_date_iso)
    goal_status = weekly_goal_status(
        athlete_sessions,
        goal_min=float(weekly_goal_min),
        reference_date=reference_date_iso,
    )
    total_min = cumulative_duration(athlete_sessions)
    athlete_flags = find_suspicious_sessions(athlete_sessions)

    # KPI row
    with st.container(horizontal=True):
        st.metric(
            "Total duration",
            format_duration_hm(total_min),
            delta=f"{len(athlete_sessions)} sessions",
            delta_color="off",
            border=True,
            help="Cumulative time across all recorded sessions (shown as h:mm).",
        )
        st.metric(
            f"Previous week ({comparison.previous_week})",
            format_duration_hm(comparison.previous_total_min),
            delta=f"{comparison.previous_sessions} sessions",
            delta_color="off",
            border=True,
            help=f"{comparison.previous_start} to {comparison.previous_end}",
        )
        if comparison.delta_pct is not None:
            delta_text = (
                f"{'+' if comparison.delta_min >= 0 else ''}"
                f"{format_duration_hm(comparison.delta_min)} ({comparison.delta_pct:+.0f}%)"
            )
        else:
            delta_text = (
                f"{'+' if comparison.delta_min >= 0 else ''}"
                f"{format_duration_hm(comparison.delta_min)} vs 0:00"
            )
        st.metric(
            f"Current week ({comparison.current_week})",
            format_duration_hm(comparison.current_total_min),
            delta=delta_text,
            border=True,
            help=f"{comparison.current_start} to {comparison.current_end}",
        )
        goal_delta = (
            "Goal met"
            if goal_status.achieved
            else f"{format_duration_hm(goal_status.remaining_min)} remaining"
        )
        st.metric(
            "Weekly goal",
            f"{format_duration_hm(goal_status.done_min)} / {format_duration_hm(goal_status.goal_min)}",
            delta=goal_delta,
            delta_color="normal" if goal_status.achieved else "off",
            border=True,
            help=f"ISO week {goal_status.week} progress against weekly goal.",
        )

    # Goal progress bar
    progress_ratio = min(1.0, goal_status.progress_pct / 100.0)
    status_label = "Reached" if goal_status.achieved else "In progress"
    st.progress(
        progress_ratio,
        text=(
            f"{goal_status.week} weekly goal ({status_label}): "
            f"{format_duration_hm(goal_status.done_min)} of "
            f"{format_duration_hm(goal_status.goal_min)} "
            f"({goal_status.progress_pct:.0f}%)"
        ),
    )

    # Charts row
    col_left, col_right = st.columns(2)
    with col_left.card(
        "Last 2 ISO weeks",
        icon=":material/compare_arrows:",
        caption=(
            f"{comparison.previous_week} ({comparison.previous_start} to {comparison.previous_end}) "
            f"vs {comparison.current_week} ({comparison.current_start} to {comparison.current_end})"
        ),
    ):
        compare_df = pd.DataFrame(
            {
                "week": [comparison.previous_week, comparison.current_week],
                "minutes": [comparison.previous_total_min, comparison.current_total_min],
            }
        )
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis", "valueFormatter": "%.0f min"},
                "dataset": {"source": compare_df},
                "xAxis": {"type": "category"},
                "yAxis": {"type": "value", "name": "Minutes"},
                "series": [
                    {
                        "type": "bar",
                        "name": "Duration (min)",
                        "encode": {"x": "week", "y": "minutes"},
                        "label": {"show": True, "position": "top", "formatter": "{c} min"},
                        "markLine": {
                            "silent": True,
                            "data": [
                                {
                                    "yAxis": float(weekly_goal_min),
                                    "name": "Weekly goal",
                                    "label": {"formatter": f"Goal: {weekly_goal_min} min"},
                                }
                            ],
                        },
                    }
                ],
            },
            height=290,
            alt=(
                f"Duration comparison between {comparison.previous_week} "
                f"({format_duration_hm(comparison.previous_total_min)}) and "
                f"{comparison.current_week} "
                f"({format_duration_hm(comparison.current_total_min)})"
            ),
        )

    with col_right.card(
        "Weekly training trend",
        icon=":material/trending_up:",
        caption="Consecutive ISO weeks (empty weeks shown as 0 min)",
    ):
        start_for_series = (
            min(s.date for s in athlete_sessions)
            if athlete_sessions
            else comparison.previous_start
        )
        end_for_series = max(
            reference_date_iso,
            max((s.date for s in athlete_sessions), default=reference_date_iso),
        )
        series_map = weekly_series_with_gaps(
            athlete_sessions,
            start_date=start_for_series,
            end_date=end_for_series,
        )
        trend_df = pd.DataFrame(
            {
                "week": list(series_map.keys()),
                "minutes": list(series_map.values()),
            }
        )
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis", "valueFormatter": "%.0f min"},
                "dataset": {"source": trend_df},
                "xAxis": {"type": "category"},
                "yAxis": {"type": "value", "name": "Minutes"},
                "dataZoom": [{"type": "inside"}],
                "series": [
                    {
                        "type": "bar",
                        "name": "Weekly duration (min)",
                        "encode": {"x": "week", "y": "minutes"},
                    }
                ],
            },
            height=290,
            alt=f"Weekly total duration trend for {selected_athlete} including empty zero-minute weeks",
        )

    # Progress per activity (never compare speed across different activities)
    st.subheader("Progress per activity", anchor=False)
    st.caption("Speed progression is calculated strictly within each activity type.")
    act_cols = st.columns(len(ACTIVITIES))
    for col, activity in zip(act_cols, ACTIVITIES):
        act_sessions = sorted(
            (s for s in athlete_sessions if s.activity == activity),
            key=lambda s: s.date,
        )
        pct = progress_per_activity(athlete_sessions, activity)
        latest_spd = speed_kmh(act_sessions[-1]) if act_sessions else None
        with col:
            value_str = f"{latest_spd:.1f} km/h" if latest_spd is not None else "No data"
            delta_str = f"{pct:+.1f}% vs first session" if pct is not None else "Need 2+ sessions"
            st.metric(
                activity.capitalize(),
                value_str,
                delta=delta_str,
                delta_color="normal" if pct is not None else "off",
                border=True,
                help=f"Latest average speed and progression across {len(act_sessions)} {activity} session(s).",
            )

    # Flagged suspicious sessions
    st.subheader("Consistency checks", anchor=False)
    if athlete_flags:
        st.warning(
            f"Found {len(athlete_flags)} rule violation(s) for {selected_athlete}. "
            f"See `{RULES_DOC_PATH}` for documented thresholds.",
            title="Suspicious sessions flagged",
        )
        flag_rows = [
            {
                "Rule": f"{flag.rule_id} ({flag.rule_name})",
                "Date": flag.session.date,
                "Activity": flag.session.activity,
                "Duration (h:mm)": format_duration_hm(flag.session.duration_min),
                "Distance (km)": round(flag.session.distance_km, 2),
                "Reason": flag.reason,
            }
            for flag in athlete_flags
        ]
        st.dataframe(
            pd.DataFrame(flag_rows),
            hide_index=True,
            alt=f"Flagged suspicious sessions for {selected_athlete}",
        )
    else:
        st.success(
            f"All {len(athlete_sessions)} sessions for {selected_athlete} pass the "
            f"consistency rules in `{RULES_DOC_PATH}`.",
            title="No suspicious sessions",
        )

    all_flags = find_suspicious_sessions(all_sessions)
    if len(all_flags) > len(athlete_flags):
        with st.expander(f"All athletes flagged sessions ({len(all_flags)} total)"):
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Athlete": f.session.athlete,
                            "Rule": f"{f.rule_id} ({f.rule_name})",
                            "Date": f.session.date,
                            "Activity": f.session.activity,
                            "Duration (h:mm)": format_duration_hm(f.session.duration_min),
                            "Distance (km)": round(f.session.distance_km, 2),
                            "Reason": f.reason,
                        }
                        for f in all_flags
                    ]
                ),
                hide_index=True,
                alt="Flagged suspicious sessions across all athletes",
            )

    # Sessions table for selected athlete
    st.subheader(f"Sessions — {selected_athlete}", anchor=False)
    table_rows = []
    for _, session in sorted(athlete_indexed, key=lambda pair: pair[1].date, reverse=True):
        row_flags = check_session(session)
        spd = speed_kmh(session)
        table_rows.append(
            {
                "Date": session.date,
                "ISO week": iso_week_key(session.date),
                "Activity": session.activity,
                "Duration (h:mm)": format_duration_hm(session.duration_min),
                "Distance (km)": round(session.distance_km, 2),
                "Speed (km/h)": round(spd, 2) if spd is not None else None,
                "Status": (
                    "Flagged: " + ", ".join(f.rule_id for f in row_flags)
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
            "Speed (km/h)": st.column_config.NumberColumn(format="%.2f km/h"),
        },
        alt=f"Recorded training sessions for {selected_athlete}",
    )

    # Individual PDF report export
    st.subheader("Individual PDF report", anchor=False)
    with st.container(border=True):
        report_col_left, report_col_right = st.columns([3, 2], vertical_alignment="center")
        with report_col_left:
            st.write(
                f"Generate a PDF report for **{selected_athlete}** containing KPI summary, "
                "last 2 ISO weeks comparison, weekly goal progress, Matplotlib charts "
                "(separate speed axis per activity), consistency flags, and session log."
            )
            st.caption(f"Saved to `{DEFAULT_REPORTS_DIR}/`")
        with report_col_right:
            with st.container(horizontal=True, vertical_alignment="center"):
                if st.button(
                    "Generate PDF",
                    icon=":material/picture_as_pdf:",
                    type="primary",
                    key="generate_pdf_btn",
                ):
                    with st.spinner(f"Building PDF report for {selected_athlete}..."):
                        report_path = generate_athlete_report(
                            selected_athlete,
                            all_sessions,
                            goal_min=float(weekly_goal_min),
                            reference_date=reference_date_iso,
                            output_dir=DEFAULT_REPORTS_DIR,
                        )
                    st.session_state.generated_reports[selected_athlete] = str(report_path)
                    st.success(f"Report saved to `{report_path}`.")

                report_path_str = st.session_state.generated_reports.get(selected_athlete)
                if report_path_str:
                    report_file = Path(report_path_str)
                    if report_file.exists():
                        st.download_button(
                            "Download PDF",
                            data=report_file.read_bytes(),
                            file_name=report_file.name,
                            mime="application/pdf",
                            icon=":material/download:",
                            key="download_pdf_btn",
                        )

# Manage sessions: Add / Edit / Delete (with session_state confirmation)
st.subheader("Manage sessions", anchor=False)
manage_action = st.segmented_control(
    "Action",
    options=["Add session", "Edit session", "Delete session"],
    default="Add session",
    required=True,
    key="manage_action",
)

if manage_action == "Add session":
    with st.form("add_session_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        with c1:
            add_athlete = st.text_input(
                "Athlete name",
                value=selected_athlete or "",
                placeholder="e.g. Ali",
            )
            add_date = st.date_input("Session date", value=ref_date_obj)
        with c2:
            add_activity = st.selectbox("Activity", options=ACTIVITIES)
            add_duration = st.number_input(
                "Duration (minutes)",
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
        submitted = st.form_submit_button("Add session", icon=":material/add:", type="primary")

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
            st.error(str(exc), title="Invalid session")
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
                    f"Added session for {new_session.athlete}, but flagged: {rules_txt}",
                )
            else:
                st.session_state.action_feedback = (
                    "success",
                    (
                        f"Added session for {new_session.athlete} on {new_session.date} "
                        f"({new_session.activity}, {format_duration_hm(new_session.duration_min)})."
                    ),
                )
            st.rerun()

elif manage_action == "Edit session":
    if not athlete_indexed:
        st.info("No sessions available to edit for this athlete.")
    else:
        ordered_pairs = sorted(athlete_indexed, key=lambda pair: pair[1].date, reverse=True)
        labels = [_session_label(idx, s) for idx, s in ordered_pairs]
        label_to_pair = dict(zip(labels, ordered_pairs))
        chosen_label = st.selectbox(
            "Select session to edit",
            options=labels,
            key="edit_session_select",
        )
        edit_idx, current = label_to_pair[chosen_label]

        with st.form(f"edit_session_form_{edit_idx}"):
            c1, c2, c3 = st.columns(3)
            with c1:
                edit_athlete = st.text_input("Athlete name", value=current.athlete)
                edit_date = st.date_input(
                    "Session date",
                    value=date.fromisoformat(current.date),
                )
            with c2:
                edit_activity = st.selectbox(
                    "Activity",
                    options=ACTIVITIES,
                    index=ACTIVITIES.index(current.activity) if current.activity in ACTIVITIES else 0,
                )
                edit_duration = st.number_input(
                    "Duration (minutes)",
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
                "Save changes",
                icon=":material/save:",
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
                st.error(str(exc), title="Invalid edit")
            else:
                updated = list(all_sessions)
                updated[edit_idx] = edited_session
                updated.sort(key=lambda s: (s.date, s.athlete))
                flags = check_session(edited_session)
                save_sessions(updated, DEFAULT_SESSIONS_PATH)
                st.session_state.sessions = updated
                st.session_state.selected_athlete = edited_session.athlete
                if flags:
                    rules_txt = ", ".join(f"{f.rule_id}: {f.reason}" for f in flags)
                    st.session_state.action_feedback = (
                        "warning",
                        f"Updated session, but flagged: {rules_txt}",
                    )
                else:
                    st.session_state.action_feedback = (
                        "success",
                        (
                            f"Updated session for {edited_session.athlete} on {edited_session.date} "
                            f"({format_duration_hm(edited_session.duration_min)})."
                        ),
                    )
                st.rerun()

elif manage_action == "Delete session":
    if not athlete_indexed:
        st.info("No sessions available to delete for this athlete.")
    else:
        ordered_pairs = sorted(athlete_indexed, key=lambda pair: pair[1].date, reverse=True)
        labels = [_session_label(idx, s) for idx, s in ordered_pairs]
        label_to_idx = {label: pair[0] for label, pair in zip(labels, ordered_pairs)}
        chosen_label = st.selectbox(
            "Select session to delete",
            options=labels,
            key="delete_session_select",
        )
        chosen_idx = label_to_idx[chosen_label]
        st.button(
            "Delete selected session",
            icon=":material/delete:",
            on_click=_request_delete,
            args=(chosen_idx,),
        )

# Confirmation step using st.session_state
pending_idx = st.session_state.pending_delete_index
if pending_idx is not None and 0 <= pending_idx < len(all_sessions):
    pending = all_sessions[pending_idx]
    st.warning(
        (
            f"You are about to permanently delete the session for **{pending.athlete}** "
            f"on **{pending.date}** ({pending.activity}, "
            f"{format_duration_hm(pending.duration_min)}, {pending.distance_km:.2f} km)."
        ),
        title="Confirm deletion",
    )
    with st.container(horizontal=True):
        st.button(
            "Confirm delete",
            icon=":material/check:",
            type="primary",
            on_click=_confirm_delete,
        )
        st.button(
            "Cancel",
            icon=":material/close:",
            on_click=_cancel_delete,
        )
