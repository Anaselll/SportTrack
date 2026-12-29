"""Visual styling and reusable UI components for the SportTrack dashboard."""

import html

import streamlit as st

ACTIVITY_COLORS: dict[str, str] = {
    "course": "#F97316",
    "vélo": "#06B6D4",
    "natation": "#8B5CF6",
}

DEFAULT_ACCENT = "#38BDF8"

CSS: str = """
<style>
/* App background and base typography */
.stApp {
    background-color: #0B1220;
    color: #E2E8F0;
}

[data-testid="stSidebar"] {
    background-color: #0F172A;
    border-right: 1px solid rgba(148, 163, 184, 0.12);
}

.block-container {
    padding-top: 1.75rem;
    padding-bottom: 2.5rem;
    max-width: 1280px;
}

/* Headings */
h1, h2, h3 {
    color: #F1F5F9 !important;
    letter-spacing: -0.02em;
}

.st-subtitle {
    color: #94A3B8;
    font-size: 0.98rem;
    margin-top: -0.35rem;
    margin-bottom: 1.25rem;
}

.section-heading {
    color: #F1F5F9;
    font-size: 1.12rem;
    font-weight: 600;
    margin: 0.25rem 0 0.75rem 0;
}

/* KPI cards */
.kpi-card {
    background: linear-gradient(145deg, #111C32 0%, #16233F 100%);
    border: 1px solid rgba(148, 163, 184, 0.14);
    border-radius: 14px;
    padding: 1rem 1.15rem 0.95rem 1.15rem;
    box-shadow: 0 10px 24px rgba(2, 6, 23, 0.45);
    position: relative;
    overflow: hidden;
    margin-bottom: 0.75rem;
    min-width: 0;
}

.kpi-label {
    font-size: 0.72rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #94A3B8;
    margin-bottom: 0.45rem;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.kpi-value {
    font-size: clamp(1.3rem, 2.1vw, 1.85rem);
    font-weight: 700;
    color: #E2E8F0;
    line-height: 1.2;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.kpi-bar {
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    height: 4px;
}

/* Sport legend badges */
.sport-legend {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin: 0.25rem 0 1rem 0;
}

.sport-badge {
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
    padding: 0.28rem 0.7rem;
    border-radius: 999px;
    background: #111C32;
    border: 1px solid rgba(148, 163, 184, 0.18);
    font-size: 0.8rem;
    font-weight: 600;
    color: #E2E8F0;
    text-transform: capitalize;
}

.sport-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    display: inline-block;
}

/* Clean panel styling */
.panel-card {
    background: linear-gradient(145deg, #111C32 0%, #16233F 100%);
    border: 1px solid rgba(148, 163, 184, 0.14);
    border-radius: 14px;
    padding: 1rem 1.15rem;
    box-shadow: 0 8px 20px rgba(2, 6, 23, 0.35);
    margin-bottom: 0.75rem;
}

.panel-title {
    font-size: 0.95rem;
    font-weight: 600;
    color: #F1F5F9;
    margin-bottom: 0.2rem;
}

.panel-sub {
    font-size: 0.8rem;
    color: #94A3B8;
    margin-bottom: 0.6rem;
}

/* Tabs refinement */
[data-baseweb="tab-list"] {
    gap: 0.5rem;
    border-bottom: 1px solid rgba(148, 163, 184, 0.14);
}

[data-baseweb="tab"] {
    color: #94A3B8;
    font-weight: 600;
}

[aria-selected="true"] {
    color: #E2E8F0 !important;
}
</style>
"""


def apply_style() -> None:
    """Inject the custom dark-theme CSS into the Streamlit page."""
    st.markdown(CSS, unsafe_allow_html=True)


def kpi_card(label: str, value: str, accent: str) -> None:
    """Render a styled KPI card with a colored bottom accent bar.

    Args:
        label: Short uppercase-styled metric label.
        value: Formatted metric value to display prominently.
        accent: Hex color string for the bottom accent bar.
    """
    safe_label = html.escape(label)
    safe_value = html.escape(value)
    safe_accent = html.escape(accent)
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{safe_label}</div>
            <div class="kpi-value">{safe_value}</div>
            <div class="kpi-bar" style="background-color: {safe_accent};"></div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sport_legend() -> None:
    """Render a compact horizontal legend of sport accent badges."""
    badges = "".join(
        (
            f'<span class="sport-badge">'
            f'<span class="sport-dot" style="background-color: {html.escape(color)};"></span>'
            f"{html.escape(activity)}"
            f"</span>"
        )
        for activity, color in ACTIVITY_COLORS.items()
    )
    st.markdown(f'<div class="sport-legend">{badges}</div>', unsafe_allow_html=True)
