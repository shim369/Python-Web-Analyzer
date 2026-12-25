"""透視画面(スキャンのアニメーション)と、そこに渡すデータの組み立て。"""

from __future__ import annotations

import base64
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

import streamlit as st

from web_analyzer.core.snapshot_service import Snapshot
from web_analyzer.models import SiteAssessment

_ASSETS = Path(__file__).parent / "assets"

# スキャンから判定のスタンプまで見せてから、次のサイトへ移るまでの秒数
DWELL_SECONDS = 9.0


def _component() -> Callable[..., Any]:
    return st.components.v2.component(
        "web_analyzer_film",
        html=(_ASSETS / "film.html").read_text(encoding="utf-8"),
        css=(_ASSETS / "film.css").read_text(encoding="utf-8"),
        js=(_ASSETS / "film.js").read_text(encoding="utf-8"),
    )


def data_url(image: bytes) -> str:
    return f"data:image/jpeg;base64,{base64.b64encode(image).decode()}" if image else ""


def leading_int(value: int | str | None) -> int:
    """「36以上」のような下限値表記も含めて、先頭の数値を返す。数値が無ければ0。"""
    m = re.match(r"\d+", str(value if value is not None else ""))
    return int(m.group()) if m else 0


def choose_shown(assessments: Sequence[SiteAssessment], current_id: str | None, seen: Collection[str], can_move: bool) -> str | None:
    """自動表示で次に大きく映すサイトのIDを返す。

    調査が終わったサイトのうち、まだ映していない一番新しい行へ移る。
    映している途中(can_move=False)や、新しい完了が無い間は今のサイトのままにする。
    """
    if current_id is not None and not can_move:
        return current_id
    for item in reversed(assessments):
        if item.evaluation_result and item.id not in seen:
            return item.id
    return current_id


def build_shown(item: SiteAssessment, snapshot: Snapshot) -> dict[str, Any]:
    """大きく映すサイト1件分の表示データ。"""
    reasons = [line.strip() for line in item.rejection_reason.splitlines() if line.strip()]
    return {
        "id": item.id,
        "domain": item.domain_name,
        "result": item.evaluation_result,
        "reasons": reasons,
        "note": item.remarks,
        "pages": leading_int(item.total_pages),
        "pagesOver": "以上" in str(item.total_pages or ""),
        "depth": str(item.max_depth or "―"),
        "deep": leading_int(item.max_depth) >= 3,
        "ssl": item.has_ssl or "―",
        "cms": item.cms_name or "なし",
        "state": snapshot.state,
        "image": data_url(snapshot.image),
        "boxes": snapshot.boxes,
        "hits": [h for h in snapshot.hits if any(h["reason"] in reason for reason in reasons)],
    }


def build_films(assessments: Sequence[SiteAssessment], active: Collection[str], thumbs: Mapping[str, bytes]) -> list[dict[str, Any]]:
    """下に並べるフィルム一覧の表示データ。"""
    return [
        {
            "id": a.id,
            "domain": a.domain_name,
            "state": "done" if a.evaluation_result else "active" if a.id in active else "wait",
            "result": a.evaluation_result,
            "thumb": data_url(thumbs.get(a.id, b"")),
        }
        for a in assessments
    ]


def film_view(data: dict[str, Any], key: str) -> str | None:
    """透視画面を表示する。フィルムが押されたら、そのサイトのID("auto"は自動表示)を返す。"""
    result = _component()(key=key, data=data, on_pick_change=lambda: None)
    picked = result.pick
    return str(picked) if picked else None
