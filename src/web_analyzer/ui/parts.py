"""サイト調査とAI補完の画面で共通の部品。"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import streamlit as st

_ASSETS = Path(__file__).parent / "assets"


@dataclass(frozen=True)
class UploadedExcel:
    name: str
    body: bytes


def file_payload(path: Path) -> dict[str, str]:
    """画面のダウンロードボタンに渡すファイル。"""
    return {"name": path.name, "body": base64.b64encode(path.read_bytes()).decode()}


def parse_upload(value: Any) -> UploadedExcel | None:
    """画面から届いたファイル({name, body: base64})を取り出す。壊れていればNone。"""
    if not value:
        return None
    try:
        return UploadedExcel(name=str(value["name"]), body=base64.b64decode(value["body"], validate=True))
    except (KeyError, TypeError, binascii.Error):
        return None


def component(name: str, css: list[str], js: list[str]) -> Callable[..., Any]:
    """assets の {name}.html と、順につなげたCSS・JSから画面の部品を作る。"""

    def read(files: list[str]) -> str:
        return "\n".join((_ASSETS / f).read_text(encoding="utf-8") for f in files)

    return st.components.v2.component(f"web_analyzer_{name}", html=read([f"{name}.html"]), css=read(css), js=read(js))
