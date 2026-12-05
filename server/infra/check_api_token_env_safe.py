"""Compare the listening API process token to ignored .env without revealing it."""
from __future__ import annotations

from pathlib import Path
import json

import psutil
from dotenv import dotenv_values


server = Path(__file__).resolve().parents[1]
file_value = (dotenv_values(server / ".env").get("LM_STUDIO_API_TOKEN") or "").strip()
port = 8765

try:
    listener_pids = sorted({
        connection.pid
        for connection in psutil.net_connections(kind="inet")
        if connection.pid is not None
        and connection.status == psutil.CONN_LISTEN
        and connection.laddr.port == port
    })
except psutil.Error as exc:
    print(json.dumps({
        "dotenv_has_token": bool(file_value),
        "dotenv_token_length": len(file_value),
        "listener_inspection_error_type": type(exc).__name__,
        "api_listeners": [],
    }, ensure_ascii=True))
    raise SystemExit(2)

listeners = []
for pid in listener_pids:
    try:
        process = psutil.Process(pid)
        process_value = (process.environ().get("LM_STUDIO_API_TOKEN") or "").strip()
        listeners.append({
            "pid": pid,
            "process": process.name(),
            "process_env_has_token": bool(process_value),
            "process_env_matches_dotenv": process_value == file_value,
            "process_env_token_length": len(process_value),
        })
    except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
        listeners.append({"pid": pid, "inspection_error": True})

print(json.dumps({
    "dotenv_has_token": bool(file_value),
    "dotenv_token_length": len(file_value),
    "api_port": port,
    "api_listeners": listeners,
}, ensure_ascii=True))
