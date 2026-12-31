"""画面全体の見た目(黒地に白)とヘッダー。本体の見た目は assets のCSSにある。

基本の配色は .streamlit/config.toml の [theme] で指定し、ここでは
Streamlitの設定だけでは変えられない部分を上書きする。
"""

from __future__ import annotations

import base64
from pathlib import Path

import streamlit as st

_FONT = base64.b64encode((Path(__file__).parent / "assets" / "disc_num.woff2").read_bytes()).decode()

# 数字と題字だけの書体(Archivo, SIL Open Font License)。使う文字だけを同梱し、外部には取りに行かない
_FONT_CSS = f'<style>@font-face {{ font-family: "Disc Num"; font-weight: 800; src: url(data:font/woff2;base64,{_FONT}) format("woff2"); }}</style>'

_CSS = """
<style>
.stApp { --ink: #f3f1ec; --mid: #a19fab; --field: #1b1a22; --paper: #0b0b10; --accent: #57c7ff; --alert: #ffb3a8; }
.stApp, .stApp p, .stApp label, .stApp button, .stApp input, .stApp h1, .stApp h2, .stApp h3, .stApp li {
    font-family: "Hiragino Kaku Gothic ProN", "Hiragino Sans", "Yu Gothic Medium", "Yu Gothic", "Noto Sans JP", "Noto Sans CJK JP", Meiryo, sans-serif;
}
.stApp [data-testid="stHeader"] { background: transparent; }
.stApp .block-container { max-width: 1440px; padding: 3.5rem 40px 40px; }
.stApp .st-key-head [data-testid="stMarkdownContainer"] { margin: 0; }
.stApp .app-title { font: 800 28px/1.2 "Disc Num", "Helvetica Neue", Arial, sans-serif; letter-spacing: -.02em; color: var(--ink); white-space: nowrap; }
/* 機能の切り替え。選択中は下に点を付ける */
.stApp .st-key-app_mode button { position: relative; min-height: 44px; padding: 0 14px; border: 0; background: none !important; color: var(--mid) !important; }
.stApp .st-key-app_mode button p { font-size: 16px; font-weight: 500; white-space: nowrap; }
.stApp .st-key-app_mode button:hover { color: var(--ink) !important; }
.stApp .st-key-app_mode button:is([aria-checked="true"], [kind$="Active"]) { color: var(--ink) !important; }
.stApp .st-key-app_mode button:is([aria-checked="true"], [kind$="Active"]) p { font-weight: 700; }
.stApp .st-key-app_mode button:is([aria-checked="true"], [kind$="Active"])::after {
    content: ""; position: absolute; left: 50%; bottom: 2px; width: 6px; height: 6px; margin-left: -3px; border-radius: 50%; background: var(--ink);
}
.stApp .st-key-operator_name { width: 240px; }
.stApp .st-key-operator_name [data-testid="stTextInputRootElement"] { height: 46px; border: 1px solid transparent; border-radius: 23px; background: var(--field); }
.stApp .st-key-operator_name [data-testid="stTextInputRootElement"]:focus-within { border-color: var(--accent); }
.stApp .st-key-operator_name [data-baseweb="base-input"] { background: none; }
.stApp .st-key-operator_name input { padding: 0 22px; color: var(--ink); }
.stApp .st-key-operator_name input::placeholder { color: var(--mid); -webkit-text-fill-color: var(--mid); opacity: 1; }

.stApp button:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
@media (max-width: 640px) {
    .stApp .block-container { padding: 3.5rem 18px 32px; }
    .stApp .app-title { font-size: 24px; }
    .stApp .st-key-operator_name { flex: 1 0 100% !important; width: 100% !important; }
}

</style>
"""


def apply_theme() -> None:
    st.markdown(_FONT_CSS + _CSS, unsafe_allow_html=True)


def mark_operator_missing() -> None:
    """担当者名の入力欄に、未入力の印(枠線)を付ける。"""
    st.markdown('<style>.stApp .st-key-operator_name [data-testid="stTextInputRootElement"] { border-color: var(--alert); }</style>', unsafe_allow_html=True)
