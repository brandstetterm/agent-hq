#!/usr/bin/env python3
"""loop.py — the build loop as a state machine. Python >= 3.9, standard library only.

  loop.py start   <ID> [--flow feature|fast|bugfix|pr-maintenance]   the topic enters the flow's first step
  loop.py step    <ID> <node> [--wt DIR ...]   go on; refused unless the graph allows it. Leaving a gate step needs
                                               green gates for every worktree (--wt)
  loop.py where   [<ID>]                       current step, allowed next steps, instruction
  loop.py resume  <ID>                         the same, and this session takes the topic over; also from the topic's
                                               status.md when this machine has no state for it
  loop.py end     <ID>                         take the topic out of the loop
  loop.py check                                validate the graph (built-in plus .agent-hq/loop.toml)
  loop.py mermaid <ID> [--write]               the graph with the current step marked; --write puts loop.md into the
                                               topic's folder
  loop.py export                               JSON for the loop panel: steps, flows, topics with gates and PRs

State: .agent-hq/.state/loop/<ID>.json (step, flow, history, `sid` = the Claude session that moved it last).
Every move also sets `step` and the step's board column in the topic's status.md and refreshes the board; leaving a
step of the owner clears the open question (`waiting`).
Graph: process/loop.toml of the plugin, merged with the project's .agent-hq/loop.toml.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gates  # noqa: E402
import pr_watch  # noqa: E402
import topics as T  # noqa: E402

P = gates.P
GRAPH = Path(__file__).resolve().parent.parent / "process" / "loop.toml"
PROJECT_GRAPH = "loop.toml"
ID_RE = re.compile(r"[A-Z][A-Z0-9]*-\d{3,}")
NODE_KEYS = {"kind": str, "label": str, "do": str, "column": str, "next": list, "labels": dict, "signal": str, "handoff": bool, "on_red": list}
FLOW_KEYS = {"start": str, "skip": list}
KINDS = ("lead", "agent", "gate", "human", "end")
WRITERS = ("tests", "implement")  # steps that change code
PUSHED = ("pr", "ci")  # steps where the code is already on the remote


class LoopError(Exception):
    pass


# ---------------------------------------------------------------- graph

def load_graph(prof: Any = None) -> dict:
    """The built-in graph with the project's changes on top, checked."""
    graph = P.toml_loads(GRAPH.read_text(encoding="utf-8"))
    own = prof.project_root / P.PROFILE_DIR / PROJECT_GRAPH if prof is not None else None
    if own is not None and own.is_file():
        try:
            extra = P.toml_loads(own.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise LoopError(f"{own}: {e}") from e
        errors = [f"unknown table [{k}]" for k in extra if k not in ("nodes", "flows")]
        for table in ("nodes", "flows"):
            for name, values in extra.get(table, {}).items():
                graph[table][name] = {**graph[table].get(name, {}), **values}
        errors += graph_errors(graph)
        if errors:
            raise LoopError(f"{own}: " + "; ".join(errors))
    return graph


def graph_errors(graph: dict) -> list[str]:
    nodes, flows = graph["nodes"], graph["flows"]
    out: list[str] = []
    for table, keys in ((nodes, NODE_KEYS), (flows, FLOW_KEYS)):
        for name, n in table.items():
            out += [f"{name}: unknown or wrong key {k}" for k, v in n.items() if k not in keys or not isinstance(v, keys[k])]
    for name, n in nodes.items():
        out += [f"step {name}: {k} is missing" for k in ("kind", "label", "do", "next") if k not in n]
        if n.get("kind") not in KINDS:
            out.append(f"step {name}: kind must be one of: {', '.join(KINDS)}")
        if "column" in n and n["column"] not in T.COLUMNS:
            out.append(f"step {name}: column must be one of: {', '.join(T.COLUMNS)}")
        for s in [*n.get("next", []), *n.get("labels", {}), *n.get("on_red", [])]:
            if s not in nodes:
                out.append(f"step {name}: no step {s!r}")
    if out:
        return out
    for name, f in flows.items():
        skip = f.get("skip", [])
        out += [f"flow {name}: no step {s!r}" for s in [f.get("start"), *skip] if s not in nodes]
        if f.get("start") in skip:
            out.append(f"flow {name}: start is skipped")
    if out:
        return out
    for name, f in flows.items():
        sources = [n for n in WRITERS if n not in f.get("skip", [])]
        if f["start"] not in PUSHED:
            sources.append(f["start"])
        if any(reaches(graph, name, s, "pr") for s in sources):
            out.append(f"flow {name}: reaches the draft PR without a gate step")
    return out


def allowed(graph: dict, flow: str, node: str) -> list[str]:
    """Next steps of `node` in `flow`; a skipped step is replaced by its own next steps."""
    skip = set(graph["flows"][flow].get("skip", []))
    out: list[str] = []
    seen: set[str] = set()

    def walk(n: str) -> None:
        for s in graph["nodes"][n]["next"]:
            if s in seen:
                continue
            seen.add(s)
            if s in skip:
                walk(s)
            else:
                out.append(s)

    walk(node)
    return out


def reaches(graph: dict, flow: str, start: str, target: str) -> bool:
    """Is there a way from `start` to `target` that passes no gate step?"""
    todo, seen = [start], set()
    while todo:
        n = todo.pop()
        if n in seen or graph["nodes"][n]["kind"] == "gate":
            continue
        seen.add(n)
        todo += allowed(graph, flow, n)
    return target in seen


# ---------------------------------------------------------------- state

def read_state(prof: Any, tid: str) -> dict:
    try:
        return json.loads((prof.state_dir / "loop" / f"{tid}.json").read_text(encoding="utf-8"))
    except OSError:
        raise LoopError(f"{tid} is not in the loop: loop.py start {tid} [--flow …]") from None
    except ValueError as e:
        raise LoopError(f"{tid}: state unreadable ({e})") from e


def write_state(prof: Any, st: dict) -> None:
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")  # outside a session the last one stays
    if sid:
        st["sid"] = sid
    gates.write_json(prof.state_path("loop", f"{st['topic']}.json"), st)


def states(prof: Any) -> list[dict]:
    out = []
    for p in sorted((prof.state_dir / "loop").glob("*.json")):
        try:
            out.append(read_state(prof, p.stem))
        except LoopError:
            continue
    return out


def start(prof: Any, graph: dict, tid: str, flow: str) -> dict:
    if flow not in graph["flows"]:
        raise LoopError(f"unknown flow {flow!r}: {', '.join(graph['flows'])}")
    if (prof.state_dir / "loop" / f"{tid}.json").exists():
        raise LoopError(f"{tid} is already in the loop: loop.py resume {tid} (or end {tid} first)")
    node = graph["flows"][flow]["start"]
    st = {"topic": tid, "flow": flow, "node": node, "history": [{"node": node, "at": gates.stamp()}]}
    write_state(prof, st)
    return st


def step(prof: Any, graph: dict, tid: str, to: str, wts: list[str]) -> tuple[dict, list[str]]:
    """(new state, warnings)"""
    st = read_state(prof, tid)
    cur = known(graph, st)
    ok = allowed(graph, st["flow"], cur)
    if to not in ok:
        raise LoopError(f"{tid}: {cur} → {to} is not allowed. Allowed: {', '.join(ok) or '(end)'}")
    node, warnings = graph["nodes"][cur], []
    if node["kind"] == "gate" and to not in node.get("on_red", ["implement"]) and prof.enforce != "off":
        needs = bool(node.get("handoff"))
        problems = [] if wts else [f"leaving {cur} needs the worktree(s) of the topic: --wt <worktree> (one per work package)"]
        for wt in wts:
            green, why = gates.verdict(gates.toplevel(Path(wt)), needs, prof)
            if not green:
                problems.append(f"{wt}: {why}. First: gates.py run --wt {wt}{' --handoff' if needs else ''}")
        if problems and prof.enforce == "block":
            raise LoopError(f"{tid}: {cur} → {to} refused. " + " · ".join(problems))
        warnings = problems
    st["node"] = to
    st["history"].append({"node": to, "at": gates.stamp(), **({"wt": [str(Path(w).resolve()) for w in wts]} if wts else {})})
    write_state(prof, st)
    return st, warnings


def sync(prof: Any, graph: dict, st: dict, left: str = "") -> list[str]:
    """Step and column into the topic's status.md, then the views. Never stops a move: returns what went wrong."""
    node = graph["nodes"].get(st["node"], {})
    fields = {"flow": st["flow"], "step": st["node"], **({"column": node["column"]} if "column" in node else {})}
    if left and graph["nodes"].get(left, {}).get("kind") == "human":
        fields["waiting"] = ""
    try:
        T.require_migrated(prof.work_root)
        topic = T.find(prof.work_root, st["topic"])
        warning = T.claim(prof, topic.id)
        T.save(topic, **fields)
        T.write_views(prof.work_root, prof)
    except (T.TopicError, OSError) as e:
        return [f"status not updated: {e}"]
    return [warning] if warning else []


def from_status(prof: Any, graph: dict, tid: str) -> dict:
    """State of a topic that another machine moved, from its status.md."""
    try:
        topic = T.find(prof.work_root, tid)
    except T.TopicError:
        topic = None
    flow, node = (topic.text("flow"), topic.text("step")) if topic else ("", "")
    if not node or flow not in graph["flows"] or node not in graph["nodes"]:
        raise LoopError(f"{tid} is not in the loop: loop.py start {tid} [--flow …]")
    return {"topic": tid, "flow": flow, "node": node, "history": [{"node": node, "at": gates.stamp()}]}


def leave(prof: Any, tid: str) -> None:
    (prof.state_dir / "loop" / f"{tid}.json").unlink(missing_ok=True)
    try:
        topic = T.find(prof.work_root, tid)
        if topic.text("step"):
            T.save(topic, flow="", step="")
            T.write_views(prof.work_root, prof)
    except T.TopicError:
        pass  # archived, or a work root from before 0.5


def known(graph: dict, st: dict) -> str:
    if st["flow"] not in graph["flows"] or st["node"] not in graph["nodes"]:
        raise LoopError(f"{st['topic']} is at {st['flow']}/{st['node']}, which the graph no longer has: "
                        f"loop.py end {st['topic']}, then start it again")
    return st["node"]


def describe(prof: Any, graph: dict, st: dict) -> str:
    n = graph["nodes"][known(graph, st)]
    nxt = []
    for s in allowed(graph, st["flow"], st["node"]):
        label = n.get("labels", {}).get(s)
        nxt.append(f"{s} ({label})" if label else s)
    hint = pr_watch.hint(prof, st["topic"]) if st["node"] == "pr" else ""
    return (f"{st['topic']} [{st['flow']}] is at {n['label']} ({st['node']}, {n['kind']}): {n['do']}\n"
            f"  next: {', '.join(nxt) or '(end)'}" + (f"\n  ! {hint}" if hint else ""))


# ---------------------------------------------------------------- output

def mermaid(graph: dict, st: dict) -> str:
    skip = set(graph["flows"][st["flow"]].get("skip", []))
    names = [n for n in graph["nodes"] if n not in skip]
    ref = {n: "n_" + re.sub(r"\W", "_", n) for n in names}  # `end` alone is a Mermaid keyword
    shape = {"human": ("{{", "}}"), "gate": ("[/", "/]"), "end": ("([", "])")}
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        o, c = shape.get(graph["nodes"][n]["kind"], ("[", "]"))
        lines.append(f'  {ref[n]}{o}"{graph["nodes"][n]["label"]}"{c}')
    for n in names:
        labels = graph["nodes"][n].get("labels", {})
        lines += [f"  {ref[n]} -->{f'|{json.dumps(labels[s])}|' if s in labels else ''} {ref[s]}"
                  for s in allowed(graph, st["flow"], n)]
    lines += ["  classDef current fill:#ff5a36,color:#fff,stroke:#ff5a36", "  classDef visited fill:#e3f6f2,stroke:#10b39b"]
    done = sorted({ref[h["node"]] for h in st["history"] if h["node"] in ref and h["node"] != st["node"]})
    if done:
        lines.append(f"  class {','.join(done)} visited")
    return "\n".join([*lines, f"  class {ref[known(graph, st)]} current", "```"])


def topic_gates(prof: Any, st: dict) -> list[dict]:
    """Gate runs of the topic's worktrees: those of its history and every `<ID>-…` worktree with a run."""
    names = [Path(w).name for h in st["history"] for w in h.get("wt", [])]
    names += [p.stem for p in sorted((prof.state_dir / "gates").glob(f"{st['topic']}-*.json"))]
    return [run for name in dict.fromkeys(names) for run in gates.runs_of(prof, name)]


def export(prof: Any, graph: dict) -> dict:
    flows = {}
    for name, f in graph["flows"].items():
        names = [n for n in graph["nodes"] if n not in f.get("skip", [])]
        edges = [{"from": n, "to": s, "label": graph["nodes"][n].get("labels", {}).get(s, "")}
                 for n in names for s in allowed(graph, name, n)]
        flows[name] = {"start": f["start"], "skip": sorted(f.get("skip", [])), "nodes": names, "edges": edges}
    nodes = {k: {"kind": v["kind"], "label": v["label"], "do": v["do"], "signal": v.get("signal", "")}
             for k, v in graph["nodes"].items()}
    topics = [{**st, "gates": topic_gates(prof, st), "pr": pr_watch.view(prof, st["topic"])} for st in states(prof)]
    return {"nodes": nodes, "flows": flows, "topics": topics, "at": gates.stamp(), "stateDir": str(prof.state_dir)}


def topic_dir(prof: Any, tid: str) -> Path:
    hits = sorted(prof.work_root.glob(f"*/topics/{tid}-*"))
    if not hits:
        raise LoopError(f"no topic folder for {tid} in {prof.work_root}")
    return hits[0]


# ---------------------------------------------------------------- CLI

def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="loop.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("start", "step", "where", "resume", "end", "mermaid"):
        s = sub.add_parser(name)
        s.add_argument("id", nargs="?" if name == "where" else None)
        if name == "start":
            s.add_argument("--flow", default="feature")
        elif name == "step":
            s.add_argument("node")
            s.add_argument("--wt", action="append", default=[], help="worktree of the topic; repeat per work package")
        elif name == "mermaid":
            s.add_argument("--write", action="store_true")
    sub.add_parser("check")
    sub.add_parser("export")
    a = ap.parse_args(argv)
    if getattr(a, "id", None) and not ID_RE.fullmatch(a.id):
        ap.error(f"{a.id!r} is no topic ID (like B-014)")
    try:
        prof = gates.profile_for(Path.cwd())
        if prof is None:
            raise LoopError("no .agent-hq/profile.toml found — run /agent-hq:init")
        if a.cmd == "end":
            leave(prof, a.id)
            print(f"{a.id} left the loop")
            return 0
        graph = load_graph(prof)
        if a.cmd == "start":
            st = start(prof, graph, a.id, a.flow)
            for w in sync(prof, graph, st):
                print(f"! {w}")
            print(describe(prof, graph, st))
        elif a.cmd == "step":
            left = read_state(prof, a.id)["node"]
            st, warnings = step(prof, graph, a.id, a.node, a.wt)
            for w in [*warnings, *sync(prof, graph, st, left)]:
                print(f"! {w}")
            print(describe(prof, graph, st))
        elif a.cmd == "resume":
            here = (prof.state_dir / "loop" / f"{a.id}.json").exists()
            st = read_state(prof, a.id) if here else from_status(prof, graph, a.id)
            write_state(prof, st)
            print(describe(prof, graph, st))
        elif a.cmd == "where":
            found = [read_state(prof, a.id)] if a.id else states(prof)
            print("\n".join(describe(prof, graph, st) for st in found) or "no topics in the loop")
        elif a.cmd == "check":
            print(f"graph ok: {len(graph['nodes'])} steps, flows {', '.join(graph['flows'])}")
        elif a.cmd == "mermaid":
            text = mermaid(graph, read_state(prof, a.id)) + "\n"
            if a.write:
                out = topic_dir(prof, a.id) / "loop.md"
                out.write_text(f"# Loop {a.id}\n\n_Generated by loop.py, do not edit._\n\n{text}", encoding="utf-8")
                print(f"wrote {out}")
            else:
                print(text, end="")
        else:
            print(json.dumps(export(prof, graph), ensure_ascii=False))
    except (LoopError, gates.GateError, P.ProfileError) as e:
        print(f"loop: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
