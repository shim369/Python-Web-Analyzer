"""調査結果のAI補完の画面と、そこに渡すデータの組み立て。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

from web_analyzer.core.description_enricher import DescriptionEnricher, EnrichmentResult, TargetCounts
from web_analyzer.ui.parts import UploadedExcel, component, parse_upload


@dataclass(frozen=True)
class EnrichOptions:
    """補完する列の選択。項目名は DescriptionEnricher.start_background_job() の引数と同じ。"""

    fill_purpose: bool = True
    fill_structure: bool = True
    recount_pages: bool = True
    fill_contact: bool = True
    force_all: bool = False

    @classmethod
    def parse(cls, value: Any) -> EnrichOptions | None:
        """画面から届いた選択を取り出す。届いていなければNone。"""
        if not isinstance(value, Mapping):
            return None
        return cls(**{name: bool(value.get(name, default)) for name, default in asdict(cls()).items()})

    @property
    def any_column(self) -> bool:
        return self.fill_purpose or self.fill_structure or self.recount_pages or self.fill_contact


@dataclass(frozen=True)
class EnrichRequest:
    """選んだファイルと補完の内容。実行中の輪を描くため、ジョブと一緒に覚えておく。"""

    file_name: str
    counts: TargetCounts
    options: EnrichOptions = EnrichOptions()

    def payload(self) -> dict[str, Any]:
        return {"file": self.file_name, "counts": asdict(self.counts), "options": asdict(self.options)}


@dataclass(frozen=True)
class EnrichEvent:
    """画面で行われた操作。何も無ければすべて初期値のまま。"""

    file: UploadedExcel | None = None
    options: EnrichOptions | None = None
    start: EnrichOptions | None = None
    reset: bool = False


# 画面下の「補完の条件」
CONDITIONS = [
    ("用途（K列）", f"K列が空欄、{DescriptionEnricher.MIN_DESCRIPTION_CHARS}文字未満、または社名やキーワードを区切り記号で並べただけの行を要約します。"),
    ("構成（H列）", f"H列が空欄、{DescriptionEnricher.MIN_STRUCTURE_ITEMS}項目未満、または電話番号・メールアドレス・外部リンク・コピーライト表記が混ざった行を補完します。"),
    ("ページ数（I列）", "I列が「〇〇以上」（100未満）で、時間切れで確定しなかった行を巡回し直します。1件あたり最大10分ほどかかります。Geminiは使いません。"),
    ("問合せ項目（L列）", "L列が空欄、またはセルがグレーの「問い合わせフォームなし」の行を、フォームのページまで辿って補完します。"),
    ("全行をやり直す", "チェックした用途と構成を、全行補完し直します。ページ数と問合せ項目の対象は変わりません。「すでにリニューアル済のため」の行は補完しません。"),
]


def result_payload(result: EnrichmentResult) -> dict[str, int]:
    return {
        "total_rows": result.total_rows,
        "target_rows": result.target_rows,
        "summarized": result.summarized,
        "structure_target_rows": result.structure_target_rows,
        "structure_filled": result.structure_filled,
        "pages_target_rows": result.pages_target_rows,
        "pages_confirmed": result.pages_confirmed,
        "judgement_updated": result.judgement_updated,
        "contact_target_rows": result.contact_target_rows,
        "contact_filled": result.contact_filled,
        "rate_limited": len(result.rate_limited_domains),
    }


def enrich_view(data: dict[str, Any], key: str) -> EnrichEvent:
    """AI補完の画面を表示し、行われた操作を返す。data の mode は nokey / idle / ready / live / done / failed / interrupted。"""
    result = component("enrich", css=["disc.css", "enrich.css"], js=["common.js", "enrich.js"])(
        key=key,
        data={"conditions": CONDITIONS, **data},
        on_file_change=lambda: None,
        on_options_change=lambda: None,
        on_start_change=lambda: None,
        on_reset_change=lambda: None,
    )
    return EnrichEvent(
        file=parse_upload(result.file),
        options=EnrichOptions.parse(result.options),
        start=EnrichOptions.parse(result.start),
        reset=bool(result.reset),
    )
