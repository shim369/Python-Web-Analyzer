"""サイト調査の画面(円と数字)と、そこに渡す集計の組み立て。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from web_analyzer.models import SiteAssessment
from web_analyzer.ui.parts import UploadedExcel, component, parse_upload


@dataclass(frozen=True)
class Criterion:
    """判定項目1つ分。reason は RenewalEvaluator が「不可の理由」に書く文言と一致させる。"""

    name: str  # 円の横に出す短い名前
    full: str  # 判定基準の一覧に出す名前
    reason: str


# 円の外側から順に並べる
CRITERIA: list[tuple[str, list[Criterion]]] = [
    (
        "基本構成",
        [
            Criterion("11ページ以上", "11ページ以上のサイト", "ページ数が多いため"),
            Criterion("3階層以上", "サイト構成が3階層以上", "サイト構成が3階層以上のため"),
            Criterion("ログイン", "ログイン / マイページ", "ログイン・マイページ機能があるため"),
            Criterion("ベーシック認証", "ベーシック認証", "ベーシック認証がかかっているページがあるため"),
            Criterion("多言語対応", "多言語対応", "多言語対応（言語切り替え機能）があるため"),
        ],
    ),
    (
        "問い合わせフォーム",
        [
            Criterion("画像認証", "画像認証（Captcha）", "お問い合わせフォームで画像認証（Captcha）を使用しているため"),
            Criterion("添付機能", "フォームに添付機能", "お問い合わせフォームに添付機能があるため"),
        ],
    ),
    (
        "専用機能",
        [
            Criterion("カレンダー", "カレンダー", "カレンダー機能が実装されているため"),
            Criterion("サイト内検索", "サイト内検索・絞り込み検索", "サイト内検索・絞り込み検索機能があるため"),
            Criterion("チャットボット", "チャットボット導入", "チャットボットが導入されているため"),
        ],
    ),
    (
        "UI上の演出",
        [
            Criterion("動画", "動画（videoタグ / YouTube・Vimeo埋め込み）", "動画（videoタグやYouTube/Vimeo埋め込み）が使用されているため"),
            Criterion("フローティング", "フローティング機能", "フローティングボタン（画面追従ボタン）があるため"),
            Criterion("アコーディオン", "アコーディオン", "アコーディオンが使用されているため"),
            Criterion("タブ切り替え", "タブ切り替え", "タブ切り替えが使用されているため"),
            Criterion("モーダル", "モーダルウィンドウ", "モーダルウィンドウが使用されているため"),
            Criterion("画像ギャラリー", "画像ギャラリー", "ギャラリーコンテンツ（Lightbox等）が導入されているため"),
            Criterion("アニメーション", "アニメーション", "スクロールアニメーション（GSAP等）が使用されているため"),
        ],
    ),
]


@dataclass(frozen=True)
class DiscEvent:
    """画面で行われた操作。何も無ければすべて初期値のまま。"""

    file: UploadedExcel | None = None
    start: bool = False
    reset: bool = False  # "clear" は結果オブジェクト(辞書)のメソッド名と重なるため使えない


def summarize(assessments: Sequence[SiteAssessment]) -> dict[str, Any]:
    """各サイトの「不可の理由」から、項目ごと・分類ごとの該当サイト数を数える。"""
    done = [a for a in assessments if a.evaluation_result]
    reasons = [{line.strip() for line in a.rejection_reason.splitlines()} for a in done]
    return {
        "total": len(assessments),
        "done": len(done),
        "ng": sum(1 for a in done if a.evaluation_result == "×"),
        "counts": [sum(1 for r in reasons if c.reason in r) for _, items in CRITERIA for c in items],
        "groups": [sum(1 for r in reasons if any(c.reason in r for c in items)) for _, items in CRITERIA],
    }


def disc_view(data: dict[str, Any], key: str) -> DiscEvent:
    """円の画面を表示し、行われた操作を返す。data の mode は idle / live / done / stopped。"""
    criteria = [{"name": name, "items": [{"name": c.name, "full": c.full} for c in items]} for name, items in CRITERIA]
    result = component("disc", css=["disc.css"], js=["common.js", "disc.js"])(
        key=key,
        data={"criteria": criteria, **data},
        on_file_change=lambda: None,
        on_start_change=lambda: None,
        on_reset_change=lambda: None,
    )
    return DiscEvent(file=parse_upload(result.file), start=bool(result.start), reset=bool(result.reset))
