import io
import time

from PIL import Image

from web_analyzer.core.evaluator import RenewalEvaluator
from web_analyzer.core.snapshot_service import HIT_RULES, THUMB_WIDTH, Snapshot, SnapshotService, candidate_urls, make_thumb


def _wait(service: SnapshotService, item_id: str, domain: str = "a.example") -> Snapshot:
    for _ in range(200):
        snapshot = service.request(item_id, domain)
        if snapshot.state != "capturing":
            return snapshot
        time.sleep(0.01)
    raise AssertionError("撮影が終わりませんでした")


def test_candidate_urls_tries_https_then_http() -> None:
    assert candidate_urls(" a.example ") == ["https://a.example/", "http://a.example/"]
    assert candidate_urls("http://a.example/x") == ["http://a.example/x"]
    assert candidate_urls("") == []


def test_make_thumb_shrinks_image() -> None:
    buf = io.BytesIO()
    Image.new("RGB", (1280, 896), "white").save(buf, "JPEG")
    with Image.open(io.BytesIO(make_thumb(buf.getvalue()))) as img:
        assert img.width == THUMB_WIDTH


def test_request_captures_once_and_keeps_result() -> None:
    calls: list[str] = []

    def capture(domain: str) -> Snapshot:
        calls.append(domain)
        return Snapshot(state="ready", image=b"x", thumb=b"t")

    service = SnapshotService(capture=capture)
    assert _wait(service, "1").state == "ready"
    assert _wait(service, "1").image == b"x"
    assert calls == ["a.example"]
    assert service.thumbs() == {"1": b"t"}


def test_capture_error_becomes_failed() -> None:
    def capture(domain: str) -> Snapshot:
        raise RuntimeError("起動できない")

    assert _wait(SnapshotService(capture=capture), "1").state == "failed"


def test_old_snapshots_are_dropped() -> None:
    service = SnapshotService(capture=lambda _: Snapshot(state="ready", thumb=b"t"))
    service.MAX_KEEP = 2  # type: ignore[misc]
    for i in range(4):
        _wait(service, str(i))
    assert set(service.thumbs()) == {"2", "3"}


def test_hit_rules_match_evaluator_reasons() -> None:
    """枠の対応表の語が、evaluatorが実際に出す判定理由とずれていないこと。"""
    html = (
        "<body><video></video><div class='language-list'></div><div class='g-recaptcha'></div><div class='calendar'></div><input type='search'>"
        "<details></details><div role='tablist'></div><div class='modal'></div><a data-lightbox='x'></a><div class='floating'></div></body>"
    )
    _, reason = RenewalEvaluator().evaluate(total_pages=1, max_depth=1, has_login=True, has_attachment=True, has_basic_auth=False, has_multilang=True, html_src=html, page_threshold=10)
    for word, *_ in HIT_RULES:
        assert word in reason, word
