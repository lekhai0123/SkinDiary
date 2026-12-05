"""Small Windows desktop control panel for the local DATN project.

Uses only Python's standard library and the project's existing PowerShell
launchers. It never starts automatically and never kills a process by port.
"""

from __future__ import annotations

import base64
import csv
import ctypes
from ctypes import wintypes
import json
import io
import os
import queue
import shutil
import socket
import subprocess
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import ttk


APP_ROOT = Path(__file__).resolve().parent
INFRA = APP_ROOT / "server" / "infra"
RUNTIME = INFRA / "runtime"
STATUS_SCRIPT = INFRA / "status-project.ps1"
START_SCRIPT = INFRA / "start-project.ps1"
STOP_SCRIPT = INFRA / "stop-project.ps1"
RESTART_SCRIPT = INFRA / "restart-project.ps1"
LM_STUDIO_CLI = Path.home() / ".lmstudio" / "bin" / "lms.exe"
LOCAL_APP_DATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
LM_STUDIO_APP = LOCAL_APP_DATA / "Programs" / "LM Studio" / "LM Studio.exe"
LLM_MODEL_ID = "gemma-4-e2b-it"
LLM_CONTEXT_LENGTH = 4096
ADMIN_URL = "http://127.0.0.1:8767"

POWERSHELL = shutil.which("pwsh") or shutil.which("powershell.exe") or shutil.which("powershell")
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

BG = "#F5F2EA"
PANEL = "#FFFEFA"
INK = "#1D332B"
MUTED = "#63736A"
PINE = "#245844"
PINE_DARK = "#173B2D"
LINE = "#DDE3D9"
GREEN = "#24724D"
AMBER = "#936215"
RED = "#A33D32"
GRAY = "#6C756F"

SERVICE_LABELS = {
    "backend-api": "Backend API",
    "document-admin": "Quản trị tài liệu",
    "admin-worker": "Worker xử lý tài liệu",
    "embedding": "Embedding service",
    "reranker": "Reranker",
    "postgresql": "PostgreSQL",
    "qdrant": "Qdrant",
    "lm-studio": "LM Studio API",
}

STATE_LABELS = {
    "healthy": "Sẵn sàng",
    "running": "Đang chạy",
    "listening": "Đang chạy · mới kiểm tra cổng",
    "stopped": "Đã dừng",
    "disabled": "Đã tắt trong cấu hình",
    "not_configured": "Chưa cấu hình",
    "not_ready": "Chưa sẵn sàng",
    "unhealthy": "Health lỗi",
    "unsafe_bind": "Bind không an toàn",
    "stale_or_wrong": "Tiến trình chưa xác minh",
    "invalid_config": "Cấu hình lỗi",
    "loaded": "Đã nạp vào bộ nhớ",
    "unloaded": "Chưa nạp",
    "not_checked": "Chưa kiểm tra",
}


def tcp_listening(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.35):
            return True
    except OSError:
        return False


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def run_powershell(script: Path, args: tuple[str, ...] = (), timeout: int = 900) -> subprocess.CompletedProcess[str]:
    if not POWERSHELL:
        raise RuntimeError("Không tìm thấy PowerShell trên máy.")
    if not script.is_file():
        raise RuntimeError(f"Không tìm thấy script: {script}")

    arg_text = " ".join(args)
    invocation = (
        "$ErrorActionPreference='Stop';"
        "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false);"
        "$OutputEncoding=[Console]::OutputEncoding;"
        f"& {_ps_quote(str(script))} {arg_text};"
        "exit $LASTEXITCODE"
    )
    encoded = base64.b64encode(invocation.encode("utf-16le")).decode("ascii")
    return subprocess.run(
        [POWERSHELL, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        cwd=str(APP_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )


def parse_status_output(stdout: str) -> dict:
    start = stdout.find("{")
    end = stdout.rfind("}")
    if start < 0 or end < start:
        raise RuntimeError(stdout.strip() or "Script trạng thái không trả JSON hợp lệ.")
    return json.loads(stdout[start : end + 1])


def run_lms_server(action: str) -> str:
    if not LM_STUDIO_CLI.is_file():
        raise RuntimeError(f"Không tìm thấy LM Studio CLI: {LM_STUDIO_CLI}")
    if action == "start" and tcp_listening(1234):
        return "LM Studio API đã lắng nghe ở cổng 1234."
    if action == "stop" and not tcp_listening(1234):
        return "LM Studio API đã dừng. Không có thao tác nào khác được thực hiện."

    args = [str(LM_STUDIO_CLI), "server", action]
    if action == "start":
        args.extend(["--port", "1234", "--bind", "127.0.0.1"])
    completed = subprocess.run(
        args,
        cwd=str(APP_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
        creationflags=CREATE_NO_WINDOW,
    )
    output = "\n".join(part.strip() for part in (completed.stdout, completed.stderr) if part.strip())
    if completed.returncode:
        raise RuntimeError(output or f"lms server {action} thất bại ({completed.returncode}).")
    return output or f"Đã gửi lệnh {action} tới LM Studio API."


def lm_studio_is_running() -> bool:
    result = subprocess.run(
        ["tasklist.exe", "/FI", "IMAGENAME eq LM Studio.exe", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=5,
        creationflags=CREATE_NO_WINDOW,
    )
    return "LM Studio.exe" in result.stdout


def _lm_studio_process_ids() -> set[int]:
    result = subprocess.run(
        ["tasklist.exe", "/FI", "IMAGENAME eq LM Studio.exe", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=5,
        creationflags=CREATE_NO_WINDOW,
    )
    process_ids: set[int] = set()
    for row in csv.reader(io.StringIO(result.stdout)):
        if len(row) >= 2 and row[0].casefold() == "lm studio.exe":
            try:
                process_ids.add(int(row[1].replace(",", "")))
            except ValueError:
                continue
    return process_ids


def _activate_lm_studio_window(process_ids: set[int]) -> str | None:
    if not process_ids or os.name != "nt":
        return None

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    windows: list[tuple[int, str]] = []

    def collect(hwnd, _lparam):
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
        if process_id.value in process_ids and user32.IsWindow(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            visible = bool(user32.IsWindowVisible(hwnd))
            if length or visible:
                title = ctypes.create_unicode_buffer(length + 1)
                if length:
                    user32.GetWindowTextW(hwnd, title, len(title))
                windows.append((hwnd, title.value.strip() or "LM Studio"))
        return True

    callback = callback_type(collect)
    user32.EnumWindows(callback, 0)
    for hwnd, title in windows:
        if "lm studio" not in title.casefold():
            continue
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        if user32.IsWindowVisible(hwnd):
            return title
    return None


def open_lm_studio_application() -> str:
    if not LM_STUDIO_APP.is_file():
        raise RuntimeError(f"Không tìm thấy LM Studio: {LM_STUDIO_APP}")
    process_ids = _lm_studio_process_ids()
    title = _activate_lm_studio_window(process_ids)
    if title:
        return f"LM Studio đã mở sẵn; đã đưa cửa sổ lên trước: {title}."

    # Codex/Node-based terminals may export ELECTRON_RUN_AS_NODE=1. If inherited,
    # Electron apps start as plain Node and exit without creating their GUI.
    launch_env = os.environ.copy()
    launch_env.pop("ELECTRON_RUN_AS_NODE", None)
    launcher = subprocess.Popen(
        [str(LM_STUDIO_APP)],
        cwd=str(LM_STUDIO_APP.parent),
        env=launch_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        process_ids = _lm_studio_process_ids()
        title = _activate_lm_studio_window(process_ids)
        if title:
            return f"Đã mở cửa sổ LM Studio: {title}."
        if not process_ids and launcher is not None and launcher.poll() is not None:
            time.sleep(1)
            if not _lm_studio_process_ids():
                raise RuntimeError(
                    f"LM Studio đã thoát trước khi tạo cửa sổ (mã thoát {launcher.returncode}). "
                    "Không xác nhận mở thành công; hãy thử mở LM Studio trực tiếp từ Start Menu."
                )
        time.sleep(0.5)
    raise RuntimeError("Có tiến trình LM Studio nhưng không tìm thấy cửa sổ hiển thị sau 45 giây.")


def ensure_lm_studio_api() -> str:
    note = open_lm_studio_application()
    if tcp_listening(1234):
        return note + " API cổng 1234 đã sẵn sàng."
    note += " " + run_lms_server("start")
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if tcp_listening(1234):
            return note + " API cổng 1234 đã sẵn sàng."
        time.sleep(1)
    raise RuntimeError(note + " LM Studio API chưa mở cổng 1234 sau 120 giây.")


def run_lms_command(args: tuple[str, ...], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    if not LM_STUDIO_CLI.is_file():
        raise RuntimeError(f"Không tìm thấy LM Studio CLI: {LM_STUDIO_CLI}")
    return subprocess.run(
        [str(LM_STUDIO_CLI), *args],
        cwd=str(APP_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )


def _model_records(stdout: str) -> list[dict]:
    payload = json.loads(stdout.strip())
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("models", "data", "loaded_models"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        return [payload] if any(key in payload for key in ("identifier", "model", "id")) else []
    return []


def query_loaded_model() -> tuple[bool | None, str]:
    if not lm_studio_is_running() and not tcp_listening(1234):
        return None, "LM Studio chưa mở; chưa truy vấn để tránh tự đánh thức dịch vụ."
    result = run_lms_command(("ps", "--json"), timeout=30)
    if result.returncode:
        detail = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
        raise RuntimeError(detail or f"lms ps kết thúc với mã {result.returncode}.")
    records = _model_records(result.stdout)
    loaded = any(
        str(item.get("identifier", item.get("model", item.get("id", "")))).casefold() == LLM_MODEL_ID.casefold()
        for item in records
    )
    if loaded:
        return True, f"{LLM_MODEL_ID} đang được nạp trong bộ nhớ."
    return False, f"{LLM_MODEL_ID} chưa được nạp."


def load_rag_model() -> tuple[str, tuple[str, str]]:
    startup_note = ensure_lm_studio_api()
    loaded, detail = query_loaded_model()
    if loaded is None:
        raise RuntimeError("Không xác minh được model đang nạp; dừng để tránh nạp trùng vào VRAM.")
    if loaded is True:
        return startup_note + " " + detail, ("loaded", detail)
    result = run_lms_command(
        ("load", LLM_MODEL_ID, "--gpu", "max", "--context-length", str(LLM_CONTEXT_LENGTH), "--parallel", "1"),
        timeout=900,
    )
    output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
    if result.returncode:
        raise RuntimeError(output or f"Không nạp được model {LLM_MODEL_ID} ({result.returncode}).")
    detail = f"Đã nạp {LLM_MODEL_ID} · GPU tối đa · context {LLM_CONTEXT_LENGTH}."
    return "\n".join(part for part in (startup_note, output, detail) if part), ("loaded", detail)


def unload_rag_model() -> tuple[str, tuple[str, str]]:
    api_was_running = tcp_listening(1234)
    startup_note = ensure_lm_studio_api()
    try:
        loaded, detail = query_loaded_model()
        if loaded is None:
            raise RuntimeError("Không xác minh được trạng thái model; chưa gửi lệnh gỡ.")
        if loaded is False:
            result_text = startup_note + " " + detail
        else:
            result = run_lms_command(("unload", LLM_MODEL_ID), timeout=180)
            output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
            if result.returncode:
                raise RuntimeError(output or f"Không gỡ được model {LLM_MODEL_ID} ({result.returncode}).")
            detail = f"Đã gỡ {LLM_MODEL_ID} khỏi bộ nhớ."
            result_text = "\n".join(part for part in (startup_note, output, detail) if part)
        if not api_was_running:
            result_text += "\n" + run_lms_server("stop")
        return result_text, ("unloaded", detail)
    except Exception:
        if not api_was_running and tcp_listening(1234):
            run_lms_server("stop")
        raise


class ProjectManager(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("DATN · Quản lý project")
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        minimum_width = min(900, max(640, screen_width - 48))
        minimum_height = min(460, max(420, screen_height - 80))
        width = min(1280, max(minimum_width, int(screen_width * 0.84)))
        height = min(820, max(minimum_height, int(screen_height * 0.80)))
        x = max(0, (screen_width - width) // 2)
        y = max(0, (screen_height - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(minimum_width, minimum_height)
        self.configure(bg=BG)

        self.events: queue.Queue[tuple] = queue.Queue()
        self.action_busy = False
        self.status_busy = False
        self._closing = False
        self.model_state = ("not_checked", "Chưa truy vấn; mở form không đánh thức LM Studio.")

        self._setup_styles()
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(100, self._poll_events)
        self.after(250, lambda: self.refresh_status(silent=True))
        self.after(8000, self._schedule_refresh)

    def _setup_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=INK, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Panel.TLabel", background=PANEL, foreground=INK, font=("Segoe UI", 10))
        style.configure("PanelMuted.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Title.TLabel", background=BG, foreground=INK, font=("Segoe UI Semibold", 22))
        style.configure("Section.TLabel", background=PANEL, foreground=INK, font=("Segoe UI Semibold", 12))
        style.configure("Accent.TButton", font=("Segoe UI Semibold", 10), padding=(14, 9), background=PINE, foreground="white")
        style.map("Accent.TButton", background=[("active", PINE_DARK), ("disabled", "#9EAEA4")], foreground=[("disabled", "#E8ECE8")])
        style.configure("TButton", font=("Segoe UI Semibold", 9), padding=(11, 8), background="#E5E9E2", foreground=INK)
        style.map(
            "TButton",
            background=[("disabled", "#ECEDE9"), ("pressed", "#CDD8CD"), ("active", "#D8E1D8")],
            foreground=[("disabled", "#929A93")],
        )
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=INK, rowheight=31, font=("Segoe UI", 9), borderwidth=0)
        style.configure("Treeview.Heading", background="#E9EEE7", foreground=INK, font=("Segoe UI Semibold", 9), padding=(8, 8))
        style.map("Treeview", background=[("selected", "#D9E8DC")], foreground=[("selected", INK)])

    def _build_ui(self) -> None:
        viewport = ttk.Frame(self)
        viewport.pack(fill="both", expand=True)
        self.scroll_canvas = tk.Canvas(viewport, bg=BG, highlightthickness=0, borderwidth=0)
        self.scroll_canvas.pack(side="left", fill="both", expand=True)
        self.vertical_scrollbar = ttk.Scrollbar(viewport, orient="vertical", command=self.scroll_canvas.yview)
        self.vertical_scrollbar.pack(side="right", fill="y")
        self.scroll_canvas.configure(yscrollcommand=self.vertical_scrollbar.set)

        self.content_frame = ttk.Frame(self.scroll_canvas)
        self.content_window = self.scroll_canvas.create_window((0, 0), window=self.content_frame, anchor="nw")
        self.scroll_canvas.bind("<Configure>", self._resize_scroll_content)
        self.content_frame.bind("<Configure>", self._update_scroll_region)
        self.bind_all("<MouseWheel>", self._scroll_with_mousewheel)

        outer = ttk.Frame(self.content_frame, padding=(18, 16, 18, 16))
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x")
        titlebox = ttk.Frame(header)
        titlebox.pack(side="left", fill="x", expand=True)
        ttk.Label(titlebox, text="DATN  /  PROJECT CONTROL", style="Muted.TLabel").pack(anchor="w")
        ttk.Label(titlebox, text="Trình quản lý dự án", style="Title.TLabel").pack(anchor="w", pady=(2, 0))
        self.overall_var = tk.StringVar(value="Đang lấy trạng thái…")
        self.overall_label = tk.Label(header, textvariable=self.overall_var, bg="#E6EBDD", fg=PINE_DARK,
                                      font=("Segoe UI Semibold", 10), padx=14, pady=9)
        self.overall_label.pack(side="right", anchor="n", pady=(10, 0))

        actions = ttk.Frame(outer, style="Panel.TFrame", padding=16)
        actions.pack(fill="x", pady=(18, 12))
        ttk.Label(actions, text="Điều khiển project", style="Section.TLabel").grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 11))
        self.full_start_button = ttk.Button(actions, text="▶  Chạy AI + backend", style="Accent.TButton", command=self.start_full_demo)
        self.full_start_button.grid(row=1, column=0, padx=(0, 7), sticky="ew")
        self.start_button = ttk.Button(actions, text="Bật backend", command=self.start_project)
        self.start_button.grid(row=1, column=1, padx=7, sticky="ew")
        self.stop_button = ttk.Button(actions, text="■  Dừng backend", command=self.stop_project)
        self.stop_button.grid(row=1, column=2, padx=7, sticky="ew")
        self.restart_button = ttk.Button(actions, text="↻  Restart backend", command=self.restart_project)
        self.restart_button.grid(row=1, column=3, padx=7, sticky="ew")
        self.full_stop_button = ttk.Button(actions, text="Tắt full demo", command=self.stop_full_demo)
        self.full_stop_button.grid(row=1, column=4, padx=(7, 0), sticky="ew")
        for col in range(5):
            actions.columnconfigure(col, weight=1)

        note = (
            "Chạy AI + backend sẽ mở LM Studio, bật API, nạp Gemma vào GPU rồi khởi động các dịch vụ project. "
            "Bật backend chỉ khởi động PostgreSQL, Qdrant, embedding, API, admin/worker và reranker. "
            "Không thao tác nào chạy khi vừa mở form. Tắt full demo sẽ gỡ Gemma và tắt LM Studio API; Qdrant vẫn chạy vì chưa có quy trình dừng an toàn."
        )
        self.action_note_label = ttk.Label(actions, text=note, style="PanelMuted.TLabel", wraplength=1040, justify="left")
        self.action_note_label.grid(
            row=2, column=0, columnspan=5, sticky="w", pady=(11, 0)
        )
        self.progress = ttk.Progressbar(actions, mode="indeterminate")
        self.progress.grid(row=3, column=0, columnspan=5, sticky="ew", pady=(10, 0))
        self.progress.grid_remove()
        self.action_feedback_var = tk.StringVar(value="Sẵn sàng · chọn thao tác để bắt đầu.")
        self.action_feedback_label = tk.Label(
            actions, textvariable=self.action_feedback_var, bg=PANEL, fg=MUTED,
            font=("Segoe UI", 9), anchor="w", wraplength=1040, justify="left",
        )
        self.action_feedback_label.grid(row=4, column=0, columnspan=5, sticky="ew", pady=(7, 0))

        status_panel = ttk.Frame(outer, style="Panel.TFrame", padding=(16, 13, 16, 14))
        status_panel.pack(fill="both", expand=True)
        status_head = ttk.Frame(status_panel, style="Panel.TFrame")
        status_head.pack(fill="x", pady=(0, 9))
        ttk.Label(status_head, text="Thành phần", style="Section.TLabel").pack(side="left")
        self.sampled_var = tk.StringVar(value="")
        ttk.Label(status_head, textvariable=self.sampled_var, style="PanelMuted.TLabel").pack(side="right")
        self.refresh_button = ttk.Button(status_head, text="⟳  Cập nhật", command=self.refresh_status)
        self.refresh_button.pack(side="right", padx=(0, 12))

        columns = ("service", "port", "state", "detail")
        self.table = ttk.Treeview(status_panel, columns=columns, show="headings", selectmode="browse")
        self.table.heading("service", text="DỊCH VỤ")
        self.table.heading("port", text="CỔNG")
        self.table.heading("state", text="TRẠNG THÁI")
        self.table.heading("detail", text="CHI TIẾT")
        self.table.column("service", width=180, minwidth=125, stretch=False)
        self.table.column("port", width=75, minwidth=60, anchor="center", stretch=False)
        self.table.column("state", width=180, minwidth=145, stretch=False)
        self.table.column("detail", width=500, minwidth=220, stretch=False)
        self.table.tag_configure("good", foreground=GREEN)
        self.table.tag_configure("warn", foreground=AMBER)
        self.table.tag_configure("bad", foreground=RED)
        self.table.tag_configure("muted", foreground=GRAY)
        self.table.pack(fill="both", expand=True)
        self.table.bind("<Configure>", self._fit_table_columns, add="+")

        lm_panel = ttk.Frame(outer, style="Panel.TFrame", padding=(16, 12, 16, 12))
        lm_panel.pack(fill="x", pady=(12, 12))
        lm_copy = ttk.Frame(lm_panel, style="Panel.TFrame")
        lm_copy.pack(fill="x")
        ttk.Label(lm_copy, text="LM Studio · Model RAG", style="Section.TLabel").pack(anchor="w")
        ttk.Label(lm_copy, text=f"{LLM_MODEL_ID} · GPU tối đa · context {LLM_CONTEXT_LENGTH} · nạp/gỡ theo nút bấm",
                  style="PanelMuted.TLabel").pack(anchor="w", pady=(3, 7))
        self.model_state_var = tk.StringVar(value="Trạng thái model: chưa kiểm tra")
        ttk.Label(lm_copy, textvariable=self.model_state_var, style="PanelMuted.TLabel").pack(anchor="w", pady=(0, 9))
        lm_buttons = ttk.Frame(lm_panel, style="Panel.TFrame")
        lm_buttons.pack(fill="x")
        self.lms_open_button = ttk.Button(lm_buttons, text="Mở LM Studio", command=self.open_lm_studio)
        self.lms_open_button.pack(side="left", padx=(0, 7))
        self.lms_start_button = ttk.Button(lm_buttons, text="Bật API", command=lambda: self._run_lms("start"))
        self.lms_start_button.pack(side="left", padx=7)
        self.model_load_button = ttk.Button(lm_buttons, text="Nạp model", style="Accent.TButton", command=self.load_model)
        self.model_load_button.pack(side="left", padx=7)
        self.model_unload_button = ttk.Button(lm_buttons, text="Gỡ khỏi VRAM", command=self.unload_model)
        self.model_unload_button.pack(side="left", padx=7)
        self.model_check_button = ttk.Button(lm_buttons, text="Kiểm tra model", command=self.check_model)
        self.model_check_button.pack(side="left", padx=7)
        self.lms_stop_button = ttk.Button(lm_buttons, text="Tắt API", command=lambda: self._run_lms("stop"))
        self.lms_stop_button.pack(side="left", padx=(7, 0))
        self.lm_feedback_var = tk.StringVar(value="Sẵn sàng · model chỉ được nạp/gỡ khi bạn bấm nút.")
        self.lm_feedback_label = tk.Label(
            lm_panel, textvariable=self.lm_feedback_var, bg=PANEL, fg=MUTED,
            font=("Segoe UI", 9), anchor="w", wraplength=1040, justify="left",
        )
        self.lm_feedback_label.pack(fill="x", pady=(9, 0))

        footer = ttk.Frame(outer)
        footer.pack(fill="x")
        ttk.Button(footer, text="Mở trang quản trị tài liệu", command=self.open_admin).pack(side="left")
        ttk.Button(footer, text="Mở thư mục log", command=self.open_logs).pack(side="left", padx=(8, 0))
        ttk.Button(footer, text="Mở thư mục project", command=self.open_project).pack(side="left", padx=(8, 0))
        ttk.Label(footer, text="Đóng form không dừng các dịch vụ đang chạy.", style="Muted.TLabel").pack(side="right")

        log_panel = ttk.Frame(outer, style="Panel.TFrame", padding=(12, 9, 12, 8))
        log_panel.pack(fill="x", pady=(12, 0))
        ttk.Label(log_panel, text="Nhật ký thao tác", style="Section.TLabel").pack(anchor="w", pady=(0, 5))
        self.log_box = tk.Text(log_panel, height=4, wrap="word", bg="#F9F8F3", fg=INK, relief="flat",
                               font=("Consolas", 9), padx=8, pady=6, state="disabled")
        self.log_box.pack(fill="x")
        self._append_log("Mở form không tự mở LM Studio, không nạp model và không khởi động project.")

    def _resize_scroll_content(self, event) -> None:
        self.scroll_canvas.itemconfigure(self.content_window, width=event.width)
        wraplength = max(520, event.width - 72)
        for label in (self.action_note_label, self.action_feedback_label, self.lm_feedback_label):
            label.configure(wraplength=wraplength)

    def _update_scroll_region(self, _event=None) -> None:
        self.scroll_canvas.configure(scrollregion=self.scroll_canvas.bbox("all"))

    def _scroll_with_mousewheel(self, event):
        if event.delta:
            units = int(-event.delta / 120)
            if units == 0:
                units = -1 if event.delta > 0 else 1
            self.scroll_canvas.yview_scroll(units, "units")
            return "break"
        return None

    def _fit_table_columns(self, _event=None) -> None:
        available = self.table.winfo_width() - 4
        if available < 100:
            return
        columns = ("service", "port", "state", "detail")
        minimums = (125, 60, 145, 220)
        ratios = (0.19, 0.08, 0.20, 0.53)
        widths = [max(minimum, int(available * ratio)) for minimum, ratio in zip(minimums, ratios)]
        overflow = max(0, sum(widths) - available)
        for index in (3, 0, 2, 1):
            reduction = min(overflow, widths[index] - minimums[index])
            widths[index] -= reduction
            overflow -= reduction
        for column, width in zip(columns, widths):
            self.table.column(column, width=width)

    def _set_action_buttons(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        for button in (self.full_start_button, self.start_button, self.stop_button, self.restart_button,
                       self.full_stop_button, self.refresh_button, self.lms_open_button,
                       self.lms_start_button, self.lms_stop_button, self.model_load_button,
                       self.model_unload_button, self.model_check_button):
            button.configure(state=state)

    def _append_log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", f"[{timestamp}] {message.rstrip()}\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _begin_action(self, label: str, operation) -> None:
        if self.action_busy:
            return
        self.action_busy = True
        self._set_action_buttons(False)
        self.progress.grid()
        self.progress.start(12)
        self.overall_var.set(f"Đang thực hiện: {label}…")
        self.overall_label.configure(bg="#F2E7CF", fg=AMBER)
        self.action_feedback_var.set(f"Đang chạy · {label}…")
        self.action_feedback_label.configure(fg=AMBER)
        if self._is_lm_action(label):
            self.lm_feedback_var.set(f"Đang chạy · {label}…")
            self.lm_feedback_label.configure(fg=AMBER)
        self._append_log(f"Bắt đầu · {label}")

        def runner() -> None:
            try:
                output = operation()
                model_state = None
                if isinstance(output, tuple) and len(output) == 2 and (output[1] is None or isinstance(output[1], tuple)):
                    output, model_state = output
                self.events.put(("action_done", label, True, str(output), model_state))
            except Exception as exc:  # forwarded to the UI thread
                self.events.put(("action_done", label, False, str(exc), None))

        threading.Thread(target=runner, name="project-action", daemon=True).start()

    @staticmethod
    def _is_lm_action(label: str) -> bool:
        return any(word in label.casefold() for word in ("lm studio", "model", "chạy ai"))

    @staticmethod
    def _result_summary(output: str, success: bool) -> str:
        lines = [line.strip() for line in output.splitlines() if line.strip()]
        if not success:
            summary = lines[-1] if lines else "Xem nhật ký thao tác để biết chi tiết."
        else:
            summary = lines[-1] if lines else "Thao tác đã hoàn tất."
        return summary if len(summary) <= 180 else summary[:177] + "…"

    def start_project(self) -> None:
        def operation() -> str:
            result = run_powershell(START_SCRIPT)
            output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
            if result.returncode:
                raise RuntimeError(output or f"start-project.ps1 kết thúc với mã {result.returncode}.")
            return output or "Đã gửi lệnh khởi động project."
        self._begin_action("Bật backend (không nạp LLM)", operation)

    def start_full_demo(self) -> None:
        def operation() -> str:
            model_output, model_state = load_rag_model()
            result = run_powershell(START_SCRIPT, timeout=900)
            backend_output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
            if result.returncode:
                raise RuntimeError(backend_output or f"start-project.ps1 kết thúc với mã {result.returncode}; model vẫn đang được nạp.")
            detail = "\n".join(part for part in (model_output, backend_output, "AI và backend đã được khởi động.") if part)
            return detail, model_state
        self._begin_action("Chạy AI + backend", operation)

    def stop_project(self) -> None:
        def operation() -> str:
            result = run_powershell(STOP_SCRIPT, ("-Confirm:$false",), timeout=1200)
            output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
            if result.returncode:
                raise RuntimeError(output or f"stop-project.ps1 kết thúc với mã {result.returncode}.")
            return output or "Đã gửi yêu cầu dừng an toàn."
        self._begin_action("Dừng backend an toàn", operation)

    def stop_full_demo(self) -> None:
        def operation() -> tuple[str, tuple[str, str] | None]:
            result = run_powershell(STOP_SCRIPT, ("-Confirm:$false",), timeout=1200)
            backend_output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
            if result.returncode:
                raise RuntimeError(backend_output or f"stop-project.ps1 kết thúc với mã {result.returncode}.")

            if not lm_studio_is_running() and not tcp_listening(1234):
                return backend_output + "\nLM Studio/API đã tắt; không có model cần gỡ.", None

            loaded, detail = query_loaded_model()
            if loaded is None:
                raise RuntimeError(backend_output + "\nKhông xác minh được model trong LM Studio; đã dừng backend nhưng giữ nguyên API AI.")
            if loaded:
                unload = run_lms_command(("unload", LLM_MODEL_ID), timeout=180)
                unload_output = "\n".join(part.strip() for part in (unload.stdout, unload.stderr) if part.strip())
                if unload.returncode:
                    raise RuntimeError(backend_output + "\n" + (unload_output or "Không gỡ được model; LM Studio API vẫn được giữ nguyên."))
                detail = f"Đã gỡ {LLM_MODEL_ID} khỏi bộ nhớ."
            else:
                detail = f"{LLM_MODEL_ID} vốn chưa được nạp."

            api_output = run_lms_server("stop") if tcp_listening(1234) else "LM Studio API đã tắt."
            return "\n".join(part for part in (backend_output, detail, api_output) if part), ("unloaded", detail)
        self._begin_action("Tắt full demo và gỡ model", operation)

    def restart_project(self) -> None:
        def operation() -> str:
            result = run_powershell(RESTART_SCRIPT, ("-Confirm:$false",), timeout=1500)
            output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
            if result.returncode:
                raise RuntimeError(output or f"restart-project.ps1 kết thúc với mã {result.returncode}.")
            return output or "Đã hoàn tất lệnh khởi động lại project."
        self._begin_action("Khởi động lại project", operation)

    def _run_lms(self, action: str) -> None:
        label = "Bật LM Studio API" if action == "start" else "Tắt LM Studio API"
        operation = ensure_lm_studio_api if action == "start" else lambda: run_lms_server("stop")
        self._begin_action(label, operation)

    def open_lm_studio(self) -> None:
        self._begin_action("Mở LM Studio", open_lm_studio_application)

    def load_model(self) -> None:
        self._begin_action("Nạp model RAG vào GPU", load_rag_model)

    def unload_model(self) -> None:
        self._begin_action("Gỡ model RAG khỏi VRAM", unload_rag_model)

    def check_model(self) -> None:
        def operation():
            loaded, detail = query_loaded_model()
            if loaded is None:
                return detail, ("not_checked", detail)
            state = "loaded" if loaded else "unloaded"
            return detail, (state, detail)
        self._begin_action("Kiểm tra model đang nạp", operation)

    def refresh_status(self, silent: bool = False) -> None:
        if self.status_busy or self.action_busy or self._closing:
            return
        self.status_busy = True
        if not silent:
            self.overall_var.set("Đang cập nhật trạng thái…")

        def runner() -> None:
            try:
                result = run_powershell(STATUS_SCRIPT, timeout=60)
                payload = parse_status_output(result.stdout)
                self.events.put(("status_done", payload, result.returncode, result.stderr))
            except Exception as exc:
                self.events.put(("status_error", str(exc)))

        threading.Thread(target=runner, name="project-status", daemon=True).start()

    def _schedule_refresh(self) -> None:
        if not self._closing:
            self.refresh_status(silent=True)
            self.after(8000, self._schedule_refresh)

    def _render_status(self, payload: dict) -> None:
        for item in self.table.get_children():
            self.table.delete(item)
        services = {entry.get("service"): entry for entry in payload.get("services", [])}
        order = ("backend-api", "document-admin", "admin-worker", "embedding", "reranker", "postgresql", "qdrant", "lm-studio")
        for service in order:
            item = services.get(service)
            if not item:
                continue
            raw_state = str(item.get("state", "unknown"))
            state_label = STATE_LABELS.get(raw_state, raw_state)
            port = item.get("port")
            port_text = str(port) if port not in (None, "") else "—"
            detail = str(item.get("detail", ""))
            if service == "lm-studio" and raw_state == "listening":
                detail = "API đang mở ở localhost; trạng thái model không bị truy vấn để tránh tự đánh thức LM Studio."
            tag = "good" if raw_state in ("healthy", "running", "listening", "disabled") else (
                "muted" if raw_state in ("stopped", "not_configured") else
                "bad" if raw_state in ("unsafe_bind", "stale_or_wrong", "unhealthy", "invalid_config") else "warn"
            )
            self.table.insert("", "end", values=(SERVICE_LABELS.get(service, service), port_text, state_label, detail), tags=(tag,))

        model_state, model_detail = self.model_state
        self.model_state_var.set(f"Trạng thái model: {STATE_LABELS.get(model_state, model_state)}")
        model_tag = "good" if model_state == "loaded" else ("muted" if model_state in ("unloaded", "not_checked") else "warn")
        self.table.insert(
            "", "end",
            values=(f"Model RAG · {LLM_MODEL_ID}", "VRAM", STATE_LABELS.get(model_state, model_state), model_detail),
            tags=(model_tag,),
        )

        sampled = payload.get("sampled_at")
        self.sampled_var.set(f"Cập nhật: {sampled}" if sampled else "")
        raw_states = {str(item.get("state", "unknown")) for item in services.values()}
        if raw_states and raw_states.issubset({"stopped", "disabled", "not_configured"}):
            self.overall_var.set("Project đang dừng")
            self.overall_label.configure(bg="#E9E8E2", fg=GRAY)
        elif payload.get("overall") == "services_present":
            self.overall_var.set("Các dịch vụ đã có mặt")
            self.overall_label.configure(bg="#E1EFE3", fg=GREEN)
        else:
            self.overall_var.set("Có dịch vụ cần kiểm tra")
            self.overall_label.configure(bg="#F2E7CF", fg=AMBER)

    def _poll_events(self) -> None:
        if self._closing:
            return
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "status_done":
                    _, payload, _returncode, stderr = event
                    self.status_busy = False
                    self._render_status(payload)
                    if stderr.strip():
                        self._append_log(stderr.strip())
                elif kind == "status_error":
                    self.status_busy = False
                    self.overall_var.set("Không đọc được trạng thái")
                    self.overall_label.configure(bg="#F6E4DF", fg=RED)
                    self._append_log(f"Lỗi trạng thái · {event[1]}")
                elif kind == "action_done":
                    _, label, success, output, model_state = event
                    self.action_busy = False
                    self.progress.stop()
                    self.progress.grid_remove()
                    self._set_action_buttons(True)
                    if model_state is not None:
                        self.model_state = model_state
                    result_prefix = "Hoàn tất" if success else "Thất bại"
                    summary = self._result_summary(output, success)
                    feedback = f"{result_prefix} · {label} — {summary}"
                    self.action_feedback_var.set(feedback)
                    self.action_feedback_label.configure(fg=GREEN if success else RED)
                    if self._is_lm_action(label):
                        self.lm_feedback_var.set(feedback)
                        self.lm_feedback_label.configure(fg=GREEN if success else RED)
                    self._append_log(("Hoàn tất" if success else "Thất bại") + f" · {label}")
                    if output:
                        for line in output.splitlines()[-14:]:
                            self._append_log(line)
                    if not success:
                        self.overall_var.set(f"Thao tác lỗi: {label}")
                        self.overall_label.configure(bg="#F6E4DF", fg=RED)
                    self.model_state_var.set(f"Trạng thái model: {STATE_LABELS.get(self.model_state[0], self.model_state[0])}")
                    self.refresh_status(silent=True)
        except queue.Empty:
            pass
        self.after(100, self._poll_events)

    def open_admin(self) -> None:
        webbrowser.open(ADMIN_URL)
        self._append_log(f"Mở trang quản trị · {ADMIN_URL}")

    def open_logs(self) -> None:
        RUNTIME.mkdir(parents=True, exist_ok=True)
        os.startfile(str(RUNTIME))

    def open_project(self) -> None:
        os.startfile(str(APP_ROOT))

    def _close(self) -> None:
        self._closing = True
        self.destroy()


if __name__ == "__main__":
    ProjectManager().mainloop()
