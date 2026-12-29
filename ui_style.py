"""Visual styling and reusable UI helpers for the SportTrack dashboard."""

import base64
import html
from pathlib import Path

import streamlit as st

ACTIVITY_COLORS: dict[str, str] = {
    "course": "#F97316",
    "vélo": "#0EA5E9",
    "natation": "#6366F1",
}

ACCENT_GREEN = "#22C55E"

CSS: str = """
<style>
/* Hide default Streamlit menu/deploy chrome while keeping sidebar toggle visible across all browsers */
#MainMenu,
[data-testid="stMainMenu"],
[data-testid="stAppDeployButton"],
[data-testid="stDecoration"],
[data-testid="stStatusWidget"],
footer {
    visibility: hidden !important;
    display: none !important;
}

header[data-testid="stHeader"] {
    background: transparent !important;
    border-bottom: none !important;
    visibility: visible !important;
    pointer-events: none;
}

header[data-testid="stHeader"] button,
[data-testid="stToolbar"] {
    pointer-events: auto;
}

[data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"] {
    visibility: visible !important;
    display: inline-flex !important;
    opacity: 1 !important;
    z-index: 999999 !important;
    color: #E5F2EA !important;
    background-color: #121A16 !important;
    border: 1px solid #1F2D26 !important;
    border-radius: 8px !important;
}

/* Base layout and typography */
.stApp {
    background-color: #0B0F0D;
    color: #E5F2EA;
}

[data-testid="stSidebar"] {
    background-color: #121A16 !important;
    border-right: 1px solid #1F2D26 !important;
    visibility: visible !important;
    z-index: 999998 !important;
}

.block-container {
    padding-top: 1.25rem;
    padding-bottom: 2.25rem;
    max-width: 1320px;
}

h1, h2, h3 {
    color: #E5F2EA !important;
    letter-spacing: -0.02em;
}

.banner-subtitle {
    color: #94A89D;
    font-size: 14px;
    margin-top: -0.35rem;
    margin-bottom: 0.75rem;
}

/* Keep banner compact so KPI cards stay above the fold */
[data-testid="stImage"] img {
    max-height: 112px;
    width: 100%;
    object-fit: cover;
    border-radius: 10px;
    border: 1px solid #1F2D26;
}

/* Sidebar branding and radio navigation */
.sidebar-brand {
    font-size: 1.2rem;
    font-weight: 700;
    color: #E5F2EA;
    padding: 0.25rem 0 0.7rem 0;
    border-bottom: 1px solid #1F2D26;
    margin-bottom: 0.7rem;
}

[data-testid="stSidebar"] [data-testid="stRadio"] > label {
    display: none;
}

[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] {
    gap: 0.25rem;
}

[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] label {
    background-color: transparent;
    border: 1px solid transparent;
    border-left: 3px solid transparent;
    border-radius: 6px;
    padding: 0.45rem 0.75rem;
    margin: 0;
}

[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] label:hover {
    background-color: #16221C;
}

[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] label[data-checked="true"],
[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] label:has(input:checked) {
    background-color: #16241C;
    border-left: 3px solid #22C55E;
}

[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] label[data-checked="true"] p,
[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] label:has(input:checked) p {
    color: #22C55E !important;
    font-weight: 600;
}

[data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] label > div:first-child {
    display: none;
}

/* Progress bars: green fill on dark track */
[data-testid="stProgress"] > div > div > div {
    background-color: #1F2D26 !important;
}

[data-testid="stProgress"] > div > div > div > div {
    background-color: #22C55E !important;
}

/* Sidebar goal card */
.sidebar-goal-card {
    background-color: #0B0F0D;
    border: 1px solid #1F2D26;
    border-radius: 10px;
    padding: 12px 14px;
    margin-top: 0.7rem;
    margin-bottom: 0.45rem;
}

.sidebar-goal-title {
    font-size: 13px;
    color: #94A89D;
    margin-bottom: 4px;
}

.sidebar-goal-value {
    font-size: 14px;
    font-weight: 600;
    color: #E5F2EA;
    font-variant-numeric: tabular-nums;
}

/* Section spacing */
.section-spacer {
    height: 20px;
}

/* Keep charts opaque over the background image */
[data-testid="stVegaLiteChart"] {
    background-color: #121A16;
    border: 1px solid #1F2D26;
    border-radius: 10px;
    padding: 12px;
}

/* KPI cards: flat #121A16, #1F2D26 border, 3px #22C55E top border */
.st-card {
    background-color: #121A16;
    border: 1px solid #1F2D26;
    border-top: 3px solid #22C55E;
    border-radius: 10px;
    padding: 16px;
    margin-bottom: 8px;
}

.kpi-label {
    font-size: 13px;
    font-weight: 500;
    color: #94A89D;
    margin-bottom: 6px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.kpi-value-row {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px;
}

.kpi-value {
    font-size: clamp(1.25rem, 1.95vw, 1.7rem);
    font-weight: 700;
    color: #E5F2EA;
    font-variant-numeric: tabular-nums;
    line-height: 1.15;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.kpi-trend-up {
    font-size: 12px;
    font-weight: 600;
    color: #22C55E;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
}

.kpi-trend-down {
    font-size: 12px;
    font-weight: 600;
    color: #F87171;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
}

.kpi-trend-neutral {
    font-size: 12px;
    font-weight: 600;
    color: #94A89D;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
}

/* Task-style recent sessions list (no avatars, sport dot + status badge) */
.session-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 11px 14px;
    background-color: #121A16;
    border: 1px solid #1F2D26;
    border-radius: 10px;
    margin-bottom: 8px;
}

.session-left {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
}

.sport-dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    flex-shrink: 0;
}

.session-meta {
    display: flex;
    flex-direction: column;
    min-width: 0;
}

.session-title {
    font-size: 14px;
    font-weight: 600;
    color: #E5F2EA;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.session-sub {
    font-size: 12px;
    color: #94A89D;
    font-variant-numeric: tabular-nums;
}

.session-right {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;
}

.session-duration {
    font-size: 13px;
    font-weight: 600;
    color: #E5F2EA;
    font-variant-numeric: tabular-nums;
}

.status-badge-warn {
    font-size: 11px;
    font-weight: 600;
    color: #FBBF24;
    background-color: rgba(251, 191, 36, 0.12);
    border: 1px solid rgba(251, 191, 36, 0.35);
    padding: 2px 8px;
    border-radius: 6px;
    white-space: nowrap;
}
</style>
"""


def _load_background_css() -> str:
    """Return CSS for the .stApp background image, or empty string if missing."""
    bg_path = Path(__file__).parent / "assets" / "background.jpg"
    if not bg_path.is_file():
        return ""
    encoded = base64.b64encode(bg_path.read_bytes()).decode("ascii")
    return f"""
    <style>
    .stApp {{
        background-image:
            linear-gradient(rgba(11, 15, 13, 0.88), rgba(11, 15, 13, 0.94)),
            url("data:image/jpeg;base64,{encoded}");
        background-size: cover;
        background-position: center;
        background-attachment: fixed;
    }}
    </style>
    """


def apply_style() -> None:
    """Inject the custom dark-theme CSS and optional background into the page."""
    st.markdown(CSS, unsafe_allow_html=True)
    bg_css = _load_background_css()
    if bg_css:
        st.markdown(bg_css, unsafe_allow_html=True)


def kpi_card(
    label: str,
    value: str,
    trend: str = "",
    trend_direction: str = "neutral",
) -> None:
    """Render a flat dark KPI card with a 3px green top border and tabular value.

    Args:
        label: Normal-case 13px muted label.
        value: Primary metric value displayed in tabular numerals.
        trend: Short trend string (e.g. "+12 %").
        trend_direction: One of "up", "down", or "neutral".
    """
    trend_cls = {
        "up": "kpi-trend-up",
        "down": "kpi-trend-down",
    }.get(trend_direction, "kpi-trend-neutral")

    safe_label = html.escape(label)
    safe_value = html.escape(value)
    safe_trend = html.escape(trend)
    trend_html = f'<span class="{trend_cls}">{safe_trend}</span>' if safe_trend else ""

    st.markdown(
        f"""
        <div class="st-card">
            <div class="kpi-label">{safe_label}</div>
            <div class="kpi-value-row">
                <div class="kpi-value">{safe_value}</div>
                {trend_html}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_session_row(
    athlete: str,
    date_iso: str,
    activity: str,
    duration_hm: str,
    is_consistent: bool,
    dot_color: str,
) -> None:
    """Render one compact session row with sport dot and status badge."""
    badge_cls = "status-badge-ok" if is_consistent else "status-badge-warn"
    badge_text = "Cohérente" if is_consistent else "À vérifier"

    st.markdown(
        f"""
        <div class="session-row">
            <div class="session-left">
                <span class="sport-dot" style="background-color: {html.escape(dot_color)};"></span>
                <div class="session-meta">
                    <span class="session-title">{html.escape(activity.capitalize())} · {html.escape(athlete)}</span>
                    <span class="session-sub">{html.escape(date_iso)}</span>
                </div>
            </div>
            <div class="session-right">
                <span class="session-duration">{html.escape(duration_hm)}</span>
                <span class="{badge_cls}">{badge_text}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
