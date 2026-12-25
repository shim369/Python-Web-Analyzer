from web_analyzer.core.snapshot_service import Snapshot
from web_analyzer.models import SiteAssessment
from web_analyzer.ui.film import build_films, build_shown, choose_shown, leading_int
from web_analyzer.ui.theme import MAX_CELLS, cell_classes


def _item(item_id: str, result: str = "", **kwargs: str) -> SiteAssessment:
    return SiteAssessment(id=item_id, job_id="j", domain_name=f"{item_id}.example", evaluation_result=result, **kwargs)  # type: ignore[arg-type]


def test_leading_int() -> None:
    assert [leading_int(v) for v in (12, "36以上", "要確認", None)] == [12, 36, 0, 0]


def test_choose_shown_moves_to_unseen_done_site() -> None:
    items = [_item("a", "×"), _item("b", "要確認"), _item("c")]
    assert choose_shown(items, None, set(), False) == "b"
    # スキャンを見せている途中は移らない
    assert choose_shown(items, "b", {"b"}, False) == "b"
    assert choose_shown(items, "b", {"b"}, True) == "a"
    # 新しく終わったサイトが無ければ、そのまま
    assert choose_shown(items, "a", {"a", "b"}, True) == "a"
    assert choose_shown([_item("c")], None, set(), True) is None


def test_build_shown_only_frames_reasons_of_the_site() -> None:
    item = _item("a", "×", rejection_reason="ページ数が多いため\nログイン・マイページ機能があるため")
    item.total_pages = "36以上"  # type: ignore[assignment]
    item.max_depth = 4
    snapshot = Snapshot(state="ready", image=b"x", hits=[{"reason": "ログイン"}, {"reason": "動画"}])
    shown = build_shown(item, snapshot)
    assert shown["hits"] == [{"reason": "ログイン"}]
    assert shown["reasons"] == ["ページ数が多いため", "ログイン・マイページ機能があるため"]
    assert (shown["pages"], shown["pagesOver"], shown["depth"], shown["deep"]) == (36, True, "4", True)
    assert shown["image"].startswith("data:image/jpeg;base64,")


def test_build_films_states() -> None:
    films = build_films([_item("a", "×"), _item("b"), _item("c")], {"b"}, {"a": b"t"})
    assert [f["state"] for f in films] == ["done", "active", "wait"]
    assert films[0]["thumb"] and not films[1]["thumb"]


def test_cell_classes() -> None:
    assert cell_classes(0, 0, True) == []
    assert cell_classes(2, 4, True, parallel=1) == ["on", "on", "now", ""]
    assert cell_classes(4, 4, False) == ["on"] * 4
    assert len(cell_classes(50, 500, True)) == MAX_CELLS
