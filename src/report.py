"""Individual athlete PDF report generator for SportTrack.

Builds a formatted PDF report per athlete using ReportLab and Matplotlib charts
and saves it to ``data/reports/``. Does NOT import Streamlit.
"""

from collections.abc import Iterable
from datetime import date
import io
from pathlib import Path
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from src.consistency import check_session, find_suspicious_sessions, RULES_DOC_PATH
from src.metrics import cumulative_duration, progress_per_activity, speed_kmh
from src.models import ACTIVITIES, Session
from src.weekly import (
    compare_last_two_weeks,
    iso_week_key,
    weekly_goal_status,
    weekly_series_with_gaps,
)

DEFAULT_REPORTS_DIR = Path("data/reports")

_PRIMARY = colors.HexColor("#1F4E79")
_ACCENT = colors.HexColor("#2E86AB")
_LIGHT_BG = colors.HexColor("#F2F6FA")
_BORDER = colors.HexColor("#CBD5E1")
_WARN_BG = colors.HexColor("#FFF4E5")
_OK_BG = colors.HexColor("#ECFDF5")

_ACTIVITY_COLORS: dict[str, str] = {
    "course": "#2E86AB",
    "vélo": "#D97706",
    "natation": "#0F766E",
}


def _format_duration_hm(minutes: float) -> str:
    """Format duration in minutes as ``H:MM`` for report display only."""
    sign = "-" if minutes < 0 else ""
    total_minutes = int(round(abs(minutes)))
    hours, mins = divmod(total_minutes, 60)
    return f"{sign}{hours}:{mins:02d}"


def _safe_filename(athlete: str) -> str:
    """Convert an athlete name into a safe filename stem."""
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", athlete.strip()).strip("_").lower()
    return cleaned or "athlete"


def _build_weekly_chart(
    series: dict[str, float],
    goal_min: float,
    athlete: str,
) -> io.BytesIO:
    """Create a Matplotlib bar chart of weekly durations including empty weeks."""
    buf = io.BytesIO()
    fig, ax = plt.subplots(figsize=(7.2, 3.0), dpi=160)

    weeks = list(series.keys())
    values = list(series.values())

    if weeks:
        x_pos = range(len(weeks))
        ax.bar(x_pos, values, color="#2E86AB", width=0.65, label="Weekly duration")
        ax.axhline(
            goal_min,
            color="#B45309",
            linestyle="--",
            linewidth=1.3,
            label=f"Goal ({goal_min:.0f} min)",
        )
        ax.set_xticks(list(x_pos))
        ax.set_xticklabels(weeks, rotation=45, ha="right", fontsize=7.5)
        ax.set_ylim(bottom=0, top=max(max(values, default=0.0), goal_min) * 1.18 + 10)
        ax.legend(loc="upper right", fontsize=8, frameon=False)
    else:
        ax.text(0.5, 0.5, "No weekly data", ha="center", va="center", fontsize=10)
        ax.set_xticks([])
        ax.set_yticks([])

    ax.set_title(f"Weekly duration — {athlete} (empty weeks shown as 0 min)", fontsize=10, pad=8)
    ax.set_ylabel("Duration (min)", fontsize=8.5)
    ax.grid(axis="y", linestyle=":", alpha=0.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf


def _build_activity_speed_charts(
    sessions: list[Session],
    athlete: str,
) -> io.BytesIO:
    """Create separate speed-over-time subplots per activity.

    Never compares speeds from different activities on the same axis.
    """
    buf = io.BytesIO()
    fig, axes = plt.subplots(1, len(ACTIVITIES), figsize=(7.4, 2.5), dpi=160)

    for ax, activity in zip(axes, ACTIVITIES):
        act_sessions = sorted(
            (s for s in sessions if s.activity == activity),
            key=lambda s: s.date,
        )
        points = [(s.date, spd) for s in act_sessions if (spd := speed_kmh(s)) is not None]
        color = _ACTIVITY_COLORS.get(activity, "#2E86AB")

        if points:
            xs = list(range(len(points)))
            ys = [p[1] for p in points]
            ax.plot(xs, ys, marker="o", markersize=4, linewidth=1.6, color=color)
            if len(points) == 1:
                ax.set_xticks([0])
                ax.set_xticklabels([points[0][0][5:]], fontsize=7)
            else:
                step = max(1, len(points) // 3)
                tick_idx = list(range(0, len(points), step))
                if tick_idx[-1] != len(points) - 1:
                    tick_idx.append(len(points) - 1)
                ax.set_xticks(tick_idx)
                ax.set_xticklabels([points[i][0][5:] for i in tick_idx], rotation=35, ha="right", fontsize=6.5)
        else:
            ax.text(0.5, 0.5, "No data", ha="center", va="center", fontsize=8, color="#64748B")
            ax.set_xticks([])

        ax.set_title(activity.capitalize(), fontsize=9, fontweight="bold")
        ax.set_ylabel("km/h", fontsize=7.5)
        ax.grid(axis="y", linestyle=":", alpha=0.5)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    fig.suptitle(
        f"Average speed per activity — {athlete} (independent axes)",
        fontsize=9.5,
        y=1.02,
    )
    fig.tight_layout()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf


def generate_athlete_report(
    athlete: str,
    sessions: Iterable[Session],
    *,
    goal_min: float = 180.0,
    reference_date: str | None = None,
    output_dir: str | Path = DEFAULT_REPORTS_DIR,
) -> Path:
    """Generate an individual PDF report with Matplotlib charts for one athlete.

    Args:
        athlete: Name of the athlete to report on.
        sessions: Full or filtered iterable of Session objects.
        goal_min: Weekly training goal in minutes (must be > 0).
        reference_date: Optional ISO date string (YYYY-MM-DD) selecting the
            reference ISO week. Defaults to latest session date or today.
        output_dir: Directory where the PDF file will be saved
            (defaults to ``data/reports``).

    Returns:
        Path to the generated PDF file.
    """
    athlete_sessions = sorted(
        (s for s in sessions if s.athlete == athlete),
        key=lambda s: s.date,
    )
    ref_iso = (
        reference_date
        if reference_date is not None
        else max((s.date for s in athlete_sessions), default=date.today().isoformat())
    )

    comparison = compare_last_two_weeks(athlete_sessions, reference_date=ref_iso)
    goal_status = weekly_goal_status(
        athlete_sessions,
        goal_min=goal_min,
        reference_date=ref_iso,
    )
    total_min = cumulative_duration(athlete_sessions)
    flags = find_suspicious_sessions(athlete_sessions)

    start_date = (
        athlete_sessions[0].date if athlete_sessions else comparison.previous_start
    )
    end_date = max(
        ref_iso,
        athlete_sessions[-1].date if athlete_sessions else ref_iso,
    )
    weekly_map = weekly_series_with_gaps(
        athlete_sessions,
        start_date=start_date,
        end_date=end_date,
    )

    reports_dir = Path(output_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = reports_dir / f"{_safe_filename(athlete)}_report.pdf"

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=19,
        textColor=_PRIMARY,
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=12,
    )
    section_style = ParagraphStyle(
        "SectionHeading",
        parent=styles["Heading2"],
        fontSize=12.5,
        textColor=_PRIMARY,
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=6,
    )

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=1.6 * cm,
        rightMargin=1.6 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
        title=f"SportTrack Report - {athlete}",
    )

    elements: list[object] = [
        Paragraph(f"SportTrack Individual Report — {athlete}", title_style),
        Paragraph(
            f"Reference date: {ref_iso} | Generated: {date.today().isoformat()} | "
            f"Total sessions: {len(athlete_sessions)}",
            subtitle_style,
        ),
    ]

    # KPI summary table
    delta_str = f"{'+' if comparison.delta_min >= 0 else ''}{_format_duration_hm(comparison.delta_min)}"
    if comparison.delta_pct is not None:
        delta_str += f" ({comparison.delta_pct:+.0f}%)"
    goal_label = "Reached" if goal_status.achieved else f"{_format_duration_hm(goal_status.remaining_min)} left"

    kpi_data = [
        ["Metric", "Value", "Details"],
        ["Total duration", _format_duration_hm(total_min), f"{len(athlete_sessions)} sessions"],
        [
            f"Previous week ({comparison.previous_week})",
            _format_duration_hm(comparison.previous_total_min),
            f"{comparison.previous_start} to {comparison.previous_end} ({comparison.previous_sessions} sessions)",
        ],
        [
            f"Current week ({comparison.current_week})",
            _format_duration_hm(comparison.current_total_min),
            f"{comparison.current_start} to {comparison.current_end} | Delta: {delta_str}",
        ],
        [
            f"Weekly goal ({goal_status.week})",
            f"{_format_duration_hm(goal_status.done_min)} / {_format_duration_hm(goal_status.goal_min)}",
            f"{goal_status.progress_pct:.0f}% — {goal_label}",
        ],
    ]
    kpi_table = Table(kpi_data, colWidths=[5.2 * cm, 3.8 * cm, 8.8 * cm])
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _PRIMARY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _LIGHT_BG]),
                ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(kpi_table)

    # Progress per activity table (separate rows, never cross-comparing speeds)
    elements.append(Paragraph("Progress per activity", section_style))
    elements.append(
        Paragraph(
            "Speed progression is computed strictly within each activity type.",
            body_style,
        )
    )
    act_rows = [["Activity", "Sessions", "Latest speed", "Progression vs first"]]
    for activity in ACTIVITIES:
        act_list = [s for s in athlete_sessions if s.activity == activity]
        latest_spd = speed_kmh(act_list[-1]) if act_list else None
        pct = progress_per_activity(athlete_sessions, activity)
        act_rows.append(
            [
                activity.capitalize(),
                str(len(act_list)),
                f"{latest_spd:.1f} km/h" if latest_spd is not None else "N/A",
                f"{pct:+.1f}%" if pct is not None else "Need 2+ sessions",
            ]
        )
    act_table = Table(act_rows, colWidths=[4.2 * cm, 2.8 * cm, 4.4 * cm, 6.4 * cm])
    act_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _ACCENT),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _LIGHT_BG]),
                ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(act_table)

    # Charts
    elements.append(Paragraph("Training volume & speed trends", section_style))
    weekly_buf = _build_weekly_chart(weekly_map, goal_min=goal_min, athlete=athlete)
    elements.append(Image(weekly_buf, width=17.4 * cm, height=7.2 * cm))
    elements.append(Spacer(1, 0.35 * cm))

    speed_buf = _build_activity_speed_charts(athlete_sessions, athlete=athlete)
    elements.append(Image(speed_buf, width=17.6 * cm, height=6.0 * cm))

    # Consistency flags
    elements.append(Paragraph("Consistency checks", section_style))
    if flags:
        flag_rows = [["Rule", "Date", "Activity", "Reason"]]
        for flag in flags:
            flag_rows.append(
                [
                    f"{flag.rule_id} ({flag.rule_name})",
                    flag.session.date,
                    flag.session.activity,
                    flag.reason,
                ]
            )
        flag_table = Table(flag_rows, colWidths=[4.5 * cm, 2.3 * cm, 2.2 * cm, 8.8 * cm])
        flag_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#B45309")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("BACKGROUND", (0, 1), (-1, -1), _WARN_BG),
                    ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(flag_table)
    else:
        ok_box = Table(
            [[f"All {len(athlete_sessions)} sessions pass the documented rules in {RULES_DOC_PATH}."]],
            colWidths=[17.8 * cm],
        )
        ok_box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), _OK_BG),
                    ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#0F766E")),
                    ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#065F46")),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        elements.append(ok_box)

    # Full session log
    elements.append(Paragraph("Session history", section_style))
    if athlete_sessions:
        log_rows = [["Date", "Week", "Activity", "Duration", "Distance", "Speed", "Status"]]
        for session in sorted(athlete_sessions, key=lambda s: s.date, reverse=True):
            spd = speed_kmh(session)
            row_flags = check_session(session)
            status = (
                "Flagged: " + ", ".join(f.rule_id for f in row_flags)
                if row_flags
                else "OK"
            )
            log_rows.append(
                [
                    session.date,
                    iso_week_key(session.date),
                    session.activity,
                    _format_duration_hm(session.duration_min),
                    f"{session.distance_km:.2f} km",
                    f"{spd:.2f} km/h" if spd is not None else "N/A",
                    status,
                ]
            )
        log_table = Table(
            log_rows,
            colWidths=[2.5 * cm, 2.2 * cm, 2.2 * cm, 2.1 * cm, 2.6 * cm, 2.6 * cm, 3.6 * cm],
            repeatRows=1,
        )
        log_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), _PRIMARY),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _LIGHT_BG]),
                    ("GRID", (0, 0), (-1, -1), 0.35, _BORDER),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ]
            )
        )
        elements.append(log_table)
    else:
        elements.append(Paragraph("No sessions recorded for this athlete.", body_style))

    doc.build(elements)
    return pdf_path
