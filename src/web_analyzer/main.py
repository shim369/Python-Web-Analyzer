import logging
import os
import time
from dataclasses import asdict, replace
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from web_analyzer.core.description_enricher import DescriptionEnricher
from web_analyzer.core.excel_service import ExcelService
from web_analyzer.core.job_repository import JobRepository
from web_analyzer.core.scraper_service import SiteScraperService
from web_analyzer.core.site_summarizer import SiteSummarizer
from web_analyzer.models import ScrapingJob, SiteAssessment
from web_analyzer.ui.disc import disc_view, summarize
from web_analyzer.ui.enrich import EnrichRequest, enrich_view, result_payload
from web_analyzer.ui.parts import UploadedExcel, file_payload
from web_analyzer.ui.theme import apply_theme, mark_operator_missing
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


@st.cache_resource(show_spinner=False)
def enrich_requests() -> dict[str, EnrichRequest]:
    """ジョブごとの対象件数と選択。ジョブと同じくメモリ上に持ち、ブラウザを再読み込みしても輪を描けるようにする。"""
    return {}


def load_enrich_file(enricher: DescriptionEnricher, uploaded: UploadedExcel) -> None:
    """届いた調査結果Excelの対象件数を数え、開始ボタンが押されるまでセッションに保持する。"""
    state = st.session_state
    try:
        counts = enricher.count_targets(BytesIO(uploaded.body))
    except Exception as e:
        # 先に選んだファイルがあれば、それはそのまま使える
        state.enrich_error = f"ファイルを読み込めませんでした: {e}"
        return
    state.enrich_error = ""
    state.enrich_upload = uploaded
    state.enrich_request = EnrichRequest(uploaded.name, counts)
    state.enrich_file_id = state.get("enrich_file_id", 0) + 1


def start_enrichment(enricher: DescriptionEnricher, uploaded: UploadedExcel, request: EnrichRequest) -> None:
    # 同名ファイルを同時・連続で処理しても衝突しないよう、実行ごとに専用フォルダを切る
    work_dir = Path("temp") / f"enrich_{datetime.now().strftime('%Y%m%d%H%M%S_%f')}"
    work_dir.mkdir(parents=True, exist_ok=True)
    input_path = work_dir / "input.xlsx"
    input_path.write_bytes(uploaded.body)
    # 名前はブラウザから届くため、フォルダの指定が混ざっていても最後の部分だけを使う
    base_name = Path(uploaded.name.replace("\\", "/")).stem
    for suffix in (ENRICHED_SUFFIX, *LEGACY_ENRICHED_SUFFIXES):
        base_name = base_name.removesuffix(suffix)
    job = enricher.start_background_job(input_path, work_dir / f"{base_name}{ENRICHED_SUFFIX}.xlsx", **asdict(request.options))
    enrich_requests()[job.id] = request

    state = st.session_state
    state.enrich_job_id = job.id
    st.query_params["enrich_job_id"] = job.id
    state.enrich_upload = None
    state.enrich_request = None


def render_enrichment_page() -> bool:
    """完成した調査結果Excelの用途・構成・ページ数・問合せ項目を補完する画面。続けて画面の更新が必要ならTrueを返す。"""
    enricher = get_description_enricher(resolve_gemini_api_key())
    state = st.session_state
    if not enricher.summarizer.enabled:
        enrich_view({"mode": "nokey"}, key="enrich")
        return False

    if "enrich_job_id" not in state:
        state.enrich_job_id = st.query_params.get("enrich_job_id")
    if state.enrich_job_id:
        return render_enrich_job(enricher, state.enrich_job_id)

    request: EnrichRequest | None = state.get("enrich_request")
    error = state.get("enrich_error", "")
    data = {"mode": "ready" if request else "idle", "note": error, "bad": bool(error)}
    if request:
        data |= request.payload() | {"fileId": state.enrich_file_id}
    event = enrich_view(data, key="enrich")
    if event.file:
        load_enrich_file(enricher, event.file)
        st.rerun()
    if request and event.start and event.start.any_column:
        start_enrichment(enricher, state.enrich_upload, replace(request, options=event.start))
        st.rerun()
    if request and event.options:
        state.enrich_request = replace(request, options=event.options)
    return False


def render_enrich_job(enricher: DescriptionEnricher, job_id: str) -> bool:
    """AI補完の実行中・結果・エラーの画面。"""
    job = enricher.get_job(job_id)
    request = enrich_requests().get(job_id)
    if job is None or request is None:
        # AI補完のジョブはメモリ上にしか持たないため、アプリを再起動すると消える
        data: dict[str, Any] = {"mode": "interrupted"}
    elif job.status == "processing":
        data = {"mode": "live", "job": {"total": job.total, "done": job.done}, **request.payload()}
    elif job.status == "completed" and job.result and job.result.output_path:
        data = {"mode": "done", "result": result_payload(job.result), "download": file_payload(job.result.output_path), **request.payload()}
    else:
        data = {"mode": "failed", "job": {"error": job.error or "原因を特定できませんでした。"}}
    if enrich_view(data, key="enrich").reset:
        st.session_state.enrich_job_id = None
        st.query_params.pop("enrich_job_id", None)
        st.rerun()
    return bool(data["mode"] == "live")


STOPPED_MESSAGES = {
    "failed": "予期せぬエラーが発生したため、処理が中断されました。",
    "interrupted": "前回の処理はアプリの再起動（Ctrl+C等による停止を含む）により中断されました。お手数ですが、再度Excelをアップロードして最初からやり直してください。",
}


def import_uploaded(uploaded: UploadedExcel) -> None:
    """届いたExcelを読み込み、開始ボタンが押されるまでセッションに保持する。"""
    state = st.session_state
    state.pending_import = None
    state.pending_name = ""
    temp_dir = Path("temp")
    temp_dir.mkdir(exist_ok=True)
    # タイムスタンプをつけてファイル名の競合を防ぐ
    input_path = temp_dir / f"import_{datetime.now().strftime('%Y%m%d%H%M%S_%f')}.xlsx"
    input_path.write_bytes(uploaded.body)
    try:
        job, assessments = ExcelService.import_excel(file_path=input_path, operator_name="未指定")
    except Exception as e:
        state.import_error = f"ファイルを読み込めませんでした: {e}"
        return
    if not assessments:
        state.import_error = "B列にドメイン名が見つかりませんでした。"
        return
    state.import_error = ""
    state.pending_import = (job, assessments)
    state.pending_name = uploaded.name


def render_start(service: SiteScraperService, operator_name: str) -> None:
    """開始画面。円の中心でExcelを受け取り、担当者名がそろっていれば調査を始める。"""
    state = st.session_state
    pending = state.get("pending_import")
    warning = state.get("start_warning")
    # 足りなかったものがそろったら、注意書きを消す
    if (warning == "file" and pending) or (warning == "operator" and operator_name.strip()):
        warning = state.start_warning = None

    note, bad = "", True
    if warning == "file":
        note = "先に、調査するExcelを円の中に入れてください。"
    elif warning == "operator":
        note = "調査を開始するには、画面右上に「担当者名」を入力してください。"
        mark_operator_missing()
    elif state.get("import_error"):
        note = state.import_error
    elif pending:
        note, bad = f"ファイルを読み込みました（対象ドメイン数: {len(pending[1]):,}件）", False

    event = disc_view(
        {"mode": "idle", "fileName": state.get("pending_name", ""), "note": note, "bad": bad, "asked": state.get("operator_asked", 0)},
        key="disc",
    )
    if event.file:
        state.start_warning = None
        import_uploaded(event.file)
        st.rerun()
    if not event.start:
        return
    if not pending:
        state.start_warning = "file"
        # 読み込みエラーの表示中に押された場合は、エラーの方を残す
        if state.get("import_error"):
            state.start_warning = None
        st.rerun()
    if not operator_name.strip():
        state.start_warning = "operator"
        state.operator_asked = state.get("operator_asked", 0) + 1
        st.rerun()

    job, assessments = pending
    for item in assessments:
        # Excelを入れた後に担当者名を入力しても、O列に正しい名前が入るようにする
        item.operator_name = operator_name.strip()
    service.start_background_job(ScrapingJob(id=job.id, operator_name=operator_name.strip(), status=job.status, created_at=job.created_at), assessments)
    state.current_job_id = job.id
    # リロードされてもジョブを追跡し続けられるよう、URLにも保持しておく
    st.query_params["job_id"] = job.id
    state.pending_import = None
    state.pending_name = ""
    st.rerun()


def exported_path(job_id: str, assessments: list[SiteAssessment]) -> Path:
    """調査結果Excelの場所。画面の更新のたびに作り直さないよう、ジョブごとに1回だけ出力する。"""
    key = f"output_path_{job_id}"
    if key not in st.session_state:
        temp_dir = Path("temp")
        temp_dir.mkdir(exist_ok=True)
        output_path = temp_dir / f"result_{datetime.now().strftime('%Y%m%d%H%M%S')}.xlsx"
        ExcelService.export_excel(assessments, output_path)
        st.session_state[key] = output_path
    path: Path = st.session_state[key]
    return path


def render_job(service: SiteScraperService, job_id: str) -> bool:
    """調査中・結果・中断の画面。続けて画面の更新が必要ならTrueを返す。"""

    def clear_current_job() -> None:
        st.session_state.current_job_id = None
        st.query_params.pop("job_id", None)
        st.rerun()

    job, assessments, _, _ = service.get_job_progress(job_id)
    if job is None:
        # URLに残っていたjob_idの記録が見つからない場合は、開始画面に戻す
        clear_current_job()
        return False

    data = summarize(assessments)
    if job.status == "completed":
        data |= {"mode": "done", "file": file_payload(exported_path(job_id, assessments))}
    elif job.status in STOPPED_MESSAGES:
        data |= {"mode": "stopped", "note": STOPPED_MESSAGES[job.status], "bad": True}
    else:
        data["mode"] = "live"
    if disc_view(data, key="disc").reset:
        clear_current_job()
    return job.status == "processing"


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
with st.container(key="head", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
    st.markdown('<div class="app-title" role="heading" aria-level="1">Web Site Analyzer</div>', unsafe_allow_html=True, width="content")
    # 選択中のものをもう一度押すと選択が外れてNoneになるため、その場合はサイト調査とみなす
    mode = st.segmented_control("機能", [MODE_SCRAPE, MODE_ENRICH], default=MODE_SCRAPE, key="app_mode", label_visibility="collapsed", width="content") or MODE_SCRAPE
    operator_name = st.text_input("担当者名", value="", placeholder="担当者名を入力", key="operator_name", label_visibility="collapsed", width=240)

# 4. 本体。AI補完はサイト調査とは独立した画面として表示する(調査ジョブはその間もバックグラウンドで継続する)
survey_slot = screen_slot(mode == MODE_SCRAPE)
enrich_slot = screen_slot(mode == MODE_ENRICH)
keep_polling = False
if mode == MODE_ENRICH:
    with enrich_slot:
        keep_polling = render_enrichment_page()
else:
    with survey_slot:
        if st.session_state.current_job_id:
            keep_polling = render_job(scraper_service, st.session_state.current_job_id)
        else:
            render_start(scraper_service, operator_name)
if keep_polling:
    time.sleep(1.5)
    st.rerun()
