"""Google Sheets sync for multi-channel YouTube project tracking.

Writes a clean, color-coded management workbook (Dashboard, Schedule, one tab per
channel, All Projects) using a Google service account key. Uses only google-auth +
requests (already bundled) so the frozen .exe stays small.

User-editable columns ("Ghi chú" in project tabs, manual rows / TRUE flags in
Schedule) are preserved across syncs.
"""

from __future__ import annotations

import json
import shutil
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from ..config import DATA_DIR, BUNDLE_ROOT, load_settings

SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
VN_TZ = timezone(timedelta(hours=7))

# ---------------------------------------------------------------------------
# Channel definitions (tab name, header color)
# ---------------------------------------------------------------------------
CHANNELS: list[dict[str, Any]] = [
    {"name": "Daily Why", "color": (0.118, 0.251, 0.486), "badge": (0.859, 0.918, 0.996), "lang": "VI", "country": "Việt Nam (VN)", "prime": "19:00 VN"},
    {"name": "History Unpacked", "color": (0.604, 0.259, 0.078), "badge": (1.000, 0.929, 0.835), "lang": "EN", "country": "Mỹ / Quốc tế (US)", "prime": "05:00 VN (~17h EST)"},
    {"name": "Phim 3D", "color": (0.420, 0.129, 0.659), "badge": (0.953, 0.910, 1.000), "lang": "VI", "country": "Việt Nam (VN)", "prime": "19:00 VN"},
    {"name": "Kênh Mèo", "color": (0.067, 0.369, 0.349), "badge": (0.800, 0.984, 0.945), "lang": "VI", "country": "Việt Nam (VN)", "prime": "19:00 VN"},
]
CHANNEL_NAMES = [c["name"] for c in CHANNELS]

STATUS_VALUES = [
    "Mới tạo",
    "Đang sản xuất",
    "Chờ ảnh Flow",
    "Chờ đăng",
    "Đã hẹn giờ",
    "Đã đăng",
    "Cần check",
]
STATUS_COLORS = {
    "Mới tạo": (0.93, 0.93, 0.93),
    "Đang sản xuất": (1.0, 0.95, 0.80),
    "Chờ ảnh Flow": (1.0, 0.88, 0.74),
    "Chờ đăng": (0.82, 0.90, 1.0),
    "Đã hẹn giờ": (0.85, 0.82, 1.0),
    "Đã đăng": (0.78, 0.93, 0.80),
    "Cần check": (0.98, 0.73, 0.73),
}

STAGE_LABELS = {
    "topics": "1. Topic",
    "script": "2. Script",
    "script_qa": "2.5 Script QA",
    "voice": "3. Voice",
    "align": "4. Align",
    "prompts": "5. Prompts",
    "images": "6. Images",
    "build": "7. Build",
    "shorts": "8. Short",
    "audit_meta": "9. QA & SEO",
}
STAGE_ORDER = list(STAGE_LABELS.keys())

PROJECT_HEADERS = [
    "STT",
    "Kênh",
    "Ngôn ngữ",
    "Mã dự án",
    "Tiêu đề dự án",
    "Giai đoạn",
    "Trạng thái",
    "Điểm Script QA",
    "Điểm QA Video",
    "Video gốc",
    "Short",
    "Giờ đăng gốc (VN)",
    "Đã đăng gốc",
    "Đã đăng Short",
    "Đã đăng TikTok",
    "Comment YT",
    "Comment Short",
    "Comment TikTok",
    "Cần check",
    "Tiêu đề SEO (gốc)",
    "Tiêu đề Short",
    "Bình luận ghim",
    "Ghi chú",
    "Cập nhật",
    "Views (Gốc)",
    "Views (Short)",
]
PROJECT_WIDTHS = [60, 145, 95, 250, 380, 130, 135, 120, 120, 100, 100, 160, 110, 115, 120, 115, 125, 130, 100, 360, 300, 340, 300, 150, 110, 115]
PROJECT_BOOL_COLS = [12, 13, 14, 15, 16, 17, 18]  # 0-based
PROJECT_STATUS_COL = 6
PROJECT_NOTES_COL = 22
PROJECT_SLUG_COL = 3

SCHEDULE_HEADERS = [
    "Channel",
    "Video_ID_Main",
    "Main_Publish_Time",
    "Main_Status",
    "Main_Commented",
    "Video_ID_Short",
    "Short_Status",
    "Short_Linked",
    "Short_Commented",
]
SCHEDULE_WIDTHS = [165, 150, 170, 135, 160, 150, 130, 135, 165]

TASK_HEADERS = [
    "Ngày",
    "Nhóm việc",
    "Kênh / Phạm vi",
    "Quốc gia",
    "Ưu tiên",
    "Nội dung công việc",
    "Trạng thái",
    "Xong",
    "Link / Tài liệu",
    "Ghi chú / Kết quả",
]
TASK_WIDTHS = [115, 195, 165, 160, 130, 380, 140, 75, 220, 320]
TASK_CATEGORIES = [
    "Research",
    "Tìm ý tưởng / Ngách",
    "Tìm nội dung",
    "Review kênh / Analytics",
    "Sản xuất Video",
    "Upload & SEO",
    "App / Fix Bug / Update",
    "VPN / Hạ tầng / Tài khoản",
    "Việc phụ",
]
TASK_SCOPES = ["Tất cả kênh", *CHANNEL_NAMES, "App Studio"]
TASK_COUNTRIES = ["Việt Nam (VN)", "Mỹ / Global (US)", "Toàn hệ thống"]
TASK_PRIORITIES = ["Cao (P1)", "Trung bình (P2)", "Thấp (P3)"]
TASK_STATUSES = ["Chưa làm", "Đang làm", "Chờ kiểm tra", "Xong", "Tạm hoãn"]

MANAGED_TABS = ["Dashboard", "Daily Tasks", "Schedule", *CHANNEL_NAMES, "All Projects"]

_sync_lock = threading.Lock()
_pending = threading.Event()
_last_result: dict[str, Any] = {}


class SheetsSyncError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Credentials
# ---------------------------------------------------------------------------
def _candidate_key_paths(settings: dict[str, Any]) -> list[Path]:
    cands: list[Path] = []
    custom = str(settings.get("google_sheets_key_path") or "").strip()
    if custom:
        cands.append(Path(custom))
    cands.append(DATA_DIR / "google_service_account.json")
    cands.append(BUNDLE_ROOT / "secrets" / "google_service_account.json")
    cands.append(Path(__file__).resolve().parents[2] / "secrets" / "google_service_account.json")
    return cands


def resolve_key_path(settings: dict[str, Any] | None = None) -> Path | None:
    settings = settings or load_settings()
    for p in _candidate_key_paths(settings):
        if p.is_file():
            # Mirror into the per-user data dir so the packaged .exe always finds it.
            target = DATA_DIR / "google_service_account.json"
            if p != target and not target.exists():
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, target)
                except OSError:
                    pass
            return p
    return None


def _access_token(key_path: Path) -> str:
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    creds = service_account.Credentials.from_service_account_file(str(key_path), scopes=SCOPES)
    creds.refresh(Request())
    return str(creds.token)


def service_account_email(settings: dict[str, Any] | None = None) -> str:
    kp = resolve_key_path(settings)
    if not kp:
        return ""
    try:
        return str(json.loads(kp.read_text(encoding="utf-8")).get("client_email") or "")
    except Exception:
        return ""


class _Api:
    def __init__(self, token: str, spreadsheet_id: str) -> None:
        self.sid = spreadsheet_id
        self.h = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def _check(self, r: requests.Response) -> dict[str, Any]:
        if r.status_code >= 400:
            raise SheetsSyncError(f"Google Sheets API {r.status_code}: {r.text[:400]}")
        return r.json() if r.text else {}

    def meta(self) -> dict[str, Any]:
        r = requests.get(
            f"{SHEETS_API}/{self.sid}",
            params={"fields": "properties.title,sheets(properties(sheetId,title,index))"},
            headers=self.h,
            timeout=40,
        )
        return self._check(r)

    def get_values(self, rng: str) -> list[list[Any]]:
        r = requests.get(
            f"{SHEETS_API}/{self.sid}/values/{requests.utils.quote(rng, safe='')}",
            params={"valueRenderOption": "UNFORMATTED_VALUE"},
            headers=self.h,
            timeout=40,
        )
        if r.status_code == 400:
            return []
        return self._check(r).get("values", [])

    def batch_update(self, requests_body: list[dict[str, Any]]) -> dict[str, Any]:
        if not requests_body:
            return {}
        r = requests.post(
            f"{SHEETS_API}/{self.sid}:batchUpdate",
            headers=self.h,
            data=json.dumps({"requests": requests_body}),
            timeout=90,
        )
        return self._check(r)

    def write_values(self, data: list[dict[str, Any]]) -> dict[str, Any]:
        r = requests.post(
            f"{SHEETS_API}/{self.sid}/values:batchUpdate",
            headers=self.h,
            data=json.dumps({"valueInputOption": "USER_ENTERED", "data": data}),
            timeout=90,
        )
        return self._check(r)


# ---------------------------------------------------------------------------
# Project data collection
# ---------------------------------------------------------------------------
def _read_json(p: Path) -> dict[str, Any]:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def normalize_channel(state: dict[str, Any]) -> str:
    cat = str(state.get("category") or "").lower()
    visual = str(state.get("visual_style") or "").lower()
    lang = str(state.get("language") or "").lower()
    if "3d" in cat or "hợp đồng" in cat or visual == "3d_animation":
        return "Phim 3D"
    if "mèo" in cat or "meo" in cat or "cat" in cat:
        return "Kênh Mèo"
    if "history" in cat or "unpacked" in cat:
        return "History Unpacked"
    if "daily" in cat:
        return "Daily Why"
    return "History Unpacked" if lang == "en" else "Daily Why"


def _iso_to_vn(iso: str) -> tuple[str, datetime | None]:
    iso = (iso or "").strip()
    if not iso:
        return "", None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local = dt.astimezone(VN_TZ)
        return local.strftime("%Y-%m-%d %H:%M"), dt
    except ValueError:
        return iso, None


def _video_url(rec: dict[str, Any]) -> str:
    vid = str(rec.get("video_id") or "")
    return f"https://youtu.be/{vid}" if vid else ""


def _link_formula(url: str, label: str) -> str:
    if not url:
        return ""
    return f'=HYPERLINK("{url}";"{label}")'


def _current_stage(state: dict[str, Any]) -> str:
    steps = state.get("steps") or {}
    cur = state.get("current_step")
    if cur and cur in STAGE_LABELS:
        return STAGE_LABELS[cur]
    last_passed = ""
    for sid in STAGE_ORDER:
        st = str((steps.get(sid) or {}).get("status") or "")
        if st in ("waiting_flow", "needs_polish", "failed", "running"):
            return STAGE_LABELS[sid]
        if st == "passed":
            last_passed = STAGE_LABELS[sid]
    return last_passed or "1. Topic"


def _derive_status(state: dict[str, Any], out: Path, chk: dict[str, Any], publish_dt: datetime | None, main_rec: dict[str, Any]) -> str:
    if chk.get("needs_check"):
        return "Cần check"
    uploaded_main = bool(chk.get("uploaded_main") or main_rec.get("video_id") or state.get("uploaded_to_youtube"))
    now = datetime.now(timezone.utc)
    if uploaded_main:
        if publish_dt and publish_dt > now:
            return "Đã hẹn giờ"
        if chk.get("waiting_schedule") and not publish_dt and str(main_rec.get("privacy_status") or "") != "public":
            return "Đã hẹn giờ"
        return "Đã đăng"
    if (out / "output.mp4").exists():
        return "Chờ đăng"
    steps = state.get("steps") or {}
    if str((steps.get("images") or {}).get("status") or "") == "waiting_flow":
        return "Chờ ảnh Flow"
    if any(str((steps.get(s) or {}).get("status") or "") == "passed" for s in STAGE_ORDER):
        return "Đang sản xuất"
    return "Mới tạo"


def collect_projects(projects_dir: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for pdir in sorted(p for p in projects_dir.iterdir() if p.is_dir()):
        state = _read_json(pdir / "pipeline_state.json")
        if not state:
            continue
        out = pdir / "out"
        up = _read_json(out / "youtube_upload_result.json")
        main_rec = up.get("main") or {}
        short_rec = up.get("short") or {}
        meta = _read_json(out / "youtube_metadata.json")
        smeta = _read_json(out / "short_metadata.json")
        qa = _read_json(out / "script_qa.json")
        audit = (_read_json(out / "youtube_audit.json").get("audit") or {})
        chk = dict(state.get("publish_checklist") or {})
        publish_str, publish_dt = _iso_to_vn(str(main_rec.get("publish_at") or ""))
        status = _derive_status(state, out, chk, publish_dt, main_rec)
        uploaded_main = bool(chk.get("uploaded_main") or main_rec.get("video_id"))
        uploaded_short = bool(chk.get("uploaded_short") or short_rec.get("video_id"))
        rows.append(
            {
                "slug": str(state.get("slug") or pdir.name),
                "num": str(state.get("slug") or pdir.name).split("-", 1)[0],
                "channel": normalize_channel(state),
                "language": str(state.get("language") or "").upper() or "VI",
                "title": str(state.get("title") or ""),
                "stage": _current_stage(state),
                "status": status,
                "script_qa": qa.get("total_score", ""),
                "video_qa": audit.get("upload_readiness_score", ""),
                "main_url": _video_url(main_rec),
                "short_url": _video_url(short_rec),
                "main_id": str(main_rec.get("video_id") or ""),
                "short_id": str(short_rec.get("video_id") or ""),
                "main_privacy": str(main_rec.get("privacy_status") or ""),
                "short_privacy": str(short_rec.get("privacy_status") or ""),
                "publish_time": publish_str,
                "publish_dt": publish_dt,
                "uploaded_main": uploaded_main,
                "uploaded_short": uploaded_short,
                "uploaded_tiktok": bool(chk.get("uploaded_tiktok")),
                "comment_youtube": bool(chk.get("comment_youtube") or main_rec.get("comment_posted")),
                "comment_short": bool(chk.get("comment_short") or short_rec.get("comment_posted")),
                "comment_tiktok": bool(chk.get("comment_tiktok")),
                "needs_check": bool(chk.get("needs_check")),
                "seo_title": str(meta.get("recommended_title") or (meta.get("viral_titles") or [""])[0] or ""),
                "short_title": str(smeta.get("short_title") or ""),
                "pinned_comment": str(meta.get("pinned_comment") or ""),
                "updated_at": str(state.get("updated_at") or ""),
                "main_views": main_rec.get("views", ""),
                "short_views": short_rec.get("views", ""),
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Sheet building helpers
# ---------------------------------------------------------------------------
def _rgb(c: tuple[float, float, float]) -> dict[str, float]:
    return {"red": c[0], "green": c[1], "blue": c[2]}


def _project_row(idx: int, r: dict[str, Any], note: str) -> list[Any]:
    return [
        idx,
        r["channel"],
        r["language"],
        r["slug"],
        r["title"],
        r["stage"],
        r["status"],
        r["script_qa"],
        r["video_qa"],
        _link_formula(r["main_url"], "Mở video"),
        _link_formula(r["short_url"], "Mở short"),
        r["publish_time"],
        r["uploaded_main"],
        r["uploaded_short"],
        r["uploaded_tiktok"],
        r["comment_youtube"],
        r["comment_short"],
        r["comment_tiktok"],
        r["needs_check"],
        r["seo_title"],
        r["short_title"],
        r["pinned_comment"],
        note,
        r["updated_at"],
        r["main_views"],
        r["short_views"],
    ]


def _schedule_main_status(r: dict[str, Any]) -> str:
    now = datetime.now(timezone.utc)
    if r["main_privacy"] == "public" or (r["publish_dt"] and r["publish_dt"] <= now):
        return "Published"
    if r["publish_dt"] and r["publish_dt"] > now:
        return "Scheduled"
    if r["status"] == "Đã hẹn giờ":
        return "Scheduled"
    if r["status"] == "Đã đăng":
        return "Published"
    return "Draft"


def _format_project_tab(sheet_id: int, color: tuple[float, float, float], n_rows: int) -> list[dict[str, Any]]:
    ncols = len(PROJECT_HEADERS)
    last = max(n_rows + 1, 2)
    reqs: list[dict[str, Any]] = [
        {
            "updateSheetProperties": {
                "properties": {"sheetId": sheet_id, "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 5}},
                "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": _rgb(color),
                        "textFormat": {"fontFamily": "Roboto", "bold": True, "foregroundColor": _rgb((1, 1, 1)), "fontSize": 10},
                        "horizontalAlignment": "CENTER",
                        "verticalAlignment": "MIDDLE",
                        "wrapStrategy": "WRAP",
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment,verticalAlignment,wrapStrategy)",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "ROWS", "startIndex": 0, "endIndex": 1},
                "properties": {"pixelSize": 44},
                "fields": "pixelSize",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "ROWS", "startIndex": 1, "endIndex": last},
                "properties": {"pixelSize": 34},
                "fields": "pixelSize",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 0, "endColumnIndex": ncols},
                "cell": {"userEnteredFormat": {"verticalAlignment": "MIDDLE", "textFormat": {"fontFamily": "Roboto", "fontSize": 10}, "wrapStrategy": "CLIP"}},
                "fields": "userEnteredFormat(verticalAlignment,textFormat,wrapStrategy)",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 4, "endColumnIndex": 5},
                "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP"}},
                "fields": "userEnteredFormat.wrapStrategy",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 19, "endColumnIndex": 22},
                "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP"}},
                "fields": "userEnteredFormat.wrapStrategy",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 0, "endColumnIndex": 3},
                "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
                "fields": "userEnteredFormat.horizontalAlignment",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 5, "endColumnIndex": 19},
                "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
                "fields": "userEnteredFormat.horizontalAlignment",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 4, "endColumnIndex": 5},
                "cell": {"userEnteredFormat": {"textFormat": {"bold": True, "fontSize": 10}}},
                "fields": "userEnteredFormat.textFormat",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": PROJECT_NOTES_COL, "endColumnIndex": PROJECT_NOTES_COL + 1},
                "cell": {"userEnteredFormat": {"backgroundColor": _rgb((1.0, 0.98, 0.88)), "wrapStrategy": "WRAP"}},
                "fields": "userEnteredFormat(backgroundColor,wrapStrategy)",
            }
        },
        {
            "addBanding": {
                "bandedRange": {
                    "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": last, "startColumnIndex": 0, "endColumnIndex": ncols},
                    "rowProperties": {
                        "headerColor": _rgb(color),
                        "firstBandColor": _rgb((1, 1, 1)),
                        "secondBandColor": _rgb((0.965, 0.969, 0.976)),
                    },
                }
            }
        },
        {
            "setBasicFilter": {
                "filter": {"range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": last, "startColumnIndex": 0, "endColumnIndex": ncols}}
            }
        },
        {
            "setDataValidation": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": PROJECT_STATUS_COL, "endColumnIndex": PROJECT_STATUS_COL + 1},
                "rule": {
                    "condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": v} for v in STATUS_VALUES]},
                    "showCustomUi": True,
                    "strict": False,
                },
            }
        },
    ]
    for col in PROJECT_BOOL_COLS:
        reqs.append(
            {
                "setDataValidation": {
                    "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": col, "endColumnIndex": col + 1},
                    "rule": {"condition": {"type": "BOOLEAN"}},
                }
            }
        )
    for i, w in enumerate(PROJECT_WIDTHS):
        reqs.append(
            {
                "updateDimensionProperties": {
                    "range": {"sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                    "properties": {"pixelSize": w},
                    "fields": "pixelSize",
                }
            }
        )
    status_range = {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": PROJECT_STATUS_COL, "endColumnIndex": PROJECT_STATUS_COL + 1}
    for idx, (val, col) in enumerate(STATUS_COLORS.items()):
        reqs.append(
            {
                "addConditionalFormatRule": {
                    "index": idx,
                    "rule": {
                        "ranges": [status_range],
                        "booleanRule": {
                            "condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": val}]},
                            "format": {"backgroundColor": _rgb(col), "textFormat": {"bold": True}},
                        },
                    },
                }
            }
        )
    # Whole row red tint when "Cần check" is ticked
    reqs.append(
        {
            "addConditionalFormatRule": {
                "index": len(STATUS_COLORS),
                "rule": {
                    "ranges": [{"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 0, "endColumnIndex": 6}],
                    "booleanRule": {
                        "condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": "=$S2=TRUE"}]},
                        "format": {"backgroundColor": _rgb((0.99, 0.86, 0.86)), "textFormat": {"foregroundColor": _rgb((0.70, 0.05, 0.05))}},
                    },
                },
            }
        }
    )
    # Uploaded but not commented yet -> orange highlight on comment cells
    for col, upcol in ((15, "M"), (16, "N")):
        reqs.append(
            {
                "addConditionalFormatRule": {
                    "index": len(STATUS_COLORS) + 1,
                    "rule": {
                        "ranges": [{"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": col, "endColumnIndex": col + 1}],
                        "booleanRule": {
                            "condition": {
                                "type": "CUSTOM_FORMULA",
                                "values": [{"userEnteredValue": f"=AND(${upcol}2=TRUE;{chr(65 + col)}2=FALSE)"}],
                            },
                            "format": {"backgroundColor": _rgb((1.0, 0.85, 0.60))},
                        },
                    },
                }
            }
        )
    for col in (7, 8):
        cell = chr(65 + col)
        rng = {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": col, "endColumnIndex": col + 1}
        reqs.append(
            {
                "addConditionalFormatRule": {
                    "index": 0,
                    "rule": {
                        "ranges": [rng],
                        "booleanRule": {
                            "condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": f'=AND(ISNUMBER({cell}2);{cell}2<80)'}]},
                            "format": {"textFormat": {"foregroundColor": _rgb((0.80, 0.10, 0.10)), "bold": True}},
                        },
                    },
                }
            }
        )
        reqs.append(
            {
                "addConditionalFormatRule": {
                    "index": 0,
                    "rule": {
                        "ranges": [rng],
                        "booleanRule": {
                            "condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": f'=AND(ISNUMBER({cell}2);{cell}2>=80)'}]},
                            "format": {"textFormat": {"foregroundColor": _rgb((0.05, 0.50, 0.20)), "bold": True}},
                        },
                    },
                }
            }
        )
    return reqs


def _format_schedule_tab(sheet_id: int, n_rows: int) -> list[dict[str, Any]]:
    last = max(n_rows + 1, 2)
    navy = (0.118, 0.161, 0.231)
    reqs: list[dict[str, Any]] = [
        {
            "updateSheetProperties": {
                "properties": {"sheetId": sheet_id, "gridProperties": {"frozenRowCount": 1}},
                "fields": "gridProperties.frozenRowCount",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": _rgb(navy),
                        "textFormat": {"fontFamily": "Roboto", "bold": True, "foregroundColor": _rgb((1, 1, 1)), "fontSize": 10},
                        "horizontalAlignment": "CENTER",
                        "verticalAlignment": "MIDDLE",
                        "wrapStrategy": "WRAP",
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment,verticalAlignment,wrapStrategy)",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "ROWS", "startIndex": 0, "endIndex": 1},
                "properties": {"pixelSize": 42},
                "fields": "pixelSize",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "ROWS", "startIndex": 1, "endIndex": last},
                "properties": {"pixelSize": 32},
                "fields": "pixelSize",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 0, "endColumnIndex": 9},
                "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER", "verticalAlignment": "MIDDLE", "textFormat": {"fontFamily": "Roboto", "fontSize": 10}}},
                "fields": "userEnteredFormat(horizontalAlignment,verticalAlignment,textFormat)",
            }
        },
        {
            "addBanding": {
                "bandedRange": {
                    "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": last, "startColumnIndex": 0, "endColumnIndex": 9},
                    "rowProperties": {
                        "headerColor": _rgb(navy),
                        "firstBandColor": _rgb((1, 1, 1)),
                        "secondBandColor": _rgb((0.95, 0.96, 0.98)),
                    },
                }
            }
        },
        {"setBasicFilter": {"filter": {"range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": last, "startColumnIndex": 0, "endColumnIndex": 9}}}},
        {
            "setDataValidation": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": 0, "endColumnIndex": 1},
                "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": v} for v in CHANNEL_NAMES]}, "showCustomUi": True, "strict": False},
            }
        },
        {
            "setDataValidation": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": 3, "endColumnIndex": 4},
                "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": v} for v in ("Draft", "Scheduled", "Published")]}, "showCustomUi": True, "strict": False},
            }
        },
        {
            "setDataValidation": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": 6, "endColumnIndex": 7},
                "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": v} for v in ("Private", "Public")]}, "showCustomUi": True, "strict": False},
            }
        },
    ]
    for col in (4, 7, 8):
        reqs.append(
            {
                "setDataValidation": {
                    "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": col, "endColumnIndex": col + 1},
                    "rule": {"condition": {"type": "BOOLEAN"}},
                }
            }
        )
    for i, w in enumerate(SCHEDULE_WIDTHS):
        reqs.append(
            {
                "updateDimensionProperties": {
                    "range": {"sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                    "properties": {"pixelSize": w},
                    "fields": "pixelSize",
                }
            }
        )
    rng_status = {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": 3, "endColumnIndex": 4}
    for i, (val, col) in enumerate((("Draft", (0.93, 0.93, 0.93)), ("Scheduled", (0.85, 0.82, 1.0)), ("Published", (0.78, 0.93, 0.80)))):
        reqs.append(
            {
                "addConditionalFormatRule": {
                    "index": i,
                    "rule": {
                        "ranges": [rng_status],
                        "booleanRule": {"condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": val}]}, "format": {"backgroundColor": _rgb(col), "textFormat": {"bold": True}}},
                    },
                }
            }
        )
    # Duplicate channel + publish time -> orange warning
    reqs.append(
        {
            "addConditionalFormatRule": {
                "index": 3,
                "rule": {
                    "ranges": [{"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": 0, "endColumnIndex": 3}],
                    "booleanRule": {
                        "condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": '=AND($C2<>"";COUNTIFS($A:$A;$A2;$C:$C;$C2)>1)'}]},
                        "format": {"backgroundColor": _rgb((1.0, 0.80, 0.55)), "textFormat": {"bold": True}},
                    },
                },
            }
        }
    )
    # Main published/scheduled but not commented -> red
    for col, letter in ((4, "E"), (8, "I")):
        reqs.append(
            {
                "addConditionalFormatRule": {
                    "index": 4,
                    "rule": {
                        "ranges": [{"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": col, "endColumnIndex": col + 1}],
                        "booleanRule": {
                            "condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": f'=AND($B2<>"";{letter}2=FALSE)'}]},
                            "format": {"backgroundColor": _rgb((0.996, 0.953, 0.780))},
                        },
                    },
                }
            }
        )
    return reqs


def _default_daily_tasks() -> list[list[Any]]:
    today = datetime.now(VN_TZ).strftime("%Y-%m-%d")
    return [
        [today, "VPN / Hạ tầng / Tài khoản", "History Unpacked", "Mỹ / Global (US)", "Cao (P1)", "Kiểm tra & tách VPN / Profile trình duyệt riêng cho kênh Mỹ (tránh dính IP VN khi đăng & tương tác)", "Chưa làm", False, "", ""],
        [today, "Review kênh / Analytics", "History Unpacked", "Mỹ / Global (US)", "Cao (P1)", "Review CTR, AVD và tỷ lệ view theo quốc gia của các video mới đăng lúc 05:00 sáng VN (~17h EST)", "Chưa làm", False, "", ""],
        [today, "Research", "Daily Why", "Việt Nam (VN)", "Cao (P1)", "Research 5 tiêu đề breakout đối thủ ngách Tâm lý / Đời thường nạp vào Channel Memory Stage 1", "Chưa làm", False, "", ""],
        [today, "Tìm ý tưởng / Ngách", "Tất cả kênh", "Toàn hệ thống", "Trung bình (P2)", "Tìm 1 ngách phụ tiềm năng (tiền sử / tâm lý / thú cưng) ít cạnh tranh cho kênh mới", "Chưa làm", False, "", ""],
        [today, "Upload & SEO", "Tất cả kênh", "Toàn hệ thống", "Cao (P1)", "Kiểm tra tab Schedule: video nào đã đăng nhưng chưa ghim comment đầu (Gốc & Short) thì xử lý ngay", "Chưa làm", False, "", ""],
        [today, "Sản xuất Video", "Phim 3D", "Việt Nam (VN)", "Trung bình (P2)", "Kiểm tra & chạy tiếp các tập Phim 3D đang dở ở Stage 5/6", "Chưa làm", False, "", ""],
        [today, "App / Fix Bug / Update", "App Studio", "Toàn hệ thống", "Trung bình (P2)", "Theo dõi lỗi mới khi chạy Google Flow / Render Video và ghi chú để fix/update app", "Chưa làm", False, "", ""],
        [today, "Việc phụ", "Kênh Mèo", "Việt Nam (VN)", "Thấp (P3)", "Chuẩn bị 2–3 ý tưởng ngắn về hành vi mèo (bú mền, kêu đêm, cào đồ)", "Chưa làm", False, "", ""],
    ]


def _format_tasks_tab(sheet_id: int, n_rows: int) -> list[dict[str, Any]]:
    last = max(n_rows + 1, 200)
    teal = (0.055, 0.455, 0.400)
    reqs: list[dict[str, Any]] = [
        {
            "updateSheetProperties": {
                "properties": {"sheetId": sheet_id, "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 2}},
                "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": _rgb(teal),
                        "textFormat": {"fontFamily": "Roboto", "bold": True, "foregroundColor": _rgb((1, 1, 1)), "fontSize": 10},
                        "horizontalAlignment": "CENTER",
                        "verticalAlignment": "MIDDLE",
                        "wrapStrategy": "WRAP",
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment,verticalAlignment,wrapStrategy)",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "ROWS", "startIndex": 0, "endIndex": 1},
                "properties": {"pixelSize": 42},
                "fields": "pixelSize",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "ROWS", "startIndex": 1, "endIndex": max(n_rows + 1, 50)},
                "properties": {"pixelSize": 36},
                "fields": "pixelSize",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 0, "endColumnIndex": 10},
                "cell": {"userEnteredFormat": {"verticalAlignment": "MIDDLE", "textFormat": {"fontFamily": "Roboto", "fontSize": 10}, "wrapStrategy": "WRAP"}},
                "fields": "userEnteredFormat(verticalAlignment,textFormat,wrapStrategy)",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 0, "endColumnIndex": 5},
                "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
                "fields": "userEnteredFormat.horizontalAlignment",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 6, "endColumnIndex": 8},
                "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
                "fields": "userEnteredFormat.horizontalAlignment",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": last, "startColumnIndex": 9, "endColumnIndex": 10},
                "cell": {"userEnteredFormat": {"backgroundColor": _rgb((1.0, 0.985, 0.90))}},
                "fields": "userEnteredFormat.backgroundColor",
            }
        },
        {
            "addBanding": {
                "bandedRange": {
                    "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": max(n_rows + 1, 2), "startColumnIndex": 0, "endColumnIndex": 10},
                    "rowProperties": {
                        "headerColor": _rgb(teal),
                        "firstBandColor": _rgb((1, 1, 1)),
                        "secondBandColor": _rgb((0.96, 0.98, 0.97)),
                    },
                }
            }
        },
        {"setBasicFilter": {"filter": {"range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": max(n_rows + 1, 2), "startColumnIndex": 0, "endColumnIndex": 10}}}},
        {"setDataValidation": {"range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": 7, "endColumnIndex": 8}, "rule": {"condition": {"type": "BOOLEAN"}}}},
    ]
    for col, vals in ((1, TASK_CATEGORIES), (2, TASK_SCOPES), (3, TASK_COUNTRIES), (4, TASK_PRIORITIES), (6, TASK_STATUSES)):
        reqs.append(
            {
                "setDataValidation": {
                    "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": col, "endColumnIndex": col + 1},
                    "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": v} for v in vals]}, "showCustomUi": True, "strict": False},
                }
            }
        )
    for i, w in enumerate(TASK_WIDTHS):
        reqs.append(
            {
                "updateDimensionProperties": {
                    "range": {"sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                    "properties": {"pixelSize": w},
                    "fields": "pixelSize",
                }
            }
        )
    for i, (val, bg, fg) in enumerate(
        (
            ("Cao (P1)", (0.996, 0.886, 0.886), (0.65, 0.08, 0.08)),
            ("Trung bình (P2)", (0.996, 0.953, 0.780), (0.57, 0.25, 0.05)),
            ("Thấp (P3)", (0.94, 0.95, 0.96), (0.35, 0.38, 0.42)),
        )
    ):
        reqs.append(
            {
                "addConditionalFormatRule": {
                    "index": i,
                    "rule": {
                        "ranges": [{"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": 4, "endColumnIndex": 5}],
                        "booleanRule": {"condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": val}]}, "format": {"backgroundColor": _rgb(bg), "textFormat": {"bold": True, "foregroundColor": _rgb(fg)}}},
                    },
                }
            }
        )
    for i, (val, bg) in enumerate(
        (
            ("Chưa làm", (0.94, 0.95, 0.96)),
            ("Đang làm", (0.859, 0.918, 0.996)),
            ("Chờ kiểm tra", (0.996, 0.929, 0.835)),
            ("Xong", (0.82, 0.94, 0.84)),
            ("Tạm hoãn", (0.93, 0.90, 0.99)),
        )
    ):
        reqs.append(
            {
                "addConditionalFormatRule": {
                    "index": i + 3,
                    "rule": {
                        "ranges": [{"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": 6, "endColumnIndex": 7}],
                        "booleanRule": {"condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": val}]}, "format": {"backgroundColor": _rgb(bg), "textFormat": {"bold": True}}},
                    },
                }
            }
        )
    # Strikethrough & muted when checked Done (H = TRUE)
    reqs.append(
        {
            "addConditionalFormatRule": {
                "index": 10,
                "rule": {
                    "ranges": [{"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": 5, "endColumnIndex": 6}],
                    "booleanRule": {"condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": "=$H2=TRUE"}]}, "format": {"textFormat": {"strikethrough": True, "foregroundColor": _rgb((0.55, 0.58, 0.62))}}},
                },
            }
        }
    )
    return reqs


def _format_dashboard(sheet_id: int, n_channels: int) -> list[dict[str, Any]]:
    navy = (0.118, 0.161, 0.231)
    ncols = 12
    reqs: list[dict[str, Any]] = [
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1, "startColumnIndex": 0, "endColumnIndex": ncols},
                "cell": {"userEnteredFormat": {"textFormat": {"fontFamily": "Roboto", "bold": True, "fontSize": 17, "foregroundColor": _rgb(navy)}}},
                "fields": "userEnteredFormat.textFormat",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 1, "endRowIndex": 2, "startColumnIndex": 0, "endColumnIndex": ncols},
                "cell": {"userEnteredFormat": {"textFormat": {"fontFamily": "Roboto", "italic": True, "fontSize": 10, "foregroundColor": _rgb((0.42, 0.45, 0.50))}}},
                "fields": "userEnteredFormat.textFormat",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 3, "endRowIndex": 4, "startColumnIndex": 0, "endColumnIndex": ncols},
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": _rgb(navy),
                        "textFormat": {"fontFamily": "Roboto", "bold": True, "fontSize": 10, "foregroundColor": _rgb((1, 1, 1))},
                        "horizontalAlignment": "CENTER",
                        "verticalAlignment": "MIDDLE",
                        "wrapStrategy": "WRAP",
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment,verticalAlignment,wrapStrategy)",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 4, "endRowIndex": 5 + n_channels, "startColumnIndex": 1, "endColumnIndex": ncols},
                "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER", "verticalAlignment": "MIDDLE", "textFormat": {"fontFamily": "Roboto", "fontSize": 11}}},
                "fields": "userEnteredFormat(horizontalAlignment,verticalAlignment,textFormat)",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 4 + n_channels, "endRowIndex": 5 + n_channels, "startColumnIndex": 0, "endColumnIndex": ncols},
                "cell": {"userEnteredFormat": {"backgroundColor": _rgb((0.945, 0.961, 0.976)), "verticalAlignment": "MIDDLE", "textFormat": {"fontFamily": "Roboto", "bold": True, "fontSize": 11, "foregroundColor": _rgb(navy)}}},
                "fields": "userEnteredFormat(backgroundColor,verticalAlignment,textFormat)",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": 0, "endIndex": 1},
                "properties": {"pixelSize": 185},
                "fields": "pixelSize",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": 1, "endIndex": 3},
                "properties": {"pixelSize": 165},
                "fields": "pixelSize",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": 3, "endIndex": ncols},
                "properties": {"pixelSize": 115},
                "fields": "pixelSize",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "ROWS", "startIndex": 3, "endIndex": 4},
                "properties": {"pixelSize": 46},
                "fields": "pixelSize",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "ROWS", "startIndex": 4, "endIndex": 5 + n_channels},
                "properties": {"pixelSize": 36},
                "fields": "pixelSize",
            }
        },
        {
            "mergeCells": {
                "range": {"sheetId": sheet_id, "startRowIndex": 6 + n_channels, "endRowIndex": 7 + n_channels, "startColumnIndex": 1, "endColumnIndex": ncols},
                "mergeType": "MERGE_ALL",
            }
        },
        {
            "mergeCells": {
                "range": {"sheetId": sheet_id, "startRowIndex": 7 + n_channels, "endRowIndex": 8 + n_channels, "startColumnIndex": 1, "endColumnIndex": ncols},
                "mergeType": "MERGE_ALL",
            }
        },
        {
            "repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 6 + n_channels, "endRowIndex": 8 + n_channels, "startColumnIndex": 0, "endColumnIndex": ncols},
                "cell": {"userEnteredFormat": {"textFormat": {"fontFamily": "Roboto", "fontSize": 10, "foregroundColor": _rgb((0.25, 0.28, 0.34))}, "verticalAlignment": "MIDDLE"}},
                "fields": "userEnteredFormat(textFormat,verticalAlignment)",
            }
        },
        {
            "updateSheetProperties": {
                "properties": {"sheetId": sheet_id, "gridProperties": {"hideGridlines": True}},
                "fields": "gridProperties.hideGridlines",
            }
        },
    ]
    for i, ch in enumerate(CHANNELS):
        reqs.append(
            {
                "repeatCell": {
                    "range": {"sheetId": sheet_id, "startRowIndex": 4 + i, "endRowIndex": 5 + i, "startColumnIndex": 0, "endColumnIndex": 1},
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": _rgb(ch["badge"]),
                            "verticalAlignment": "MIDDLE",
                            "textFormat": {"fontFamily": "Roboto", "bold": True, "foregroundColor": _rgb(ch["color"]), "fontSize": 11},
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,verticalAlignment,textFormat)",
                }
            }
        )
    # Highlight "Cần check" (col 9) in soft red and "Chưa comment" (col 10) in soft amber if > 0
    for col, bg, fg in ((9, (0.996, 0.886, 0.886), (0.65, 0.08, 0.08)), (10, (0.996, 0.953, 0.780), (0.57, 0.25, 0.05))):
        reqs.append(
            {
                "addConditionalFormatRule": {
                    "index": 0,
                    "rule": {
                        "ranges": [{"sheetId": sheet_id, "startRowIndex": 4, "endRowIndex": 5 + n_channels, "startColumnIndex": col, "endColumnIndex": col + 1}],
                        "booleanRule": {
                            "condition": {"type": "NUMBER_GREATER", "values": [{"userEnteredValue": "0"}]},
                            "format": {"backgroundColor": _rgb(bg), "textFormat": {"bold": True, "foregroundColor": _rgb(fg)}},
                        },
                    },
                }
            }
        )
    return reqs


def _dashboard_values(n_channels: int) -> list[list[Any]]:
    synced = datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M")
    header = ["Kênh", "Quốc gia / Thị trường", "Giờ vàng đăng", "Tổng dự án", "Đang sản xuất", "Chờ ảnh Flow", "Chờ đăng", "Đã hẹn giờ", "Đã đăng", "Cần check", "Chưa comment", "Điểm QA TB"]
    rows: list[list[Any]] = [
        ["QUẢN LÝ KÊNH YOUTUBE — STUDIO RENDER VIDEO AI"],
        [f"Tự động đồng bộ từ app lúc {synced} (giờ VN). Tab 'Daily Tasks', cột 'Ghi chú' và ô tick bạn sửa tay được giữ nguyên khi đồng bộ."],
        [],
        header,
    ]
    ap = "'All Projects'"
    for i, ch in enumerate(CHANNELS):
        r = 5 + i
        a = f"$A{r}"
        rows.append(
            [
                ch["name"],
                ch["country"],
                ch["prime"],
                f"=COUNTIF({ap}!$B:$B;{a})",
                f'=COUNTIFS({ap}!$B:$B;{a};{ap}!$G:$G;"Đang sản xuất")+COUNTIFS({ap}!$B:$B;{a};{ap}!$G:$G;"Mới tạo")',
                f'=COUNTIFS({ap}!$B:$B;{a};{ap}!$G:$G;"Chờ ảnh Flow")',
                f'=COUNTIFS({ap}!$B:$B;{a};{ap}!$G:$G;"Chờ đăng")',
                f'=COUNTIFS({ap}!$B:$B;{a};{ap}!$G:$G;"Đã hẹn giờ")',
                f'=COUNTIFS({ap}!$B:$B;{a};{ap}!$G:$G;"Đã đăng")',
                f"=COUNTIFS({ap}!$B:$B;{a};{ap}!$S:$S;TRUE)",
                f"=COUNTIFS({ap}!$B:$B;{a};{ap}!$M:$M;TRUE;{ap}!$P:$P;FALSE)",
                f'=IFERROR(ROUND(AVERAGEIFS({ap}!$I:$I;{ap}!$B:$B;{a};{ap}!$I:$I;">0"));"-")',
            ]
        )
    tr = 5 + n_channels
    rows.append(
        [
            "TỔNG",
            "",
            "",
            f"=SUM(D5:D{tr - 1})",
            f"=SUM(E5:E{tr - 1})",
            f"=SUM(F5:F{tr - 1})",
            f"=SUM(G5:G{tr - 1})",
            f"=SUM(H5:H{tr - 1})",
            f"=SUM(I5:I{tr - 1})",
            f"=SUM(J5:J{tr - 1})",
            f"=SUM(K5:K{tr - 1})",
            f'=IFERROR(ROUND(AVERAGEIF({ap}!$I:$I;">0"));"-")',
        ]
    )
    rows.append([])
    rows.append(["Ghi chú nhanh", "Dùng tab 'Daily Tasks' để theo dõi việc hàng ngày (Research, Ý tưởng, VPN kênh Mỹ, Fix App, Review kênh)."])
    rows.append(["Chú thích màu", "Đỏ nhạt = Cần check   |   Vàng nhạt = Chưa comment   |   Cam = Trùng giờ đăng cùng kênh   |   Xanh lá = Đã đăng"])
    return rows


# ---------------------------------------------------------------------------
# Main sync
# ---------------------------------------------------------------------------
def _col_letter(n: int) -> str:
    s = ""
    while n:
        n, rem = divmod(n - 1, 26)
        s = chr(65 + rem) + s
    return s


def sync_projects_to_sheet(projects_dir: Path, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = settings or load_settings()
    sid = str(settings.get("google_sheets_spreadsheet_id") or "").strip()
    if not sid:
        raise SheetsSyncError("Chưa cấu hình Google Sheets Spreadsheet ID trong Settings.")
    key_path = resolve_key_path(settings)
    if not key_path:
        raise SheetsSyncError("Không tìm thấy file Service Account JSON (secrets/google_service_account.json).")

    api = _Api(_access_token(key_path), sid)
    meta = api.meta()
    sheets = {s["properties"]["title"]: s["properties"] for s in meta.get("sheets", [])}

    # 1) Preserve user edits (notes per slug, manual schedule rows/ticks)
    notes: dict[str, str] = {}
    for tab in ["All Projects", *CHANNEL_NAMES]:
        if tab not in sheets:
            continue
        for row in api.get_values(f"'{tab}'!A2:{_col_letter(len(PROJECT_HEADERS))}2000"):
            if len(row) > PROJECT_NOTES_COL:
                slug = str(row[PROJECT_SLUG_COL]) if len(row) > PROJECT_SLUG_COL else ""
                note = str(row[PROJECT_NOTES_COL] or "").strip()
                if slug and note and (tab != "All Projects" or slug not in notes):
                    notes[slug] = note
    old_schedule: list[list[Any]] = api.get_values("'Schedule'!A2:I2000") if "Schedule" in sheets else []
    old_tasks: list[list[Any]] = api.get_values("'Daily Tasks'!A2:J2000") if "Daily Tasks" in sheets else []
    task_rows = [
        (r + [""] * (10 - len(r)))[:10]
        for r in old_tasks
        if r and any(str(r[i] if len(r) > i else "").strip() for i in (0, 1, 2, 5, 8, 9))
    ]
    if not task_rows:
        task_rows = _default_daily_tasks()

    projects = collect_projects(projects_dir)

    # 2) Build schedule rows (merge manual flags; keep manual rows)
    generated: list[list[Any]] = []
    gen_ids: set[str] = set()
    old_by_id = {str(r[1]): r for r in old_schedule if len(r) > 1 and str(r[1])}
    for r in sorted(projects, key=lambda x: (x["publish_time"] or "9999", x["slug"])):
        if not r["main_id"]:
            continue
        old = old_by_id.get(r["main_id"], [])

        def _old_bool(i: int) -> bool:
            return len(old) > i and (old[i] is True or str(old[i]).upper() == "TRUE")

        generated.append(
            [
                r["channel"],
                r["main_id"],
                r["publish_time"] or (str(old[2]) if len(old) > 2 else ""),
                _schedule_main_status(r),
                r["comment_youtube"] or _old_bool(4),
                r["short_id"],
                "Public" if r["short_privacy"] == "public" else (str(old[6]) if len(old) > 6 and old[6] else "Private"),
                _old_bool(7),
                r["comment_short"] or _old_bool(8),
            ]
        )
        gen_ids.add(r["main_id"])
    manual_rows = [
        row + [""] * (9 - len(row))
        for row in old_schedule
        if row
        and any(str(row[i] if len(row) > i else "").strip() for i in (0, 1, 2, 5))
        and str(row[1] if len(row) > 1 else "") not in gen_ids
    ]
    schedule_rows = generated + manual_rows

    # 3) Recreate managed tabs (rename old -> add new -> delete old) for a clean format
    reqs: list[dict[str, Any]] = []
    stamp = int(time.time())
    for title in MANAGED_TABS:
        if title in sheets:
            reqs.append({"updateSheetProperties": {"properties": {"sheetId": sheets[title]["sheetId"], "title": f"_old_{stamp}_{sheets[title]['sheetId']}"}, "fields": "title"}})
    tab_colors = {"Dashboard": (0.118, 0.161, 0.231), "Daily Tasks": (0.055, 0.455, 0.400), "Schedule": (0.85, 0.20, 0.20), "All Projects": (0.30, 0.30, 0.30)}
    for ch in CHANNELS:
        tab_colors[ch["name"]] = ch["color"]
    for idx, title in enumerate(MANAGED_TABS):
        reqs.append(
            {
                "addSheet": {
                    "properties": {
                        "title": title,
                        "index": idx,
                        "tabColorStyle": {"rgbColor": _rgb(tab_colors[title])},
                        "gridProperties": {"rowCount": 1000, "columnCount": max(len(PROJECT_HEADERS), 12)},
                    }
                }
            }
        )
    for title in MANAGED_TABS:
        if title in sheets:
            reqs.append({"deleteSheet": {"sheetId": sheets[title]["sheetId"]}})
    # Remove the untouched default first sheet for a tidy workbook
    for title, props in sheets.items():
        if title in ("Sheet1", "Trang tính1", "Trang tính 1") and not api.get_values(f"'{title}'!A1:Z50"):
            reqs.append({"deleteSheet": {"sheetId": props["sheetId"]}})
    res = api.batch_update(reqs)
    new_ids: dict[str, int] = {}
    for rep in res.get("replies", []):
        props = (rep.get("addSheet") or {}).get("properties")
        if props:
            new_ids[props["title"]] = props["sheetId"]

    # 4) Values
    ncol = _col_letter(len(PROJECT_HEADERS))
    data: list[dict[str, Any]] = []
    all_rows = [_project_row(i + 1, r, notes.get(r["slug"], "")) for i, r in enumerate(projects)]
    data.append({"range": f"'All Projects'!A1:{ncol}{len(all_rows) + 1}", "values": [PROJECT_HEADERS, *all_rows]})
    per_channel_counts: dict[str, int] = {}
    for ch in CHANNEL_NAMES:
        ch_projects = [r for r in projects if r["channel"] == ch]
        per_channel_counts[ch] = len(ch_projects)
        rows = [_project_row(i + 1, r, notes.get(r["slug"], "")) for i, r in enumerate(ch_projects)]
        data.append({"range": f"'{ch}'!A1:{ncol}{len(rows) + 1}", "values": [PROJECT_HEADERS, *rows]})
    data.append({"range": f"'Schedule'!A1:I{len(schedule_rows) + 1}", "values": [SCHEDULE_HEADERS, *schedule_rows]})
    data.append({"range": f"'Daily Tasks'!A1:J{len(task_rows) + 1}", "values": [TASK_HEADERS, *task_rows]})
    dash = _dashboard_values(len(CHANNELS))
    data.append({"range": f"'Dashboard'!A1:L{len(dash)}", "values": dash})
    api.write_values(data)

    # 5) Formatting
    fmt: list[dict[str, Any]] = []
    fmt += _format_dashboard(new_ids["Dashboard"], len(CHANNELS))
    fmt += _format_tasks_tab(new_ids["Daily Tasks"], len(task_rows))
    fmt += _format_schedule_tab(new_ids["Schedule"], len(schedule_rows))
    fmt += _format_project_tab(new_ids["All Projects"], tab_colors["All Projects"], len(all_rows))
    for ch in CHANNELS:
        fmt += _format_project_tab(new_ids[ch["name"]], ch["color"], per_channel_counts[ch["name"]])
    api.batch_update(fmt)

    result = {
        "ok": True,
        "spreadsheet_id": sid,
        "url": f"https://docs.google.com/spreadsheets/d/{sid}/edit",
        "title": (meta.get("properties") or {}).get("title", ""),
        "projects": len(projects),
        "schedule_rows": len(schedule_rows),
        "per_channel": per_channel_counts,
        "synced_at": datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S"),
    }
    _last_result.clear()
    _last_result.update(result)
    return result


def last_sync_result() -> dict[str, Any]:
    return dict(_last_result)


def trigger_background_sync(projects_dir: Path) -> None:
    """Best-effort debounced background sync (never raises)."""
    settings = load_settings()
    if not settings.get("google_sheets_auto_sync", True) or not str(settings.get("google_sheets_spreadsheet_id") or "").strip():
        return

    def _worker() -> None:
        if not _sync_lock.acquire(blocking=False):
            _pending.set()
            return
        try:
            while True:
                _pending.clear()
                time.sleep(3)
                try:
                    sync_projects_to_sheet(projects_dir)
                except Exception as exc:  # noqa: BLE001
                    _last_result.clear()
                    _last_result.update({"ok": False, "error": str(exc)[:300]})
                if not _pending.is_set():
                    break
        finally:
            _sync_lock.release()

    threading.Thread(target=_worker, daemon=True, name="sheets-sync").start()
