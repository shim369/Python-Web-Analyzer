import logging
import os
import time
from datetime import datetime
from pathlib import Path

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from web_analyzer.core.description_enricher import DescriptionEnricher, TargetCounts
from web_analyzer.core.excel_service import ExcelService
from web_analyzer.core.job_repository import JobRepository
from web_analyzer.core.scraper_service import SiteScraperService
from web_analyzer.core.site_summarizer import SiteSummarizer
from web_analyzer.core.snapshot_service import SnapshotService
from web_analyzer.models import ScrapingJob, SiteAssessment
from web_analyzer.ui.film import DWELL_SECONDS, build_films, build_shown, choose_shown, film_view
from web_analyzer.ui.theme import apply_theme, render_cells, render_figures, render_lead
from web_analyzer.utils.logger import setup_logger

# プロジェクトルートからの相対パスを指定
ICON_PATH = os.path.join("docs", "images", "cursor_icon.ico")

# 1. ページ設定を最初に行う
# favicon引数にアイコンファイルのパスを渡します
st.set_page_config(
    page_title="Web Site Analyzer",  # ブラウザのタブに表示されるタイトル
    page_icon=ICON_PATH,  # ここでアイコンを指定
    layout="wide",
    initial_sidebar_state="collapsed",
)

logger = logging.getLogger(__name__)


@st.cache_resource(show_spinner=False)
def get_scraper_service() -> SiteScraperService:
    """SiteScraperServiceをプロセス全体で1つだけ生成し、全セッションで共有する。

    以前は st.session_state に格納していたため、ブラウザが完全にリロード
    されて新しいセッションが作られるたびに、ジョブの進捗・結果が入った
    インメモリキャッシュごと失われていた。st.cache_resource はサーバー
    プロセスが生きている限り同じインスタンスを使い回すため、リロードされても
    (サーバー自体は落ちていない限り)ジョブの状態を保持できる。

    また、ここでアプリ起動時に一度だけ、前回 Ctrl+C 等で中断されたまま
    'processing' で残っているジョブを検出し、'interrupted' 状態に修正する。
    """
    repository = JobRepository()
    interrupted_job_ids = repository.reconcile_interrupted_jobs()
    if interrupted_job_ids:
        logger.warning(f"前回異常終了した中断ジョブを検知しました: {interrupted_job_ids}")
    return SiteScraperService(repository=repository)


@st.cache_resource(show_spinner=False)
def get_snapshot_service() -> SnapshotService:
    """透視画面用の撮影サービス。撮影済みの画像を全セッションで共有する。"""
    return SnapshotService()


def resolve_gemini_api_key() -> str:
    """GeminiのAPIキーを .streamlit/secrets.toml → 環境変数 の順に探す。

    Windowsの setx で設定した環境変数は、設定より前から開いていたターミナル
    (VS Codeの内蔵ターミナルはVS Code自体を再起動するまで)から起動したアプリには
    反映されない。起動方法に左右されずに設定できるよう、secrets.toml も見る。
    """
    try:
        key = str(st.secrets.get("GEMINI_API_KEY", ""))
    except FileNotFoundError:  # secrets.toml が無い場合(StreamlitSecretNotFoundError)
        key = ""
    return (key or os.environ.get("GEMINI_API_KEY", "")).strip()


@st.cache_resource(show_spinner=False)
def get_description_enricher(api_key: str) -> DescriptionEnricher:
    """AI補完(用途・構成・問合せ項目・ページ数)の処理とジョブ状態を、調査サービスと同様にプロセス全体で共有する。

    APIキーを引数に取ることで、キーを後から設定・変更した場合は
    キャッシュ済みの(キー無しの)インスタンスではなく新しいものが作られる。
    """
    return DescriptionEnricher(summarizer=SiteSummarizer(api_key=api_key))


MODE_SCRAPE = "サイト調査"
MODE_ENRICH = "調査結果のAI補完"

# 補完済みファイルの名前に付ける接尾辞。過去の名前("_用途補完")で出力したファイルに
# 再度かけた場合も「_AI補完_用途補完」のように重ならないよう、両方を取り除いてから付ける。
ENRICHED_SUFFIX = "_AI補完"
LEGACY_ENRICHED_SUFFIXES = ("_用途補完",)


def screen_slot(active: bool) -> DeltaGenerator:
    """切り替わる画面ごとの置き場所。使わない間は空にして、前の画面の部品を確実に消す。

    実行中は1.5秒ごとの st.rerun() でスクリプトが最後まで走りきらず、Streamlitが
    古い部品を片付けないため、同じ位置に別の画面を描くと前の画面が崩れて残る。
    """
    return st.container() if active else st.empty()


def render_enrichment_page() -> None:
    """完成した調査結果Excelに対して、K列「用途」・H列「構成」をGeminiで補完する画面。

    画面の構成(アップロード → 件数の確認 → 開始 → リアルタイム実行状況 → ダウンロード)は
    サイト調査の画面にそろえている。
    """
    enricher = get_description_enricher(resolve_gemini_api_key())

    render_lead(
        "調査結果のAI補完",
        "調査結果Excelの空欄や分かりにくい行を、サイトを取り直してGeminiで補完します。"
        "補完できたセルは淡い黄色、できなかったセルは淡いピンクになります。列ごとの対象と補完方法は、ファイルを選ぶと出るチェック項目の「?」で確認できます。",
    )

    if not enricher.summarizer.enabled:
        st.error(
            "GeminiのAPIキーが見つかりません。.streamlit/secrets.toml に GEMINI_API_KEY を記載するか、"
            "環境変数 GEMINI_API_KEY を設定してください（環境変数の場合は、設定後に開き直したターミナルからアプリを起動する必要があります）。"
        )
        return

    if "enrich_job_id" not in st.session_state:
        st.session_state.enrich_job_id = st.query_params.get("enrich_job_id")

    uploaded = st.file_uploader(
        "調査結果Excel（このツールで出力したファイル）を選択、またはドラッグ＆ドロップしてください",
        type=["xlsx"],
        key=f"enrich_uploader_{st.session_state.get('enrich_uploader_key', 0)}",
    )

    # サイト調査の画面と同様、ポーリングのrerunのたびにExcelを読み直さないよう、
    # 新しいファイルが選択されたときだけ件数を数える
    fingerprint = (uploaded.name, uploaded.size) if uploaded else None
    if uploaded and fingerprint != st.session_state.get("enrich_file_fingerprint"):
        st.session_state.enrich_file_fingerprint = fingerprint
        try:
            st.session_state.enrich_pending_counts = enricher.count_targets(uploaded)
        except Exception as e:
            st.session_state.enrich_pending_counts = None
            st.error(f"ファイルの読み込み中にエラーが発生しました: {e}")

    pending_counts: TargetCounts | None = st.session_state.get("enrich_pending_counts") if uploaded else None
    options_slot = screen_slot(bool(uploaded and pending_counts))
    if uploaded and pending_counts:
        with options_slot:
            c_col1, c_col2, c_col3, c_col4 = st.columns(4)
            with c_col1:
                fill_purpose = st.checkbox(
                    "用途（K列）を補完する",
                    value=True,
                    help=f"K列が空欄・{DescriptionEnricher.MIN_DESCRIPTION_CHARS}文字未満・社名やキーワードを区切り記号で並べただけの行を要約します。",
                )
            with c_col2:
                fill_structure = st.checkbox(
                    "構成（H列）を補完する",
                    value=True,
                    help=f"H列が空欄・{DescriptionEnricher.MIN_STRUCTURE_ITEMS}項目未満、または電話番号・メールアドレス・外部リンク(↗)・コピーライト表記が混ざった行を補完します。",
                )
            with c_col3:
                recount_pages = st.checkbox(
                    "ページ数（I列）を再計測する",
                    value=True,
                    help=(
                        "I列が「〇〇以上」（100未満）で、時間切れによりページ数が確定しなかった行を、時間予算を延ばして巡回し直します"
                        "（1件あたり最大10分ほどかかります。Geminiは使いません）。時間切れで「要確認」になっていた行は、調査結果（C・M・N列）も判定し直します。"
                        "「全行をやり直す」をオンにしても、確定済みのページ数は再計測しません。"
                    ),
                )
            with c_col4:
                fill_contact = st.checkbox(
                    "問合せ項目（L列）を補完する",
                    value=True,
                    help=(
                        "L列が「問い合わせフォームなし」でセルがグレー（フォームを取り損ねた疑いがある行）、または空欄の行について、"
                        "お問い合わせページの先のフォームページ・埋め込みフォームまで辿り、取れなければAIにページを読ませて項目を入れます。"
                        "フォームが無いと確認できた場合は「問い合わせフォームなし」（mailtoリンクがあれば「mailto」）と入れます。"
                        "グレーでない「問い合わせフォームなし」と、項目が取れている行は、「全行をやり直す」をオンにしても対象にしません。"
                    ),
                )
            force_all = st.checkbox(
                "全行をやり直す（文体・取り方をそろえたい場合）",
                value=False,
                help="オンの場合は、上でチェックした列を全行補完し直します。M列が「すでにリニューアル済のため」の行は、オン・オフにかかわらず補完しません（空欄のまま）。",
            )

            purpose_rows = pending_counts.eligible_rows if force_all else pending_counts.purpose_rows
            structure_rows = pending_counts.eligible_rows if force_all else pending_counts.structure_rows
            breakdown = []
            if fill_purpose:
                breakdown.append(f"用途の補完対象: {purpose_rows}件")
            if fill_structure:
                breakdown.append(f"構成の補完対象: {structure_rows}件")
            if recount_pages:
                breakdown.append(f"ページ数の再計測対象: {pending_counts.pages_rows}件")
            if fill_contact:
                breakdown.append(f"問合せ項目の補完対象: {pending_counts.contact_rows}件")
            st.success(f"ファイルを正常に読み込みました。 (対象ドメイン数: {pending_counts.total_rows}件" + "".join(f" / {b}" for b in breakdown) + ")")

            if not fill_purpose and not fill_structure and not recount_pages and not fill_contact:
                st.warning("補完する列を1つ以上チェックしてください。")
            elif st.button("AI補完を開始する", type="primary", use_container_width=True):
                # 同名ファイルを同時・連続で処理しても衝突しないよう、実行ごとに専用フォルダを切る
                work_dir = Path("temp") / f"enrich_{datetime.now().strftime('%Y%m%d%H%M%S_%f')}"
                work_dir.mkdir(parents=True, exist_ok=True)
                input_path = work_dir / "input.xlsx"
                input_path.write_bytes(uploaded.getbuffer())
                base_name = Path(uploaded.name).stem
                for suffix in (ENRICHED_SUFFIX, *LEGACY_ENRICHED_SUFFIXES):
                    base_name = base_name.removesuffix(suffix)
                output_path = work_dir / f"{base_name}{ENRICHED_SUFFIX}.xlsx"

                new_job = enricher.start_background_job(
                    input_path,
                    output_path,
                    force_all=force_all,
                    fill_purpose=fill_purpose,
                    fill_structure=fill_structure,
                    recount_pages=recount_pages,
                    fill_contact=fill_contact,
                )
                st.session_state.enrich_job_id = new_job.id
                st.query_params["enrich_job_id"] = new_job.id
                st.session_state.enrich_uploader_key = st.session_state.get("enrich_uploader_key", 0) + 1
                st.session_state.enrich_file_fingerprint = None
                st.session_state.enrich_pending_counts = None
                st.rerun()

    enrich_job_id = st.session_state.enrich_job_id
    if not enrich_job_id:
        return

    def clear_enrich_job() -> None:
        st.session_state.enrich_job_id = None
        if "enrich_job_id" in st.query_params:
            del st.query_params["enrich_job_id"]
        st.rerun()

    st.markdown("### リアルタイム実行状況")

    job = enricher.get_job(enrich_job_id)
    if job is None:
        # AI補完のジョブはメモリ上にしか持たないため、アプリを再起動すると消える
        st.warning("前回の処理はアプリの再起動（Ctrl+C等による停止を含む）により中断されました。お手数ですが、再度Excelをアップロードして最初からやり直してください。")
        if st.button("画面をクリア", key="clear_btn_enrich_interrupted", type="secondary"):
            clear_enrich_job()
        return

    percent = int(job.done / job.total * 100) if job.total else 0
    if job.status != "processing":
        percent = 100
    render_figures([("補完対象数", str(job.total), "件"), ("補完完了", str(job.done), "件"), ("進捗率", str(percent), "%")])
    render_cells(job.done if job.status == "processing" else job.total, job.total, running=job.status == "processing")

    if job.status == "processing":
        time.sleep(1.5)
        st.rerun()

    elif job.status == "completed" and job.result and job.result.output_path:
        result = job.result
        result_path: Path = job.result.output_path
        summary_parts = []
        if result.target_rows:
            summary_parts.append(f"用途: 対象 {result.target_rows}件 / 要約 {result.summarized}件")
        if result.structure_target_rows:
            summary_parts.append(f"構成: 対象 {result.structure_target_rows}件 / 補完 {result.structure_filled}件")
        if result.contact_target_rows:
            summary_parts.append(f"問合せ項目: 対象 {result.contact_target_rows}件 / 補完 {result.contact_filled}件")
        if result.pages_target_rows:
            summary_parts.append(f"ページ数: 対象 {result.pages_target_rows}件 / 確定 {result.pages_confirmed}件 / 判定の更新 {result.judgement_updated}件")
        st.success(f"AI補完が完了しました。（全 {result.total_rows}件中、" + "、".join(summary_parts or ["補完対象なし"]) + "）")

        if result.rate_limited_domains:
            st.error(
                f"Geminiの利用上限に達したため、{len(result.rate_limited_domains)}件は用途・構成・問合せ項目をAIで判定していません。"
                "用途は元の値のまま（ピンク）です。構成は、ルールで取れたメニューがあればそれを入れています（AIでは未確認）。"
                "問合せ項目は、ルールで取れた場合のみ入れています（取れなければ空欄のままピンク）。"
                "時間をおいて（1日の上限の場合は翌日以降に）、出力したファイルにもう一度かけてください。"
            )
            with st.expander("Geminiの利用上限で判定できなかったサイト"):
                st.write("\n".join(f"- {d}" for d in result.rate_limited_domains))

        failures = [
            ("用途", result.failed_domains, "サイトに接続できない、またはGeminiの利用上限に達した可能性があります"),
            ("構成", result.structure_failed_domains, "メニューがJavaScriptで描画される、またはグローバルナビらしいメニューが見つからなかった可能性があります"),
            ("問合せ項目", result.contact_failed_domains, "お問い合わせページへのリンクが見つからない、またはフォームをAIでも判定できなかった可能性があります"),
        ]
        for label, domains, reason in failures:
            if not domains:
                continue
            st.warning(f"{label}は{len(domains)}件を補完できなかったため、元の値のまま（セルはピンク色）です（{reason}）。出力したファイルにもう一度かけると、残りの行だけが対象になります。")
            with st.expander(f"{label}を補完できなかったサイト"):
                st.write("\n".join(f"- {d}" for d in domains))
        if result.pages_unconfirmed_domains:
            st.warning(
                f"ページ数は{len(result.pages_unconfirmed_domains)}件が再計測しても確定しませんでした（セルはピンク色。件数が増えた行は値を更新しています）。"
                "応答の非常に遅いサイト、またはページ数が非常に多いサイトの可能性があります。"
            )
            with st.expander("ページ数が確定しなかったサイト"):
                st.write("\n".join(f"- {d}" for d in result.pages_unconfirmed_domains))

        d_col1, d_col2 = st.columns([2, 1])
        with d_col1:
            st.download_button(
                label="補完済みExcelをダウンロード",
                data=result_path.read_bytes(),
                file_name=result_path.name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
                type="primary",
            )
        with d_col2:
            if st.button("結果表示をクリア", use_container_width=True, key="clear_btn_enrich", type="secondary"):
                clear_enrich_job()

    else:
        st.error(f"AI補完中にエラーが発生しました: {job.error}")
        if st.button("画面をクリアしてやり直す", key="clear_btn_enrich_failed", type="secondary"):
            clear_enrich_job()


def render_live_view(job: ScrapingJob, assessments: list[SiteAssessment], active_ids: set[str]) -> bool:
    """調査が終わったサイトを1件ずつ大きく映し、全サイトの状況を下に並べる。

    自動表示では、スキャンを見せ終えるたびに、まだ映していない完了済みのサイトへ移る。
    フィルムが押されたら自動表示を止めて、そのサイトを映す。
    戻り値は、映しているサイトを撮影中か(続けて画面の更新が必要か)。
    """
    snapshots = get_snapshot_service()
    state = st.session_state
    if state.get("film_job_id") != job.id:
        state.film_job_id = job.id
        state.film_shown_id = None
        state.film_ready_at = None
        state.film_seen = set()
        state.film_picked = False

    by_id = {a.id: a for a in assessments}
    if not state.film_picked:
        ready_at = state.film_ready_at
        can_move = ready_at is not None and time.monotonic() - ready_at >= DWELL_SECONDS
        next_id = choose_shown(assessments, state.film_shown_id, state.film_seen, can_move)
        if next_id != state.film_shown_id:
            state.film_shown_id = next_id
            state.film_ready_at = None

    shown = None
    capturing = False
    item = by_id.get(state.film_shown_id) if state.film_shown_id else None
    if item is not None:
        state.film_seen.add(item.id)
        snapshot = snapshots.request(item.id, item.domain_name)
        capturing = snapshot.state == "capturing"
        if not capturing and state.film_ready_at is None:
            state.film_ready_at = time.monotonic()
        shown = build_shown(item, snapshot)

    picked = film_view(
        {
            "mode": "live",
            "shown": shown,
            "picked": state.film_picked and job.status == "processing",
            "films": build_films(assessments, active_ids, snapshots.thumbs()),
            "done": sum(1 for a in assessments if a.evaluation_result),
            "ng": sum(1 for a in assessments if a.evaluation_result == "×"),
            "total": len(assessments),
        },
        key="film_live",
    )
    if picked:
        state.film_picked = picked != "auto"
        if picked in by_id:
            state.film_shown_id = picked
            state.film_ready_at = None
        st.rerun()
    return capturing


def render_criteria() -> None:
    """判定基準の一覧(折りたたみ)。"""
    with st.expander("判定基準（17項目）　いずれかに該当すると × になります"):
        groups = [
            ("基本構成", ["11ページ以上のサイト", "サイト構成が3階層以上", "ログイン / マイページ", "ベーシック認証", "多言語対応"]),
            ("問い合わせフォーム", ["画像認証（Captcha）", "フォームに添付機能"]),
            ("専用機能", ["カレンダー", "サイト内検索・絞り込み検索", "チャットボット導入"]),
            ("UI上の演出", ["動画（videoタグ / YouTube・Vimeo埋め込み）", "フローティング機能", "アコーディオン", "タブ切り替え", "モーダルウィンドウ", "画像ギャラリー", "アニメーション"]),
        ]
        for col, (title, items) in zip(st.columns(len(groups)), groups, strict=True):
            with col:
                st.markdown(f"**{title}**\n" + "".join(f"\n* {i}" for i in items))


apply_theme()

# 2. 初期化とサービス生成
if "logger_initialized" not in st.session_state:
    setup_logger()
    st.session_state.logger_initialized = True

# プロセス全体で共有される永続化対応のサービス(セッションをまたいで生存する)
scraper_service: SiteScraperService = get_scraper_service()

if "current_job_id" not in st.session_state:
    # ブラウザが完全にリロードされて新しいセッションになった場合でも、
    # URLのクエリパラメータに job_id が残っていればそこから復元する。
    st.session_state.current_job_id = st.query_params.get("job_id")

# 3. ヘッダー(機能の切り替えと担当者名)
h_title, h_mode, h_name = st.columns([4, 4, 3], vertical_alignment="center")
with h_title:
    st.markdown('<div class="app-title" role="heading" aria-level="1">Web Site Analyzer</div>', unsafe_allow_html=True)
with h_mode:
    # 選択中のものをもう一度押すと選択が外れてNoneになるため、その場合はサイト調査とみなす
    mode = st.segmented_control("機能", [MODE_SCRAPE, MODE_ENRICH], default=MODE_SCRAPE, key="app_mode", label_visibility="collapsed") or MODE_SCRAPE
with h_name:
    operator_name = st.text_input("担当者名", value="", placeholder="担当者名を入力", key="operator_name", label_visibility="collapsed")

# AI補完はサイト調査とは独立した画面として表示する(調査ジョブはその間もバックグラウンドで継続する)
job_id = st.session_state.current_job_id
upload_slot = screen_slot(mode == MODE_SCRAPE and not job_id)
live_slot = screen_slot(mode == MODE_SCRAPE and bool(job_id))
enrich_slot = screen_slot(mode == MODE_ENRICH)
if mode == MODE_ENRICH:
    with enrich_slot:
        render_enrichment_page()
    st.stop()

# 4. アップロード(調査の実行中・結果表示中は出さない)
uploaded_file = None
upload_area = None
if not job_id:
    film_col, upload_area = upload_slot.columns([3, 2], gap="large", vertical_alignment="center")
    with film_col:
        film_view({"mode": "idle"}, key="film_idle")
    with upload_area:
        render_lead(
            "サイトの中身を透視する",
            "ドメインの一覧を読み込むと、SSL対応、サイト構成、ページ数、使われている機能を自動で調べ、リニューアルの可否を判定します。",
        )
        uploaded_file = st.file_uploader(
            "B列にドメイン名が入ったExcelを選択、またはドラッグ＆ドロップしてください",
            type=["xlsx"],
            key=f"file_uploader_{st.session_state.get('uploader_key', 0)}",
        )

# アップローダーの値はウィジェットが生きている間ずっと保持されるため、
# 何もガードしないと「処理中(processing)」のポーリングによる st.rerun() の
# たびに、このブロックが毎回丸ごと再実行されてしまい、
#   - 一時ファイルへの書き込み
#   - Excelの再パース
# が1.5秒おきに繰り返されて temp/ に import_*.xlsx が積み上がる原因になっていた。
# 「同じファイルを既に読み込み済みか」を (ファイル名, サイズ) の組で覚えておき、
# 本当に新しいファイルが選択されたときだけ読み込み処理を行うようにする。
current_file_fingerprint = (uploaded_file.name, uploaded_file.size) if uploaded_file else None

if uploaded_file and current_file_fingerprint != st.session_state.get("imported_file_fingerprint"):
    temp_dir = Path("temp")
    temp_dir.mkdir(exist_ok=True)

    # タイムスタンプをつけてファイル名の競合を防ぐ
    unique_filename = f"import_{datetime.now().strftime('%Y%m%d%H%M%S_%f')}.xlsx"
    input_path = temp_dir / unique_filename

    with open(input_path, "wb") as f:
        f.write(uploaded_file.getbuffer())

    try:
        job, assessments = ExcelService.import_excel(file_path=input_path, operator_name=operator_name if operator_name.strip() else "未指定")
        # パース結果をセッションに保持しておき、ボタン押下前の再実行(例:担当者名の
        # 入力による再描画)ではファイルの再読み込みが起きないようにする。
        st.session_state.imported_file_fingerprint = current_file_fingerprint
        st.session_state.pending_import = (job, assessments)
    except Exception as e:
        st.session_state.imported_file_fingerprint = current_file_fingerprint
        st.session_state.pending_import = None
        upload_slot.error(f"ファイルのインポート処理中にエラーが発生しました: {e}")

if upload_area is not None and st.session_state.get("pending_import"):
    job, assessments = st.session_state.pending_import
    with upload_area:
        st.success(f"ファイルを正常に読み込みました。 (対象ドメイン数: {len(assessments)}件)")

        if st.button("調査を開始する", type="primary", use_container_width=True):
            if not operator_name.strip():
                st.error("調査を開始するには、画面右上に「担当者名」を入力してください。")
            else:
                updated_job = ScrapingJob(
                    id=job.id,
                    operator_name=operator_name.strip(),
                    status=job.status,
                    created_at=job.created_at,
                )

                scraper_service.start_background_job(updated_job, assessments)
                st.session_state.current_job_id = updated_job.id
                # リロードされてもジョブを追跡し続けられるよう、URLにも保持しておく
                st.query_params["job_id"] = updated_job.id

                # アップローダーを空の状態に戻す(keyを変えて別ウィジェット扱いにする)。
                # これにより、ポーリングでrerunが起き続けても uploaded_file は None に
                # なるため、このブロック自体が二度と実行されなくなる。
                st.session_state.uploader_key = st.session_state.get("uploader_key", 0) + 1
                st.session_state.imported_file_fingerprint = None
                st.session_state.pending_import = None

                st.rerun()

# 5. リアルタイム進行状況モニタリング
if job_id:
    job_progress_info = scraper_service.get_job_progress(job_id)
    current_job_opt = job_progress_info[0]
    assessments = job_progress_info[1]
    total = job_progress_info[2]
    completed = job_progress_info[3]

    if current_job_opt:
        # 完了後の操作(ダウンロード等)は、画面を開いてすぐ見える上側に置く
        result_area = live_slot.container()
        with live_slot:
            capturing = render_live_view(current_job_opt, assessments, scraper_service.get_active_ids())

        # リセット処理を共通化するためのヘルパー関数/ボタン処理
        def clear_current_job() -> None:
            st.session_state.current_job_id = None
            if "job_id" in st.query_params:
                del st.query_params["job_id"]
            st.rerun()

        with result_area:
            if current_job_opt.status == "completed":
                output_path_key = f"output_path_{job_id}"

                if output_path_key not in st.session_state:
                    temp_dir = Path("temp")
                    temp_dir.mkdir(exist_ok=True)
                    output_filename = f"result_{datetime.now().strftime('%Y%m%d%H%M%S')}.xlsx"
                    output_path = temp_dir / output_filename
                    ExcelService.export_excel(assessments, output_path)
                    st.session_state[output_path_key] = output_path
                else:
                    output_path = st.session_state[output_path_key]

                # 1行に並べ、ダウンロード(Primary:オレンジ)とクリア(Secondary:枠線のみ)で差別化
                d_col0, d_col1, d_col2 = st.columns([4, 3, 2], vertical_alignment="center")
                with d_col0:
                    st.markdown("#### すべてのドメインの解析が完了しました")
                with d_col1:
                    with open(output_path, "rb") as file:
                        st.download_button(
                            label="調査結果Excelをダウンロード",
                            data=file,
                            file_name=output_path.name,
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            use_container_width=True,
                            type="primary",
                        )
                with d_col2:
                    if st.button(
                        "結果表示をクリア",
                        use_container_width=True,
                        key="clear_btn_completed",
                        type="secondary",
                    ):
                        clear_current_job()

            elif current_job_opt.status == "failed":
                st.error("予期せぬエラーが発生したため、処理が中断されました。")
                if st.button("画面をクリアしてやり直す", key="clear_btn_failed", type="secondary"):
                    clear_current_job()

            elif current_job_opt.status == "interrupted":
                st.warning("前回の処理はアプリの再起動（Ctrl+C等による停止を含む）により中断されました。お手数ですが、再度Excelをアップロードして最初からやり直してください。")
                if st.button("画面をクリア", key="clear_btn_interrupted", type="secondary"):
                    clear_current_job()

        with live_slot:
            render_criteria()
        if current_job_opt.status == "processing" or capturing:
            # 調査が終わっていても、映すサイトの撮影が終わるまでは更新を続ける
            time.sleep(1.5)
            st.rerun()
    else:
        # URLに残っていたjob_idの記録が見つからない場合は、アップロード画面に戻す
        st.session_state.current_job_id = None
        st.query_params.pop("job_id", None)
        st.rerun()
else:
    with upload_slot:
        render_criteria()
