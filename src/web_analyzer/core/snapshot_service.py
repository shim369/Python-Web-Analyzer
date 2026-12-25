"""透視画面に映すトップページを撮影するサービス。

調査本体(SiteScraperService)とは独立しており、撮影に失敗しても調査結果には影響しない。
調査の速度を落とさないよう、全サイトではなく「画面に大きく映すサイト」だけを、
専用スレッド1本で順番に撮影する。
"""

from __future__ import annotations

import io
import logging
import threading
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from PIL import Image

logger = logging.getLogger(__name__)

VIEW_WIDTH = 1280
VIEW_HEIGHT = 896
THUMB_WIDTH = 200

# (判定理由に含まれる語, 枠に付ける名前, 要素を探すCSSセレクタ, 表示テキストの正規表現)
# 判定そのものはRenewalEvaluatorが行う。ここは「×の理由になった機能が画面のどこにあるか」を
# 示すためだけに使うので、見つからなければ枠を出さない。
HIT_RULES: tuple[tuple[str, str, str, str], ...] = (
    ("動画", "動画", "video,iframe[src*='youtube.com/embed'],iframe[src*='youtu.be'],iframe[src*='vimeo.com']", ""),
    ("ログイン", "ログイン", "a,button", r"ログイン|マイページ|log\s?in|sign\s?in"),
    ("多言語", "多言語切り替え", "[class*='language' i],[class*='lang-' i],[id*='language' i],.lang", ""),
    ("多言語", "多言語切り替え", "a,button", r"^(en|english|中文|简体中文|繁體中文|한국어|jp|日本語)$"),
    ("添付機能", "添付", "input[type='file']", ""),
    ("画像認証", "画像認証", ".g-recaptcha,.h-captcha,img[src*='captcha' i]", ""),
    ("カレンダー", "カレンダー", ".wp-calendar,.xo-event-calendar,iframe[src*='calendar.google' i],[class*='calendar' i]", ""),
    ("サイト内検索", "検索", "input[type='search'],form[role='search']", ""),
    ("アコーディオン", "アコーディオン", "details,[data-bs-toggle='collapse'],[class*='accordion' i]", ""),
    ("タブ切り替え", "タブ", "[role='tablist'],[data-bs-toggle='tab'],.tabs,.tab-content", ""),
    ("モーダル", "モーダル", "[data-bs-toggle='modal'],[role='dialog'][aria-modal='true' i],.modal", ""),
    ("ギャラリー", "ギャラリー", "[data-lightbox],[data-fancybox],[class*='lightbox' i],[class*='fancybox' i]", ""),
    ("フローティング", "フローティング", ":fixed", ""),
)

# 表示範囲内にある要素の位置を、画面に対する割合(%)で返す
_COLLECT_JS = """
(rules) => {
  const W = innerWidth, H = innerHeight;
  const rect = (el) => {
    const s = getComputedStyle(el);
    if (s.visibility === 'hidden' || s.display === 'none' || Number(s.opacity) === 0) return null;
    const r = el.getBoundingClientRect();
    const x = Math.max(0, r.left), y = Math.max(0, r.top), w = Math.min(W, r.right) - x, h = Math.min(H, r.bottom) - y;
    if (w < 14 || h < 10) return null;
    return { x: x / W * 100, y: y / H * 100, w: w / W * 100, h: h / H * 100 };
  };
  const boxes = [];
  const add = (selector, kind, limit) => {
    let n = 0;
    for (const el of document.querySelectorAll(selector)) {
      if (n >= limit) break;
      const r = rect(el);
      if (r) { boxes.push({ kind, ...r }); n++; }
    }
  };
  add('header', 'header', 1);
  add('nav', 'nav', 2);
  add('main', 'main', 1);
  add('footer', 'footer', 1);
  add('form', 'form', 2);
  add('h1,h2,h3', 'text', 12);
  add('p', 'text', 14);
  add('img,picture,canvas', 'image', 16);
  add('nav a,header a,button', 'link', 20);

  const fixed = () => [...document.body.querySelectorAll('*')].filter((el) => {
    if (getComputedStyle(el).position !== 'fixed') return false;
    if (el.closest('header,nav') || el.querySelector('header,nav')) return false;
    if (!(el.matches('a,button') || el.querySelector('a,button'))) return false;
    return el.getBoundingClientRect().width < W * 0.6;
  });
  const hits = [];
  for (const [reason, label, selector, pattern] of rules) {
    if (hits.some((h) => h.reason === reason)) continue;
    const re = pattern ? new RegExp(pattern, 'i') : null;
    const found = selector === ':fixed' ? fixed() : [...document.querySelectorAll(selector)];
    for (const el of found) {
      if (re && !re.test((el.textContent || '').trim())) continue;
      const r = rect(el);
      if (r) { hits.push({ reason, label, ...r }); break; }
    }
  }
  return { boxes, hits };
}
"""


@dataclass(frozen=True)
class Snapshot:
    """1サイト分の撮影結果。位置はすべて画面に対する割合(%)。"""

    state: str = "capturing"  # capturing, ready, failed
    image: bytes = b""
    thumb: bytes = b""
    boxes: list[dict[str, Any]] = field(default_factory=list)
    hits: list[dict[str, Any]] = field(default_factory=list)


def candidate_urls(domain: str) -> list[str]:
    """ドメイン名(またはURL)から、撮影を試すURLを順に返す。"""
    domain = domain.strip()
    if domain.startswith(("http://", "https://")):
        return [domain]
    return [f"https://{domain}/", f"http://{domain}/"] if domain else []


def make_thumb(image: bytes) -> bytes:
    with Image.open(io.BytesIO(image)) as img:
        small = img.convert("RGB")
        small.thumbnail((THUMB_WIDTH, THUMB_WIDTH))
        out = io.BytesIO()
        small.save(out, "JPEG", quality=70)
        return out.getvalue()


def capture_top_page(domain: str) -> Snapshot:
    """トップページの最初の1画面を撮影する。開けなければ state="failed" を返す。"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        logger.warning("Playwright未インストールのため、トップページの撮影をスキップします: %s", domain)
        return Snapshot(state="failed")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(
                viewport={"width": VIEW_WIDTH, "height": VIEW_HEIGHT},
                extra_http_headers={"Accept-Language": "ja,en-US;q=0.9,en;q=0.8"},
                ignore_https_errors=True,
            )
            for url in candidate_urls(domain):
                # 失敗したページはChromeのエラー画面への遷移が残り、続けて開くURLの読み込みを
                # 中断させてしまうため、URLごとに新しいページを使う
                page = context.new_page()
                try:
                    response = page.goto(url, timeout=12_000, wait_until="domcontentloaded")
                except Exception as e:
                    logger.debug("撮影用のアクセスに失敗しました(%s): %s", url, e)
                    continue
                if response is not None and response.status >= 400:
                    continue
                # 画像やWebフォントの表示を少し待つ
                page.wait_for_timeout(1500)
                found = page.evaluate(_COLLECT_JS, [list(rule) for rule in HIT_RULES])
                image = page.screenshot(type="jpeg", quality=72, timeout=10_000)
                return Snapshot(state="ready", image=image, thumb=make_thumb(image), boxes=found["boxes"], hits=found["hits"])
        finally:
            browser.close()
    return Snapshot(state="failed")


class SnapshotService:
    """撮影の依頼を受け、結果を直近の件数分だけメモリに保持する。"""

    MAX_KEEP = 60

    def __init__(self, capture: Callable[[str], Snapshot] = capture_top_page) -> None:
        self._capture = capture
        self._items: OrderedDict[str, Snapshot] = OrderedDict()
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Snapshot")

    def request(self, item_id: str, domain: str) -> Snapshot:
        """撮影済みならその結果を、まだなら撮影を依頼して「撮影中」を返す。"""
        with self._lock:
            snapshot = self._items.get(item_id)
            if snapshot is not None:
                self._items.move_to_end(item_id)
                return snapshot
            snapshot = Snapshot()
            self._items[item_id] = snapshot
        self._executor.submit(self._run, item_id, domain)
        return snapshot

    def thumbs(self, limit: int = 24) -> dict[str, bytes]:
        """直近に使った撮影結果の縮小画像を、最大limit件返す。"""
        with self._lock:
            recent = [(key, s.thumb) for key, s in reversed(self._items.items()) if s.thumb]
        return dict(recent[:limit])

    def _run(self, item_id: str, domain: str) -> None:
        try:
            snapshot = self._capture(domain)
        except Exception as e:
            logger.warning("トップページの撮影に失敗しました(%s): %s", domain, e)
            snapshot = Snapshot(state="failed")
        with self._lock:
            self._items[item_id] = snapshot
            while len(self._items) > self.MAX_KEEP:
                oldest = next((key for key, s in self._items.items() if s.state != "capturing"), None)
                if oldest is None:
                    break
                del self._items[oldest]
