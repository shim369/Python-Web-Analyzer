"""画面全体の見た目(白×黒×オレンジ)と、画面共通の小さな部品。

基本の配色は .streamlit/config.toml の [theme] で指定し、ここでは
Streamlitの設定だけでは変えられない部分を上書きする。
"""

from __future__ import annotations

import streamlit as st

_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Red+Hat+Display:wght@500;700;900&family=Zen+Kaku+Gothic+New:wght@500;700;900&display=swap');
.stApp { --ink: #1b1b1a; --accent: #ff7a1f; --hot: #bd3f00; }
.stApp, .stApp p, .stApp label, .stApp button, .stApp input, .stApp h1, .stApp h2, .stApp h3, .stApp li {
    font-family: "Red Hat Display", "Zen Kaku Gothic New", "Hiragino Kaku Gothic ProN", "Yu Gothic", sans-serif;
}
.stApp [data-testid="stHeader"] { background: #efefec; }
.stApp .block-container { max-width: 1280px; padding: 4.2rem clamp(1rem, 3.4vw, 2.75rem) 2rem; }
.stApp .app-title { font-size: 34px; line-height: 1.1; font-weight: 900; color: var(--ink); white-space: nowrap; transform: translateY(-8px); }
.lead-title { margin: .6rem 0 .6rem; font-size: 30px; line-height: 1.3; font-weight: 900; color: var(--ink); }
.lead-text { margin: 0 0 1.2rem; font-size: 16px; line-height: 1.75; }

.stApp .stButton > button, .stApp .stDownloadButton > button {
    min-height: 48px; border-radius: 24px; padding: 0 26px; border: 2px solid var(--ink); background: transparent; color: var(--ink); transition: background .2s;
}
.stApp .stButton > button p, .stApp .stDownloadButton > button p { font-weight: 700; font-size: 16px; }
.stApp .stButton > button:hover, .stApp .stDownloadButton > button:hover { background: #fff; color: var(--ink); border-color: var(--ink); }
.stApp .stButton > button[kind="primary"], .stApp .stDownloadButton > button[kind="primary"] { background: var(--accent); border-color: var(--accent); color: var(--ink); }
.stApp .stButton > button[kind="primary"]:hover, .stApp .stDownloadButton > button[kind="primary"]:hover { background: #ff9147; border-color: #ff9147; }
.stApp button:focus-visible { outline: 3px solid var(--hot); outline-offset: 2px; }

.stApp [data-testid="stButtonGroup"] button { min-height: 44px; border-color: var(--ink); background: transparent; color: var(--ink); }
.stApp [data-testid="stButtonGroup"] button[aria-checked="true"], .stApp [data-testid="stButtonGroup"] button[kind$="Active"],
.stApp [data-testid="stButtonGroup"] button[kind$="Active"]:hover { background: var(--ink) !important; color: #fff !important; border-color: var(--ink) !important; }
.stApp [data-testid="stButtonGroup"] button p { font-weight: 700; }

.figures { display: flex; flex-wrap: wrap; gap: 8px 48px; margin: .4rem 0 1rem; color: var(--ink); }
.figures div { font-size: 15px; }
.figures b { display: block; font-size: 52px; line-height: 1.1; font-weight: 900; font-variant-numeric: tabular-nums; }
.figures small { font-size: 18px; font-weight: 500; margin-left: 4px; }

.cells { display: grid; grid-template-columns: repeat(auto-fill, minmax(34px, 1fr)); gap: 3px; margin-bottom: 1.2rem; }
.cells i { height: 18px; background: #fff; box-shadow: inset 0 0 0 1px #cfcfc9; }
.cells i.on { background: var(--accent); box-shadow: none; }
.cells i.now { animation: cell 1.2s ease-in-out infinite alternate; }
@keyframes cell { from { background: #fff; } to { background: #ffc79e; } }
@media (prefers-reduced-motion: reduce) { .cells i.now { animation: none; } }
</style>
"""

# マス目で表す最大数。これより多い場合は割合で塗る
MAX_CELLS = 120


def apply_theme() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def render_lead(title: str, text: str) -> None:
    st.markdown(f'<div class="lead-title">{title}</div><p class="lead-text">{text}</p>', unsafe_allow_html=True)


def render_figures(figures: list[tuple[str, str, str]]) -> None:
    """(ラベル, 数値, 単位)を大きな数字で横に並べる。"""
    body = "".join(f"<div>{label}<b>{value}<small>{unit}</small></b></div>" for label, value, unit in figures)
    st.markdown(f'<div class="figures">{body}</div>', unsafe_allow_html=True)


def cell_classes(done: int, total: int, running: bool, parallel: int = 5) -> list[str]:
    """進捗を表すマス目の、1マスごとのクラス名を返す。"""
    if total <= 0:
        return []
    count = min(total, MAX_CELLS)
    filled = done * count // total
    active = parallel if running else 0
    return ["on" if i < filled else "now" if i < filled + active else "" for i in range(count)]


def render_cells(done: int, total: int, running: bool) -> None:
    """Excelのセルが埋まっていくように、進捗をマス目で表す。"""
    body = "".join(f'<i class="{c}"></i>' for c in cell_classes(done, total, running))
    st.markdown(f'<div class="cells" role="img" aria-label="{total}件中{done}件完了">{body}</div>', unsafe_allow_html=True)
