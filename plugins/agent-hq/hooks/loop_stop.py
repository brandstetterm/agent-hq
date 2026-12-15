#!/usr/bin/env python3
"""agent-hq Stop hook: a lead ends its turn only at a declared stop. Python >= 3.9, standard library only.

Declared stops: the final message names USER INPUT REQUIRED, REVIEW READY or WORKING, or every topic of this session
rests at a step of the owner (decision round, draft PR) or at the end of the loop. Otherwise the stop is blocked once,
with the topics' current steps as the reason. A second stop in a row (`stop_hook_active`) always passes, so it never
loops. Only topics this session moved last count (`sid`, see loop.py); sessions without topics never notice the hook.
Profile [loop] enforce: block (default) · warn (a notice to the owner, the turn ends) · off.
Fails open: any internal error lets the turn end.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

SIGNAL = re.compile(r"\b(USER INPUT REQUIRED|REVIEW READY|WORKING)\b")


def decide(event: dict, prof: Any = None) -> Optional[dict]:
    """The hook's answer, or None to let the turn end."""
    sid = event.get("session_id")
    if event.get("stop_hook_active") or not sid or SIGNAL.search(event.get("last_assistant_message") or ""):
        return None
    import gates
    import loop
    start = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or "."
    prof = prof or gates.profile_for(Path(start))
    if prof is None or prof.enforce == "off":
        return None
    own = [st for st in loop.states(prof) if st.get("sid") == sid]
    if not own:
        return None
    graph = loop.load_graph(prof)
    busy = [st for st in own if graph["nodes"].get(st["node"], {}).get("kind") in ("lead", "agent", "gate")]
    if not busy:
        return None
    where = "\n".join(loop.describe(prof, graph, st) for st in busy)
    gates.append_log(prof, "loop-stop.jsonl", {"sid": sid, "topics": [st["topic"] for st in busy]})
    if prof.enforce == "warn":
        return {"systemMessage": f"agent-hq: the turn ended in the middle of a step.\n{where}"}
    return {"decision": "block", "reason": (
        "agent-hq loop: the turn ends without a stop line. Either go on with the next step (loop.py step <ID> <node>), "
        "or stop on purpose and end with USER INPUT REQUIRED, REVIEW READY or WORKING plus the reason.\n" + where)}


def main() -> int:
    try:
        out = decide(json.loads(sys.stdin.read() or "{}"))
    except Exception as e:  # fail open
        print(f"agent-hq loop: internal error, letting the turn end ({e})", file=sys.stderr)
        return 0
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
