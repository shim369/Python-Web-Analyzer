import base64
import inspect
import re
from dataclasses import asdict
from pathlib import Path

from web_analyzer.core import evaluator
from web_analyzer.core.description_enricher import DescriptionEnricher
from web_analyzer.models import SiteAssessment
from web_analyzer.ui.disc import CRITERIA, summarize
from web_analyzer.ui.enrich import EnrichOptions
from web_analyzer.ui.parts import UploadedExcel, parse_upload


def _item(item_id: str, result: str = "", reason: str = "") -> SiteAssessment:
    return SiteAssessment(id=item_id, job_id="j", domain_name=f"{item_id}.example", evaluation_result=result, rejection_reason=reason)


def test_criteria_match_reasons_written_by_evaluator() -> None:
    """判定側の文言が変わると円の件数が0のままになるため、過不足なく一致することを確かめる。"""
    source = Path(evaluator.__file__).read_text(encoding="utf-8")
    written = set(re.findall(r'reasons\.append\("(.+?)"\)', source))
    assert {c.reason for _, items in CRITERIA for c in items} == written


def test_summarize_counts_items_and_groups() -> None:
    items = [
        _item("a", "×", "ページ数が多いため\nログイン・マイページ機能があるため"),
        _item("b", "×", "ページ数が多いため\nタブ切り替えが使用されているため"),
        _item("c", "×", "すでにリニューアル済のため"),
        _item("d", "要確認", "サイト階層が深すぎるため、別途サイトエクスプローラー等での確認をお願いします。"),
        _item("e"),
    ]
    data = summarize(items)
    assert (data["total"], data["done"], data["ng"]) == (5, 4, 3)
    counts = dict(zip([c.name for _, group in CRITERIA for c in group], data["counts"], strict=True))
    assert {name: n for name, n in counts.items() if n} == {"11ページ以上": 2, "ログイン": 1, "タブ切り替え": 1}
    # 同じ分類で2項目に該当しても1サイトと数える
    assert data["groups"] == [2, 0, 0, 1]


def test_parse_upload() -> None:
    assert parse_upload({"name": "a.xlsx", "body": base64.b64encode(b"x").decode()}) == UploadedExcel("a.xlsx", b"x")
    assert parse_upload(None) is None
    assert parse_upload({"name": "a.xlsx", "body": "%%%"}) is None


def test_enrich_options_parse() -> None:
    assert EnrichOptions.parse(None) is None
    options = EnrichOptions.parse({"fill_purpose": False, "fill_structure": False, "recount_pages": False, "fill_contact": False, "force_all": True})
    assert options is not None and options.force_all and not options.any_column
    # 開始処理の引数名とずれると、補完を開始できなくなる
    assert set(asdict(EnrichOptions())) <= set(inspect.signature(DescriptionEnricher.start_background_job).parameters)
