"""Page registry. Mirrors the original React navigation (Home, Workspace, Devices, Experiments, Benchmarks, Exports)."""

from __future__ import annotations

import streamlit as st

from .views import (
    chat,
    comparison,
    dashboard,
    experiments,
    home,
    jobs,
    physics,
    replay,
    settings,
    simulation,
    templates,
)


def build_pages(default_key: str = "home") -> dict[str, st.Page]:
    spec = [
        ("home", home.render, "Home", ":material/home:", "home"),
        ("chat", chat.render, "AI Workspace", ":material/forum:", "workspace"),
        ("experiments", experiments.render, "Experiments", ":material/table_view:", "experiments"),
        ("dashboard", dashboard.render, "Results Dashboard", ":material/monitoring:", "dashboard"),
        ("comparison", comparison.render, "Benchmarks & Comparison", ":material/compare:", "benchmarks"),
        ("physics", physics.render, "Physics Validation", ":material/rule:", "physics"),
        ("simulation", simulation.render, "Exports & SPICE", ":material/memory:", "exports"),
        ("templates", templates.render, "Device Library", ":material/category:", "devices"),
        ("jobs", jobs.render, "Training Jobs", ":material/work_history:", "jobs"),
        ("replay", replay.render, "Replay", ":material/replay:", "replay"),
        ("settings", settings.render, "Settings & Health", ":material/settings:", "settings"),
    ]
    return {key: st.Page(fn, title=title, icon=icon, url_path=url, default=key == default_key) for key, fn, title, icon, url in spec}


SECTIONS = {
    "Platform": ["home", "chat", "templates"],
    "Results": ["experiments", "dashboard", "comparison", "physics", "simulation"],
    "Operations": ["jobs", "replay", "settings"],
}
