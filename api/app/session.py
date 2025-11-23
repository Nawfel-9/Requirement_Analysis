from pathlib import Path
from .config import config

def _safe(name: str | None) -> str:
    if not name:
        return "default"
    return "".join(c for c in name if c.isalnum() or c in "-_")[:64] or "default"

def get_session_dir(session_id: str | None) -> Path:
    base = Path(config.storage_dir) / "sessions" / _safe(session_id)
    base.mkdir(parents=True, exist_ok=True)
    return base

def get_conversation_dir(session_id: str | None, conversation_id: str | None) -> Path:
    base = get_session_dir(session_id) / "conversations" / _safe(conversation_id)
    base.mkdir(parents=True, exist_ok=True)
    return base

