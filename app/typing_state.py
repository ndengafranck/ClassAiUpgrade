"""
Tracks "who's currently typing" per class, for the group chat's live
typing indicator.

This is intentionally in-memory (a plain dict), not stored in the database:
typing presence is throwaway, second-to-second data -- writing it to the DB
on every keystroke would be wasteful and slow. A short TTL (TYPING_TTL_SECONDS)
means a stale entry (e.g. someone closed the tab mid-type) disappears on its
own within a few seconds, no explicit "stopped typing" signal required.

Caveat worth knowing: this only works correctly with a single running
worker process. Render's free tier runs one instance by default, so this
is fine as-is. If this app is ever scaled to multiple workers/dynos, this
in-memory dict would need to move to something shared across processes
(e.g. Redis) since each worker would otherwise have its own separate view
of who's typing.
"""
import time

TYPING_TTL_SECONDS = 4

# {classroom_id: {user_id: (name, last_seen_timestamp)}}
_typing_state: dict[int, dict[int, tuple[str, float]]] = {}


def mark_typing(classroom_id: int, user_id: int, name: str) -> None:
    _typing_state.setdefault(classroom_id, {})[user_id] = (name, time.time())


def get_typing_names(classroom_id: int, exclude_user_id: int) -> list[str]:
    """Returns display names of everyone typing in this class right now,
    excluding the given user (you don't need to see your own indicator)."""
    entries = _typing_state.get(classroom_id, {})
    now = time.time()
    names = []
    stale = []
    for uid, (name, last_seen) in entries.items():
        if now - last_seen > TYPING_TTL_SECONDS:
            stale.append(uid)
        elif uid != exclude_user_id:
            names.append(name)
    for uid in stale:
        entries.pop(uid, None)
    return names
