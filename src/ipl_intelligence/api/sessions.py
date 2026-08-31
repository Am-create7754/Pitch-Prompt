"""Session-local conversation context for the API (this phase's requirement 9):
"session-local context is enough... no Redis/database-backed conversation system is
necessary yet." A process-lifetime, in-memory dict keyed by a server-generated
`session_id` -- exactly one `ai.session.ConversationSession` per browser tab's
conversation, never persisted across a server restart, never shared between users
beyond the id they were handed.
"""

from __future__ import annotations

import threading
import uuid

from ipl_intelligence.ai.session import ConversationSession

_sessions: dict[str, ConversationSession] = {}
_lock = threading.Lock()


def new_session_id() -> str:
    return uuid.uuid4().hex


def get_or_create(session_id: str | None) -> tuple[str, ConversationSession]:
    """Returns `(session_id, session)` -- a fresh id/session if `session_id` is
    `None` or unknown (never an error: an unknown id just starts a new session,
    since a stale id from a restarted server is not a client mistake worth
    rejecting)."""
    with _lock:
        if session_id and session_id in _sessions:
            return session_id, _sessions[session_id]
        new_id = session_id or new_session_id()
        session = ConversationSession()
        _sessions[new_id] = session
        return new_id, session
