#!/usr/bin/env python3
"""OpenTutor — Zero-dependency adaptive learning harness engine.

Implements OpenTutor's deterministic state and knowledge-graph machinery in pure Python 3 stdlib:
  - Adaptive teaching & calibration session state machine (probe -> plan -> teach)
    supporting multi-modal teaching beats (`session teach`: exposition, visual-model,
    worked-example, demonstration, co-practice, inquiry, synthesis, dialogue) alongside
    pre-committed checks/prompts (`session pose` / `session answer`), metacognitive
    calibration & hypercorrection detection, derived plan-node verification state,
    ancestor-aware advancement & fluency-illusion advisories, spaced warm-reactivation
    on resume, and disk-backed extraction context.
  - Bracket/quote-aware Mermaid DAG plan parser, cycle detector, structural
    analyzer, topological layer builder, and terminal-friendly ASCII/Unicode
    renderer.
  - Practice session state machine (recall / discrimination / composition),
    single-active-problem gate, hint-ladder tracking (R0-R5), miss taxonomy with
    structural-repair advisories, ~85% optimal-challenge zone telemetry, confusable
    graph-neighbor suggestions, interleaving diagnostics, mode-parity fresh-surface
    retest queue, and stream-selection recommender.
  - Append-only JSONL knowledge graph (propositions + joint-premise reasoning
    chains), birth-source clustering, multilingual word + stem-ngram + CJK
    BM25 candidate search for identity auditing, deterministic merge, and
    cycle-safe order-independent chain simplification (prefer-fewest-premises
    + strict ancestry-cover).
  - Proposition-level spaced-recall cue scheduler using FSRS-6 with cue
    rotation, leech detection, and cue management.
  - Read-only `doctor` integrity diagnostics across sessions, graph, and review.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
import secrets
import sys
import tempfile
import unicodedata
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

FORMAT_VERSION = 1

# ─── Constants & Validation Regexes ──────────────────────────────────────────

HEADER_RE = re.compile(r"^(graph|flowchart)\s+(td|tb|lr|rl|bt)\s*$", re.IGNORECASE)
SLUG_RE = re.compile(r"^[a-z0-9]+([_-][a-z0-9]+)*$")
ARROW_AT_RE = re.compile(
    r"(?:-->|==>|-\.->)(?:\s*\|[^|\n]*\|)?|--\s+[^|\n>]+?\s*-->"
)
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
MC_LETTER_RE = re.compile(r"^(?:(?:option|choice|variant|вариант)\s+)?\(?([A-Za-z])\)?[.):]?$", re.IGNORECASE)

VALID_TEACH_VERDICTS = frozenset({"correct", "partial", "incorrect", "dont_know", "dismissed", "evaluated"})
TEACH_POSE_ROLES = ("predict", "check", "inquiry", "synthesis")
TEACH_METHODS = (
    "exposition",
    "visual-model",
    "worked-example",
    "demonstration",
    "co-practice",
    "inquiry",
    "synthesis",
    "dialogue",
)
DELIVERY_TEACH_METHODS = frozenset({"exposition", "visual-model", "worked-example", "demonstration"})
INTERACTIVE_TEACH_METHODS = frozenset({"co-practice", "inquiry", "synthesis", "dialogue"})
MASTERY_SIGNALS = ("solid", "developing", "fragile", "misconception")
HYPERCORRECTION_CONFIDENCE = 75
UNDERCONFIDENT_THRESHOLD = 60
WARM_REACTIVATION_HOURS = 4.0
PRACTICE_MODES = ("recall", "discrimination", "composition")
MODE_RANK = {m: idx for idx, m in enumerate(PRACTICE_MODES)}
PRACTICE_MODIFIERS = ("reverse", "discriminate", "probe-premises")
PRACTICE_OUTCOMES = ("solved", "solvedWithHints", "movedOn", "surrendered", "dismissed")
HINT_RUNGS = ("R0", "R1", "R2", "R3", "R4", "R5")
MISS_CLASSES = ("cue", "discrimination", "execution", "careless", "structural")

# Common English and Russian function words excluded from BM25
# (negations intentionally kept: not/no/never/without/не/нет/ни/без).
STOP_WORDS = frozenset(
    (
        # English
        "a an the and or of to in on at by for from with as is are was were be been being "
        "it its this that these those which who whose their them they we our you your "
        "can could may might must will would should has have had does do did "
        "such than then when where each every any all also into through "
        # Russian
        "и в во на с со к ко по из изо о об обо у от до для при что как это этот эта эти "
        "его её ее их или но а же ли бы то так все всё всех через между под над про уже "
        "еще ещё только лишь также тоже быть был была было были есть будет будут"
    ).split()
)

# Published FSRS-6 default parameters (21 weights, MIT-licensed ts-fsrs / open-spaced-repetition).
FSRS6_W = (
    0.212,
    1.2931,
    2.3065,
    8.2956,
    6.4133,
    0.8334,
    3.0194,
    0.001,
    1.8722,
    0.1666,
    0.796,
    1.4835,
    0.0614,
    0.2629,
    1.6483,
    0.6014,
    1.8729,
    0.5425,
    0.0912,
    0.0658,
    0.1542,
)
FSRS_RATINGS = {"again": 1, "hard": 2, "good": 3, "easy": 4}
LEARNING_STEPS_MIN = (1, 10)
RELEARNING_STEPS_MIN = (10,)
MAX_FSRS_INTERVAL_DAYS = 36500
LEECH_LAPSE_THRESHOLD = 4


# ─── Errors & Utilities ──────────────────────────────────────────────────────


class HarnessError(Exception):
    """Domain or validation error surfaced cleanly as JSON/text."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now(dt: datetime | None = None) -> str:
    d = dt or utc_now()
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(ts: str) -> datetime:
    if not isinstance(ts, str) or not ts.strip():
        raise HarnessError(f"Invalid ISO-8601 timestamp: {ts!r}")
    norm = ts.strip()
    if norm.endswith("Z"):
        norm = norm[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(norm)
    except ValueError as exc:
        raise HarnessError(f"Invalid ISO-8601 timestamp {ts!r}: {exc}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def validate_safe_id(value: str, label: str = "id") -> str:
    if not isinstance(value, str) or not value or not SAFE_ID_RE.match(value) or ".." in value:
        raise HarnessError(f"Invalid {label}: {value!r}")
    return value


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def source_id_for_path(file_path: str) -> str:
    norm = os.path.normpath(file_path.strip())
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:12]
    return f"src_{digest}"


def resolve_data_dir(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env_dir = os.environ.get("OPENTUTOR_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return (Path(xdg).expanduser() / "opentutor").resolve()
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            return (Path(local_app) / "opentutor").resolve()
    return (Path.home() / ".local" / "share" / "opentutor").resolve()


def read_json_file(path: Path, label: str) -> Any:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise HarnessError(f"Cannot read {label} ({path}): {exc}") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HarnessError(f"Corrupt JSON in {label} ({path.name}): {exc.msg} at line {exc.lineno}") from exc


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".jsonl", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            for rec in records:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def append_jsonl_batch(path: Path, records: list[dict[str, Any]]) -> None:
    if not records:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def read_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Read JSONL file, collecting warnings for any corrupt lines."""
    if not path.exists():
        return [], []
    records: list[dict[str, Any]] = []
    warnings: list[str] = []
    with open(path, "r", encoding="utf-8") as fh:
        for idx, raw in enumerate(fh, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                warnings.append(f"{path.name}:{idx}: malformed JSON ({exc.msg})")
                continue
            if not isinstance(obj, dict):
                warnings.append(f"{path.name}:{idx}: expected JSON object")
                continue
            records.append(obj)
    return records, warnings


def read_json_payload(json_arg: str | None, file_arg: str | None) -> Any:
    if json_arg is not None and file_arg is not None:
        raise HarnessError("Provide either --json or --file, not both.")
    if json_arg is not None:
        raw = json_arg
    elif file_arg is not None:
        try:
            raw = Path(file_arg).read_text(encoding="utf-8")
        except OSError as exc:
            raise HarnessError(f"Cannot read payload file {file_arg!r}: {exc}") from exc
    else:
        if sys.stdin.isatty():
            raise HarnessError("Expected JSON payload via --json, --file, or stdin.")
        raw = sys.stdin.read()
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HarnessError(f"Invalid JSON input: {exc}") from exc


def read_text_payload(text_arg: str | None, file_arg: str | None) -> str:
    if text_arg is not None and file_arg is not None:
        raise HarnessError("Provide either inline text or --file, not both.")
    if text_arg is not None:
        return text_arg
    if file_arg is not None:
        try:
            return Path(file_arg).read_text(encoding="utf-8")
        except OSError as exc:
            raise HarnessError(f"Cannot read text file {file_arg!r}: {exc}") from exc
    if sys.stdin.isatty():
        raise HarnessError("Expected text input via argument, --file, or stdin.")
    return sys.stdin.read()


def check_version(obj: dict[str, Any], label: str) -> None:
    if not isinstance(obj, dict):
        raise HarnessError(f"Corrupt {label}: expected JSON object.")
    ver = obj.get("version", 1)
    if isinstance(ver, bool) or not isinstance(ver, int) or ver < 1 or ver > FORMAT_VERSION:
        raise HarnessError(
            f"Unsupported {label} format version {ver!r} (this tool supports up to v{FORMAT_VERSION})."
        )


def validate_positive_int(value: int, name: str) -> int:
    if value < 1:
        raise HarnessError(f"`{name}` must be >= 1, got {value}.")
    return value


# ─── Mermaid Plan Parser, DAG Validator & ASCII Renderer ─────────────────────


def _split_mermaid_edges(line: str) -> list[str]:
    """Split a Mermaid edge chain on arrows outside brackets, parens, and quotes."""
    segments: list[str] = []
    seg_start = 0
    i = 0
    n = len(line)
    bracket_depth = 0
    paren_depth = 0
    in_quote: str | None = None

    while i < n:
        ch = line[i]
        if in_quote is not None:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue

        if ch in ('"', "'") and (bracket_depth > 0 or paren_depth > 0):
            in_quote = ch
            i += 1
            continue
        if ch == "[":
            bracket_depth += 1
            i += 1
            continue
        if ch == "]" and bracket_depth > 0:
            bracket_depth -= 1
            i += 1
            continue
        if ch == "(":
            paren_depth += 1
            i += 1
            continue
        if ch == ")" and paren_depth > 0:
            paren_depth -= 1
            i += 1
            continue

        if bracket_depth == 0 and paren_depth == 0:
            m = ARROW_AT_RE.match(line, i)
            if m:
                segments.append(line[seg_start:i])
                i = m.end()
                seg_start = i
                continue
        i += 1

    segments.append(line[seg_start:])
    return segments


def _strip_matching_quotes(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        return s[1:-1].strip()
    return s


def _parse_endpoint(text: str) -> tuple[str, str] | None:
    s = text.strip()
    if not s:
        return None
    m = re.match(r"^([^\s()\[\]{}]+)\s*(.*)$", s)
    if not m:
        return None
    node_id = m.group(1)
    rest = m.group(2).strip()
    if not rest:
        return node_id, ""

    # Support [Label], ["Quoted [label]"], ([Stadium]), (Rounded), ("Quoted rounded").
    if rest.startswith("([") and rest.endswith("])") and len(rest) >= 4:
        inner = rest[2:-2]
    elif rest.startswith("[") and rest.endswith("]") and len(rest) >= 2:
        inner = rest[1:-1]
        # Reject unquoted nested brackets like `a[foo] extra [bar]`.
        stripped_inner = inner.strip()
        is_quoted = len(stripped_inner) >= 2 and (
            (stripped_inner[0] == '"' and stripped_inner[-1] == '"')
            or (stripped_inner[0] == "'" and stripped_inner[-1] == "'")
        )
        if not is_quoted and ("[" in inner or "]" in inner):
            return None
    elif rest.startswith("(") and rest.endswith(")") and len(rest) >= 2:
        inner = rest[1:-1]
        stripped_inner = inner.strip()
        is_quoted = len(stripped_inner) >= 2 and (
            (stripped_inner[0] == '"' and stripped_inner[-1] == '"')
            or (stripped_inner[0] == "'" and stripped_inner[-1] == "'")
        )
        if not is_quoted and ("(" in inner or ")" in inner):
            return None
    else:
        return None

    return node_id, _strip_matching_quotes(inner)


def parse_mermaid_plan(mermaid: str) -> dict[str, Any]:
    """Parse & validate a Mermaid DAG plan block.

    Returns {"nodes": [{"id", "title"}], "edges": [{"from", "to"}], "layers": [[id, ...]]}.
    Raises HarnessError listing ALL problems with 1-based line numbers.
    """
    problems: list[str] = []
    lines = mermaid.splitlines()

    first = -1
    for i, raw in enumerate(lines):
        stripped = raw.strip()
        if stripped and not stripped.startswith("%%") and not stripped.startswith("```"):
            first = i
            break
    if first == -1:
        raise HarnessError(
            "The plan is empty — expected a `graph TD` block with nodes and `-->` requires-edges."
        )

    header = lines[first].strip()
    if not HEADER_RE.match(header):
        problems.append(
            f"line {first + 1}: expected header `graph TD` (or flowchart TD/TB/LR/RL/BT), got `{header}`."
        )

    nodes: dict[str, str] = {}
    edges: list[dict[str, str]] = []
    seen_edges: set[tuple[str, str]] = set()

    def register(node_id: str, label: str, line_no: int) -> None:
        if not SLUG_RE.match(node_id):
            problems.append(
                f"line {line_no}: node id `{node_id}` must be a lowercase slug "
                "(a-z, 0-9, joined by hyphens or underscores — e.g. `chain-rule-intuition`)."
            )
            return
        if node_id not in nodes:
            nodes[node_id] = label if label else node_id
        elif label and nodes[node_id] == node_id:
            nodes[node_id] = label

    for idx in range(first + 1, len(lines)):
        line = lines[idx].strip()
        line_no = idx + 1
        if not line or line.startswith("%%") or line.startswith("```"):
            continue
        if line.endswith(";"):
            line = line[:-1].rstrip()
            if not line:
                continue

        segments = _split_mermaid_edges(line)
        if len(segments) >= 2:
            endpoints: list[tuple[str, str]] = []
            ok_line = True
            for seg in segments:
                ep = _parse_endpoint(seg)
                if ep is None:
                    problems.append(
                        f"line {line_no}: cannot parse edge `{line}` — expected `a[Title] --> b[Title]`."
                    )
                    ok_line = False
                    break
                endpoints.append(ep)
            if ok_line:
                for nid, lbl in endpoints:
                    register(nid, lbl, line_no)
                for k in range(len(endpoints) - 1):
                    src_id = endpoints[k][0]
                    dst_id = endpoints[k + 1][0]
                    if src_id == dst_id:
                        problems.append(
                            f"line {line_no}: self-loop `{src_id} --> {dst_id}` — a node cannot require itself."
                        )
                        continue
                    if SLUG_RE.match(src_id) and SLUG_RE.match(dst_id):
                        edge_key = (src_id, dst_id)
                        if edge_key not in seen_edges:
                            seen_edges.add(edge_key)
                            edges.append({"from": src_id, "to": dst_id})
        else:
            ep = _parse_endpoint(line)
            if ep is None:
                hint = " (hint: use `-->` instead of `->`)" if "->" in line else ""
                problems.append(
                    f"line {line_no}: cannot parse `{line}` — use `slug[Title]` or `a --> b`{hint} "
                    "(subgraphs, styles, and classes are not supported)."
                )
                continue
            register(ep[0], ep[1], line_no)

    if problems:
        raise HarnessError("\n".join(problems))
    if not nodes:
        raise HarnessError("No nodes found — the plan needs at least one node.")

    # Kahn's topological sort + longest-path layering + cycle check.
    indeg: dict[str, int] = {nid: 0 for nid in nodes}
    children: dict[str, list[str]] = {nid: [] for nid in nodes}
    for e in edges:
        children[e["from"]].append(e["to"])
        indeg[e["to"]] += 1

    queue = deque([nid for nid, d in indeg.items() if d == 0])
    topo: list[str] = []
    depth: dict[str, int] = {nid: 0 for nid in nodes}
    while queue:
        u = queue.popleft()
        topo.append(u)
        for v in children[u]:
            depth[v] = max(depth[v], depth[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                queue.append(v)

    if len(topo) != len(nodes):
        cyclic = [nid for nid, d in indeg.items() if d > 0]
        raise HarnessError(
            "Cycle detected in plan DAG involving node(s): " + ", ".join(cyclic)
        )

    max_depth = max(depth.values(), default=0)
    layers: list[list[str]] = [[] for _ in range(max_depth + 1)]
    for nid in topo:
        layers[depth[nid]].append(nid)

    return {
        "nodes": [{"id": nid, "title": title} for nid, title in nodes.items()],
        "edges": edges,
        "layers": layers,
    }


def analyze_plan_structure(parsed: dict[str, Any]) -> dict[str, Any]:
    """Compute roots, sinks, and non-blocking structural warnings for a DAG plan."""
    node_ids = [n["id"] for n in parsed["nodes"]]
    parents: dict[str, list[str]] = {nid: [] for nid in node_ids}
    children: dict[str, list[str]] = {nid: [] for nid in node_ids}
    undirected: dict[str, set[str]] = {nid: set() for nid in node_ids}
    for e in parsed["edges"]:
        parents[e["to"]].append(e["from"])
        children[e["from"]].append(e["to"])
        undirected[e["from"]].add(e["to"])
        undirected[e["to"]].add(e["from"])

    roots = [nid for nid in node_ids if not parents[nid]]
    sinks = [nid for nid in node_ids if not children[nid]]
    warnings: list[str] = []

    if len(node_ids) > 1:
        isolated = [nid for nid in node_ids if not parents[nid] and not children[nid]]
        if isolated:
            warnings.append(
                f"Isolated node(s) with no requires-edges: {', '.join(isolated)}. Connect them or prune if off-path."
            )
        seen: set[str] = set()
        components = 0
        for nid in node_ids:
            if nid in seen:
                continue
            components += 1
            stack = [nid]
            while stack:
                cur = stack.pop()
                if cur in seen:
                    continue
                seen.add(cur)
                stack.extend(undirected[cur] - seen)
        if components > 1:
            warnings.append(
                f"Plan has {components} disconnected components — verify all branches converge toward the session goal."
            )

    if len(node_ids) > 10:
        warnings.append(
            f"Plan has {len(node_ids)} nodes — consider scoping a tighter milestone (3–8 nodes) so the session reaches a payoff click."
        )

    return {"roots": roots, "sinks": sinks, "warnings": warnings}


def plan_ancestors(plan: dict[str, Any], node_id: str) -> set[str]:
    """Return all prerequisite ancestor node IDs of `node_id` in `plan`."""
    parents: dict[str, list[str]] = defaultdict(list)
    for e in plan.get("edges", []):
        parents[e["to"]].append(e["from"])
    seen: set[str] = set()
    stack = list(parents.get(node_id, []))
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(parents.get(cur, []))
    return seen


def derive_plan_statuses(plan: dict[str, Any] | None, steps: list[dict[str, Any]]) -> dict[str, Any]:
    """Derive pairwise-disjoint current / visited / upcoming from non-dismissed teaching steps."""
    if not plan:
        return {"current": None, "visited": [], "upcoming": []}
    valid_ids = {n["id"] for n in plan["nodes"]}
    runs: list[str] = []
    for st in steps:
        if st.get("phase") != "teach" or st.get("status") == "dismissed":
            continue
        nid = st.get("node_id")
        if isinstance(nid, str) and nid in valid_ids:
            if not runs or runs[-1] != nid:
                runs.append(nid)
    current = runs[-1] if runs else None
    visited_set = set(runs[:-1]) - ({current} if current else set())
    visited = sorted(visited_set)
    upcoming = [
        n["id"] for n in plan["nodes"] if n["id"] != current and n["id"] not in visited_set
    ]
    return {"current": current, "visited": visited, "upcoming": upcoming}


def compute_node_stats(plan: dict[str, Any] | None, steps: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Summarize per-plan-node teaching beats, modalities, prompts, verdicts, and verification state."""
    if not plan:
        return {}
    stats: dict[str, dict[str, Any]] = {}
    for n in plan["nodes"]:
        stats[n["id"]] = {
            "steps": 0,
            "teachBeats": 0,
            "methods": {},
            "predicts": 0,
            "inquiries": 0,
            "checks": 0,
            "open": 0,
            "verdicts": {},
            "lastCheckVerdict": None,
            "lastMasterySignal": None,
            "verificationState": "upcoming",
        }
    for st in steps:
        if st.get("phase") != "teach" or st.get("status") == "dismissed":
            continue
        nid = st.get("node_id")
        if nid not in stats:
            continue
        rec = stats[nid]
        rec["steps"] += 1
        role = st.get("role")
        if role == "teach":
            rec["teachBeats"] += 1
            meth = st.get("method")
            if meth:
                rec["methods"][meth] = rec["methods"].get(meth, 0) + 1
            sig = st.get("masterySignal")
            if sig:
                rec["lastMasterySignal"] = sig
            ev = str(st.get("evidence", "")).strip()
            if sig == "misconception":
                rec["verificationState"] = "needs-repair"
            elif sig == "fragile":
                rec["verificationState"] = "developing"
            elif sig == "solid":
                if meth in INTERACTIVE_TEACH_METHODS or ev:
                    rec["verificationState"] = "verified"
                elif rec["verificationState"] in ("upcoming", "exposure-only"):
                    rec["verificationState"] = "developing"
            elif sig == "developing":
                if rec["verificationState"] != "verified":
                    rec["verificationState"] = "developing"
            elif meth in INTERACTIVE_TEACH_METHODS:
                if rec["verificationState"] in ("upcoming", "exposure-only"):
                    rec["verificationState"] = "developing"
            elif meth in DELIVERY_TEACH_METHODS:
                if rec["verificationState"] == "upcoming":
                    rec["verificationState"] = "exposure-only"
            continue
        if role == "predict":
            rec["predicts"] += 1
        elif role == "inquiry":
            rec["inquiries"] += 1
        elif role in ("check", "synthesis"):
            rec["checks"] += 1
        if st.get("status") == "open":
            rec["open"] += 1
        else:
            v = (st.get("response") or {}).get("verdict")
            if v:
                rec["verdicts"][v] = rec["verdicts"].get(v, 0) + 1
                if role in ("check", "synthesis"):
                    rec["lastCheckVerdict"] = v
                    if v == "correct":
                        rec["verificationState"] = "verified"
                    elif v == "partial":
                        rec["verificationState"] = "developing"
                    elif v in ("incorrect", "dont_know"):
                        rec["verificationState"] = "needs-repair"
                elif rec["verificationState"] in ("upcoming", "exposure-only"):
                    rec["verificationState"] = "developing"
    return stats


def classify_calibration(
    confidence: int | None,
    verdict: str,
    q_format: str,
    option_count: int = 0,
) -> tuple[str | None, str | None]:
    """Classify metacognitive calibration (hypercorrection window, underconfidence, chance guess)."""
    if confidence is None or verdict in ("dismissed", "dont_know", "evaluated"):
        return None, None
    if q_format == "mc" and option_count >= 2 and confidence <= (100.0 / option_count):
        return (
            "chance-level-guess",
            "Confidence is at or below chance (1/n) — treat as honest uncertainty, not mastery or a confident misconception.",
        )
    if verdict == "incorrect" and confidence >= HYPERCORRECTION_CONFIDENCE:
        return (
            "hypercorrection-window",
            "High-confidence error (hypercorrection window): deliver immediate, crisp elaborated refutational feedback explaining why the intuitive model breaks before surprise fades.",
        )
    if verdict == "correct" and confidence < UNDERCONFIDENT_THRESHOLD:
        return (
            "underconfident-hit",
            "Low-confidence correct answer: verify the underlying reasoning before treating this premise as a solid floor.",
        )
    if verdict == "correct" and confidence >= HYPERCORRECTION_CONFIDENCE:
        return "well-calibrated-hit", None
    if verdict == "incorrect" and confidence < UNDERCONFIDENT_THRESHOLD:
        return "calibrated-gap", None
    return "moderate-confidence", None


def compute_calibration_summary(steps: list[dict[str, Any]]) -> dict[str, int] | None:
    """Aggregate metacognitive calibration signals across answered confidence-rated steps."""
    counts = {
        "ratedSteps": 0,
        "wellCalibratedHits": 0,
        "hypercorrectionErrors": 0,
        "underconfidentHits": 0,
        "chanceGuesses": 0,
    }
    for st in steps:
        if st.get("status") != "answered":
            continue
        resp = st.get("response") or {}
        conf = resp.get("confidence")
        if conf is None:
            continue
        verdict = str(resp.get("verdict") or "")
        opts = st.get("options") or []
        sig, _ = classify_calibration(conf, verdict, str(st.get("format") or "free"), len(opts))
        if sig is None:
            continue
        counts["ratedSteps"] += 1
        if sig == "well-calibrated-hit":
            counts["wellCalibratedHits"] += 1
        elif sig == "hypercorrection-window":
            counts["hypercorrectionErrors"] += 1
        elif sig == "underconfident-hit":
            counts["underconfidentHits"] += 1
        elif sig == "chance-level-guess":
            counts["chanceGuesses"] += 1
    return counts if counts["ratedSteps"] > 0 else None


def render_plan_ascii(plan: dict[str, Any], statuses: dict[str, Any]) -> str:
    """Render a terminal-friendly layered ASCII/Unicode DAG with live progress."""
    title_by_id = {n["id"]: n["title"] for n in plan["nodes"]}
    parents: dict[str, list[str]] = defaultdict(list)
    children: dict[str, list[str]] = defaultdict(list)
    for e in plan["edges"]:
        parents[e["to"]].append(e["from"])
        children[e["from"]].append(e["to"])

    current = statuses.get("current")
    visited = set(statuses.get("visited", [])) - ({current} if current else set())
    layers = plan.get("layers")
    if not layers:
        parsed = parse_mermaid_plan(plan_to_mermaid(plan))
        layers = parsed["layers"]

    ver = plan.get("version", 1)
    n_vis = len(visited)
    n_cur = 1 if current else 0
    n_up = len(plan["nodes"]) - n_vis - n_cur
    lines = [f"Plan Map (v{ver}) — {n_vis} visited, {n_cur} current, {n_up} upcoming"]
    max_slug = max((len(n["id"]) for n in plan["nodes"]), default=8)
    pad = min(max_slug, 28)

    for layer_idx, layer_nodes in enumerate(layers):
        if len(layers) == 1:
            heading = "Layer 0 — Foundations & Goal"
        elif layer_idx == 0:
            heading = "Layer 0 — Foundations (unconditional truths)"
        elif layer_idx == len(layers) - 1:
            heading = f"Layer {layer_idx} — Goal"
        else:
            heading = f"Layer {layer_idx}"
        lines.append(f"\n{heading}")
        for nid in layer_nodes:
            if nid == current:
                mark = "[▶]"
            elif nid in visited:
                mark = "[✓]"
            else:
                mark = "[ ]"
            is_root = len(parents[nid]) == 0
            is_sink = len(children[nid]) == 0
            badge = " ◆" if is_root and not is_sink else (" ★" if is_sink else "")
            req = f"  (← {', '.join(parents[nid])})" if parents[nid] else ""
            lines.append(f"  {mark} {nid:<{pad}}  {title_by_id[nid]}{badge}{req}")
    return "\n".join(lines)


def plan_to_mermaid(plan: dict[str, Any]) -> str:
    lines = ["graph TD"]
    for n in plan["nodes"]:
        safe_title = re.sub(r"\s+", " ", n["title"]).replace('"', "'").strip()
        lines.append(f'  {n["id"]}["{safe_title}"]')
    for e in plan["edges"]:
        lines.append(f'  {e["from"]} --> {e["to"]}')
    return "\n".join(lines)


# ─── Knowledge Graph (Append-Only JSONL + Multilingual BM25 + Simplify) ──────


def graph_paths(data_dir: Path) -> dict[str, Path]:
    gdir = data_dir / "graph"
    return {
        "dir": gdir,
        "nodes": gdir / "nodes.jsonl",
        "chains": gdir / "chains.jsonl",
        "sources": gdir / "sources.json",
        "format": gdir / "format.json",
    }


def ensure_graph_format(data_dir: Path) -> None:
    paths = graph_paths(data_dir)
    if paths["format"].exists():
        fmt = read_json_file(paths["format"], "graph/format.json")
        check_version(fmt, "graph")
    else:
        atomic_write_json(paths["format"], {"version": FORMAT_VERSION})


def chain_key(premises: list[str], conclusion: str) -> str:
    return "+".join(sorted(premises)) + ">" + conclusion


def load_sources(data_dir: Path) -> dict[str, dict[str, Any]]:
    p = graph_paths(data_dir)["sources"]
    if not p.exists():
        return {}
    data = read_json_file(p, "graph/sources.json")
    if not isinstance(data, dict):
        raise HarnessError("graph/sources.json is corrupt (expected object).")
    return data


def save_sources(data_dir: Path, sources: dict[str, dict[str, Any]]) -> None:
    atomic_write_json(graph_paths(data_dir)["sources"], sources)


def load_graph(data_dir: Path) -> dict[str, Any]:
    """Derive merged nodes & chains from append-only JSONL ledgers."""
    paths = graph_paths(data_dir)
    if paths["format"].exists():
        fmt = read_json_file(paths["format"], "graph/format.json")
        check_version(fmt, "graph")

    raw_nodes, w_nodes = read_jsonl(paths["nodes"])
    raw_chains, w_chains = read_jsonl(paths["chains"])
    warnings = w_nodes + w_chains

    nodes_by_id: dict[str, dict[str, Any]] = {}
    for line in raw_nodes:
        nid = line.get("id")
        if not isinstance(nid, str) or not nid:
            continue
        existing = nodes_by_id.get(nid)
        if existing is None:
            nodes_by_id[nid] = {
                "id": nid,
                "name": str(line.get("name", "")),
                "statement": str(line.get("statement", "")),
                "aliases": [a for a in line.get("aliases", []) if isinstance(a, str) and a],
                "altNames": [a for a in line.get("altNames", []) if isinstance(a, str) and a],
                "createdAt": str(line.get("createdAt", "")),
                "provenance": list(line.get("provenance", [])),
            }
        else:
            linked_name = str(line.get("name", "")).strip()
            if (
                linked_name
                and linked_name != existing["name"]
                and linked_name not in existing["altNames"]
            ):
                existing["altNames"].append(linked_name)
            for phrasing in [line.get("statement", ""), *line.get("aliases", [])]:
                if (
                    isinstance(phrasing, str)
                    and phrasing
                    and phrasing != existing["statement"]
                    and phrasing not in existing["aliases"]
                ):
                    existing["aliases"].append(phrasing)
            seen_pts = {(p.get("sourceId"), p.get("messageId", "")) for p in existing["provenance"]}
            for pt in line.get("provenance", []):
                key = (pt.get("sourceId"), pt.get("messageId", ""))
                if key not in seen_pts:
                    existing["provenance"].append(pt)
                    seen_pts.add(key)

    chains_by_key: dict[str, dict[str, Any]] = {}
    chains_order: list[dict[str, Any]] = []
    for line in raw_chains:
        premises = line.get("premises", [])
        conclusion = line.get("conclusion")
        if not isinstance(premises, list) or not premises or not isinstance(conclusion, str):
            continue
        ck = chain_key(premises, conclusion)
        existing = chains_by_key.get(ck)
        if existing is None:
            rec = {
                "id": str(line.get("id", new_id("arg"))),
                "premises": list(premises),
                "conclusion": conclusion,
                "createdAt": str(line.get("createdAt", "")),
                "provenance": list(line.get("provenance", [])),
            }
            chains_by_key[ck] = rec
            chains_order.append(rec)
        else:
            seen_pts = {(p.get("sourceId"), p.get("messageId", "")) for p in existing["provenance"]}
            for pt in line.get("provenance", []):
                key = (pt.get("sourceId"), pt.get("messageId", ""))
                if key not in seen_pts:
                    existing["provenance"].append(pt)
                    seen_pts.add(key)

    return {
        "nodes": list(nodes_by_id.values()),
        "chains": chains_order,
        "warnings": warnings,
    }


def birth_source_of(node: dict[str, Any]) -> str | None:
    prov = node.get("provenance") or []
    if not prov:
        return None
    return prov[0].get("sourceId")


def simplify_chains(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cycle-safe, order-independent LearnHarness chain-simplification pass:
    1. prefer-fewest-premises: strict superset premise set for same conclusion is redundant.
    2. strict ancestry-cover: every premise is a premise of a leaner/more-proximate kept
       chain or transitively derivable behind one (over the full pre-simplification graph).
       Sorting by `(len(premises), -len(cover), createdAt, key)` guarantees strict dominators
       precede dominated chains regardless of insertion order or random IDs, while cycles
       break ties deterministically without ever dropping all chains.
    """
    if len(lines) < 2:
        return lines

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for line in lines:
        groups[chain_key(line["premises"], line["conclusion"])].append(line)

    direct_premises: dict[str, set[str]] = defaultdict(set)
    for line in lines:
        direct_premises[line["conclusion"]].update(line["premises"])

    ancestors_cache: dict[str, set[str]] = {}

    def ancestors_of(nid: str) -> set[str]:
        cached = ancestors_cache.get(nid)
        if cached is not None:
            return cached
        visited: set[str] = set()
        stack = list(direct_premises.get(nid, ()))
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            for p in direct_premises.get(cur, ()):
                if p not in visited:
                    stack.append(p)
        ancestors_cache[nid] = visited
        return visited

    by_conclusion: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ck, bucket in groups.items():
        head = bucket[0]
        pset = frozenset(head["premises"])
        cover: set[str] = set(pset)
        for p in pset:
            cover.update(ancestors_of(p))
        by_conclusion[head["conclusion"]].append(
            {
                "key": ck,
                "premises": head["premises"],
                "pset": pset,
                "cover": frozenset(cover),
                "createdAt": head.get("createdAt", ""),
            }
        )

    dropped_keys: set[str] = set()
    for candidates in by_conclusion.values():
        candidates.sort(
            key=lambda c: (len(c["pset"]), -len(c["cover"]), c["createdAt"], c["key"])
        )
        kept: list[dict[str, Any]] = []
        for cand in candidates:
            redundant = False
            for k in kept:
                # 1. prefer-fewest-premises (strict subset)
                if k["pset"] < cand["pset"]:
                    redundant = True
                    break
                # 2. ancestry-cover (k is at least as lean and covers every premise of cand)
                if cand["pset"] <= k["cover"]:
                    redundant = True
                    break
            if redundant:
                dropped_keys.add(cand["key"])
            else:
                kept.append(cand)

    if not dropped_keys:
        return lines
    return [line for line in lines if chain_key(line["premises"], line["conclusion"]) not in dropped_keys]


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return (
        0x4E00 <= code <= 0x9FFF
        or 0x3400 <= code <= 0x4DBF
        or 0x3040 <= code <= 0x30FF
        or 0xAC00 <= code <= 0xD7AF
    )


def _tokenize_unicode(text: str) -> list[str]:
    """Unicode-aware alphanumeric word tokenizer (handles Latin, Cyrillic, Greek, CJK; keeps negations)."""
    norm = unicodedata.normalize("NFKC", text).lower()
    tokens: list[str] = []
    buf: list[str] = []
    cjk_run: list[str] = []

    def flush_word() -> None:
        if buf:
            tok = "".join(buf)
            if tok not in STOP_WORDS:
                tokens.append(tok)
            buf.clear()

    def flush_cjk() -> None:
        if cjk_run:
            # Emit unigrams and adjacent bigrams for CJK spans.
            for ch in cjk_run:
                tokens.append(ch)
            for idx in range(len(cjk_run) - 1):
                tokens.append(cjk_run[idx] + cjk_run[idx + 1])
            cjk_run.clear()

    for ch in norm:
        if _is_cjk(ch):
            flush_word()
            cjk_run.append(ch)
            continue
        flush_cjk()
        cat = unicodedata.category(ch)
        if cat[0] in ("L", "N"):
            buf.append(ch)
        else:
            flush_word()
    flush_word()
    flush_cjk()
    return tokens


def _stem_subwords(word_tokens: list[str]) -> list[str]:
    """Generate start-anchored prefix + stem-leaning 4-grams to bridge inflectional morphology
    (e.g. Russian/German/Latin/English declensions) while avoiding suffix-only false positives.
    """
    subs: list[str] = []
    for tok in word_tokens:
        if len(tok) < 5 or any(_is_cjk(c) for c in tok) or tok.isdigit():
            continue
        subs.append("^" + tok[:4])
        # Trim likely 1–2 char inflectional tail before generating interior 4-grams.
        trim = 2 if len(tok) >= 6 else 1
        stem = tok[: max(4, len(tok) - trim)]
        for i in range(len(stem) - 3):
            subs.append(stem[i : i + 4])
    return subs


def bm25_candidate_search(
    nodes: list[dict[str, Any]],
    requests: list[dict[str, Any]],
    page_size: int = 5,
) -> dict[str, Any]:
    """Stateless dual-channel BM25 lexical candidate search (word + stem-ngram, k1=1.2, b=0.75)."""
    validate_positive_int(page_size, "limit")

    # Each indexed phrasing: (word_tf, word_len, sub_tf, sub_len, alias_str, alias_terms_set)
    indexed: list[tuple[dict[str, Any], list[tuple[dict[str, int], int, dict[str, int], int, str | None, set[str]]]]] = []
    df_word: dict[str, int] = defaultdict(int)
    df_sub: dict[str, int] = defaultdict(int)
    total_wlen = 0
    total_slen = 0
    text_count = 0

    for node in nodes:
        alt_names_str = " ".join(node.get("altNames", []))
        head = f"{node['name']} {alt_names_str}".strip()
        phrasings: list[tuple[str, str | None]] = [(f"{head} {node['statement']}", None)]
        for alias in dict.fromkeys(node.get("aliases", [])):
            if alias and alias != node["statement"]:
                phrasings.append((f"{head} {alias}", alias))

        texts = []
        node_words: set[str] = set()
        node_subs: set[str] = set()
        for txt, alias_str in phrasings:
            wtoks = _tokenize_unicode(txt)
            stoks = _stem_subwords(wtoks)
            wtf: dict[str, int] = defaultdict(int)
            for t in wtoks:
                wtf[t] += 1
                node_words.add(t)
            stf: dict[str, int] = defaultdict(int)
            for s in stoks:
                stf[s] += 1
                node_subs.add(s)
            total_wlen += len(wtoks)
            total_slen += len(stoks)
            text_count += 1
            alias_terms: set[str] = set()
            if alias_str:
                aw = _tokenize_unicode(alias_str)
                alias_terms.update(aw)
                alias_terms.update(_stem_subwords(aw))
            texts.append((wtf, len(wtoks), stf, len(stoks), alias_str, alias_terms))
        for t in node_words:
            df_word[t] += 1
        for s in node_subs:
            df_sub[s] += 1
        indexed.append((node, texts))

    avg_wlen = (total_wlen / text_count) if text_count else 1.0
    avg_slen = (total_slen / text_count) if (text_count and total_slen) else 1.0
    n_nodes = len(indexed)

    def _bm25_channel(q_set: set[str], tf_map: dict[str, int], length: int, df_map: dict[str, int], avg_len: float) -> tuple[float, int]:
        if not length or not q_set:
            return 0.0, 0
        score = 0.0
        matched_cnt = 0
        denom_base = 1.2 * (0.25 + 0.75 * length / avg_len)
        for term in q_set:
            tf = tf_map.get(term, 0)
            if tf == 0:
                continue
            matched_cnt += 1
            term_df = df_map[term]
            idf = math.log(1.0 + (n_nodes - term_df + 0.5) / (term_df + 0.5))
            score += idf * (tf * 2.2) / (tf + denom_base)
        return score, matched_cnt

    candidates_map: dict[str, dict[str, Any]] = {}
    matches: list[dict[str, Any]] = []
    seen_req_ids: set[str] = set()

    for req in requests:
        if not isinstance(req, dict):
            raise HarnessError("Each candidate request entry must be a JSON object.")
        pid = str(req.get("id", "")).strip()
        if not pid:
            raise HarnessError("Each candidate request requires a non-empty `id`.")
        if pid in seen_req_ids:
            raise HarnessError(f"Repeated proposition id {pid!r} in candidate request. Combine its hints in one entry.")
        seen_req_ids.add(pid)
        offset = int(req.get("offset", 0))
        if offset < 0:
            raise HarnessError("`offset` must be a non-negative integer.")
        q_parts = [
            str(req.get("name", "")),
            str(req.get("statement", "")),
            *[str(a) for a in (req.get("aliases") or [])],
            *[str(h) for h in (req.get("hints") or [])],
        ]
        q_wtoks = _tokenize_unicode(" ".join(q_parts))
        q_words = set(q_wtoks)
        q_subs = set(_stem_subwords(q_wtoks))
        q_all = q_words | q_subs

        hits: list[tuple[float, str, dict[str, Any], str | None]] = []
        for node, texts in indexed:
            best_score = 0.0
            matched_alias: str | None = None
            for wtf, wlen, stf, slen, alias_str, alias_terms in texts:
                w_score, _ = _bm25_channel(q_words, wtf, wlen, df_word, avg_wlen)
                s_score, s_hits = _bm25_channel(q_subs, stf, slen, df_sub, avg_slen)
                # Guard against stray single 4-gram noise when zero exact words matched.
                if w_score == 0.0 and s_hits < 2:
                    total = 0.0
                else:
                    total = w_score + 0.35 * s_score
                if total > best_score:
                    best_score = total
                    if alias_str and (alias_terms & q_all):
                        matched_alias = alias_str
                    else:
                        matched_alias = None
            if best_score > 0.0:
                hits.append((-best_score, node["id"], node, matched_alias))

        hits.sort(key=lambda h: (h[0], h[1]))
        page = hits[offset : offset + page_size]
        cand_ids: list[str] = []
        for _, nid, node, m_alias in page:
            cand_ids.append(nid)
            entry = candidates_map.get(nid)
            if entry is None:
                entry = {
                    "id": nid,
                    "name": node["name"],
                    "statement": node["statement"],
                    "matchedAliases": [],
                    "sources": list(dict.fromkeys(p.get("sourceId", "") for p in node.get("provenance", []))),
                }
                candidates_map[nid] = entry
            if m_alias and m_alias not in entry["matchedAliases"]:
                entry["matchedAliases"].append(m_alias)

        has_more = (offset + len(page)) < len(hits)
        matches.append(
            {
                "propositionId": pid,
                "candidateIds": cand_ids,
                "offset": offset,
                "totalCandidates": len(hits),
                "nextOffset": (offset + len(page)) if has_more else None,
            }
        )

    return {"matches": matches, "candidates": list(candidates_map.values())}


def merge_graph_findings(
    data_dir: Path,
    source_id: str,
    source_kind: str,
    label: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic Stage-3 merger: validate all, batch-append propositions/chains, simplify."""
    ensure_graph_format(data_dir)
    validate_safe_id(source_id, "source_id")
    if source_kind not in ("session", "file"):
        raise HarnessError("source_kind must be 'session' or 'file'.")

    propositions = payload.get("propositions")
    chains = payload.get("chains")
    links = payload.get("links", [])
    if not isinstance(propositions, list) or not isinstance(chains, list) or not isinstance(links, list):
        raise HarnessError("Payload must include arrays `propositions`, `chains`, and optional `links`.")

    paths = graph_paths(data_dir)
    current = load_graph(data_dir)
    existing_ids = {n["id"] for n in current["nodes"]}
    warnings: list[str] = list(current["warnings"])

    # Validate propositions BEFORE mutating disk (reject duplicate local IDs).
    local_ids: set[str] = set()
    for idx, p in enumerate(propositions):
        if not isinstance(p, dict):
            raise HarnessError(f"propositions[{idx}] must be an object.")
        for req_field in ("id", "name", "statement"):
            if not isinstance(p.get(req_field), str) or not p[req_field].strip():
                raise HarnessError(f"propositions[{idx}] missing non-empty `{req_field}`.")
        pid = p["id"].strip()
        if pid in local_ids:
            raise HarnessError(f"propositions[{idx}]: duplicate local proposition id `{pid}`.")
        local_ids.add(pid)

    # Validate chains BEFORE mutating disk.
    for idx, c in enumerate(chains):
        if not isinstance(c, dict):
            raise HarnessError(f"chains[{idx}] must be an object.")
        prems = c.get("premises")
        conc = c.get("conclusion")
        if not isinstance(prems, list) or not prems:
            raise HarnessError(
                f"chains[{idx}]: premises must name at least one proposition — bare ideas ride propositions alone."
            )
        if not all(isinstance(ep, str) and ep.strip() for ep in prems):
            raise HarnessError(f"chains[{idx}]: every premise must be a non-empty string id.")
        if not isinstance(conc, str) or not conc.strip():
            raise HarnessError(f"chains[{idx}]: conclusion must be a proposition id.")
        for ep in [*prems, conc]:
            if ep not in local_ids and ep not in existing_ids:
                raise HarnessError(
                    f"chains[{idx}]: endpoint `{ep}` is neither a submitted proposition id nor an existing graph node id."
                )
        if conc in prems:
            raise HarnessError(f"chains[{idx}]: a conclusion cannot be its own premise (`{conc}`).")

    # Validate links BEFORE mutating disk.
    link_map: dict[str, str] = {}
    for idx, l in enumerate(links):
        if not isinstance(l, dict) or not isinstance(l.get("id"), str) or not isinstance(l.get("linkTo"), str):
            raise HarnessError(f"links[{idx}] must be an object with string `id` and `linkTo`.")
        lid = l["id"].strip()
        lto = l["linkTo"].strip()
        if lid not in local_ids:
            warnings.append(f"links[{idx}]: id {lid!r} does not match any submitted proposition; ignored.")
            continue
        link_map[lid] = lto

    now = iso_now()
    mapping: dict[str, str] = {}
    nodes_created = 0
    nodes_linked = 0
    created_ids: list[dict[str, str]] = []
    node_records_to_append: list[dict[str, Any]] = []

    for p in propositions:
        pid = p["id"].strip()
        msg_id = str(p.get("messageId", "")) if source_kind == "session" else ""
        aliases = [a.strip() for a in (p.get("aliases") or []) if isinstance(a, str) and a.strip()]
        prov = [{"sourceId": source_id, "messageId": msg_id}]
        target_id = link_map.get(pid)
        if target_id and target_id in existing_ids:
            node_records_to_append.append(
                {
                    "id": target_id,
                    "name": p["name"].strip(),
                    "statement": p["statement"].strip(),
                    "aliases": aliases,
                    "createdAt": now,
                    "provenance": prov,
                }
            )
            mapping[pid] = target_id
            nodes_linked += 1
        else:
            if target_id:
                warnings.append(f"Link target {target_id!r} for {pid!r} not found in graph; created new node instead.")
            gid = new_id("n")
            node_records_to_append.append(
                {
                    "id": gid,
                    "name": p["name"].strip(),
                    "statement": p["statement"].strip(),
                    "aliases": aliases,
                    "createdAt": now,
                    "provenance": prov,
                }
            )
            existing_ids.add(gid)
            mapping[pid] = gid
            nodes_created += 1
            created_ids.append({"localId": pid, "nodeId": gid, "name": p["name"].strip()})

    raw_chains, _ = read_jsonl(paths["chains"])
    asserted_by_source: set[str] = set()
    id_of_key: dict[str, str] = {}
    for line in raw_chains:
        if not isinstance(line.get("premises"), list) or not isinstance(line.get("conclusion"), str):
            continue
        ck = chain_key(line["premises"], line["conclusion"])
        id_of_key.setdefault(ck, line["id"])
        if any(pt.get("sourceId") == source_id for pt in line.get("provenance", [])):
            asserted_by_source.add(ck)

    chains_added = 0
    chain_records_to_append: list[dict[str, Any]] = []
    for idx, c in enumerate(chains):
        def resolve_ep(ep: str) -> str | None:
            if ep in mapping:
                return mapping[ep]
            return ep if ep in existing_ids else None

        conc = resolve_ep(c["conclusion"])
        if not conc:
            continue
        prems: list[str] = []
        for raw_p in c["premises"]:
            rp = resolve_ep(raw_p)
            if rp and rp != conc and rp not in prems:
                prems.append(rp)
        if not prems:
            warnings.append(
                f"chains[{idx}]: skipped after equivalence linking collapsed premises onto conclusion `{conc}`."
            )
            continue
        ck = chain_key(prems, conc)
        if ck in asserted_by_source:
            continue
        cid = id_of_key.get(ck) or new_id("arg")
        c_msg_id = str(c.get("messageId", "")) if source_kind == "session" else ""
        rec = {
            "id": cid,
            "premises": prems,
            "conclusion": conc,
            "createdAt": now,
            "provenance": [{"sourceId": source_id, "messageId": c_msg_id}],
        }
        chain_records_to_append.append(rec)
        raw_chains.append(rec)
        id_of_key[ck] = cid
        asserted_by_source.add(ck)
        chains_added += 1

    # Commit validated batches cleanly.
    append_jsonl_batch(paths["nodes"], node_records_to_append)

    kept_chains = simplify_chains(raw_chains)
    chains_simplified = len(raw_chains) - len(kept_chains)
    if chains_simplified > 0:
        atomic_write_jsonl(paths["chains"], kept_chains)
    else:
        append_jsonl_batch(paths["chains"], chain_records_to_append)

    # Register/update source metadata.
    sources = load_sources(data_dir)
    existing_src = sources.get(source_id)
    sources[source_id] = {
        "id": source_id,
        "kind": source_kind,
        "label": label or (existing_src["label"] if existing_src else source_id),
        "createdAt": existing_src["createdAt"] if existing_src else now,
        "updatedAt": now,
    }
    save_sources(data_dir, sources)

    return {
        "ok": True,
        "sourceId": source_id,
        "nodesCreated": nodes_created,
        "nodesLinked": nodes_linked,
        "chainsAdded": chains_added,
        "chainsSimplified": chains_simplified,
        "idMap": mapping,
        "created": created_ids,
        "warnings": warnings,
    }


def find_related_siblings(
    graph: dict[str, Any],
    target_id: str,
    limit: int = 3,
) -> list[dict[str, str]]:
    """Find structurally related or confusable sibling propositions (shared chain context or birth source)."""
    nodes_by_id = {n["id"]: n for n in graph.get("nodes", [])}
    target = nodes_by_id.get(target_id)
    if target is None:
        return []
    target_bs = birth_source_of(target)
    target_prems: set[str] = set()
    target_concs: set[str] = set()
    scored: dict[str, tuple[int, str]] = {}

    for ch in graph.get("chains", []):
        prems = set(ch.get("premises", []))
        conc = ch.get("conclusion")
        if conc == target_id:
            target_prems.update(prems)
        if target_id in prems and isinstance(conc, str):
            target_concs.add(conc)
            for co in prems:
                if co != target_id and co in nodes_by_id:
                    scored.setdefault(co, (1, "co-premise"))

    for ch in graph.get("chains", []):
        prems = set(ch.get("premises", []))
        conc = ch.get("conclusion")
        if isinstance(conc, str) and conc != target_id and conc in nodes_by_id and (prems & target_prems):
            prev = scored.get(conc)
            if prev is None or 1 < prev[0]:
                scored[conc] = (1, "shared-premise")
        if conc in target_concs:
            for p in prems:
                if p != target_id and p in nodes_by_id:
                    scored.setdefault(p, (2, "shared-conclusion"))

    if target_bs:
        for nid, node in nodes_by_id.items():
            if nid != target_id and birth_source_of(node) == target_bs:
                scored.setdefault(nid, (3, "same-source"))

    ordered = sorted(scored.items(), key=lambda kv: (kv[1][0], kv[0]))[:limit]
    return [
        {"id": nid, "name": nodes_by_id[nid]["name"], "relation": rel}
        for nid, (_, rel) in ordered
    ]


def resolve_target_id(target: str, nodes: list[dict[str, Any]]) -> str | None:
    cleaned = target.strip().strip('`"\'')
    if cleaned.startswith(":"):
        cleaned = cleaned[1:].strip()
    if not cleaned:
        return None
    for n in nodes:
        if n["id"] == cleaned:
            return n["id"]
    low = cleaned.lower()
    for n in nodes:
        if n["name"].strip().lower() == low:
            return n["id"]
        if any(a.strip().lower() == low for a in n.get("altNames", [])):
            return n["id"]
    return None


# ─── Session & Practice State Machine ────────────────────────────────────────


def session_path(data_dir: Path, session_id: str) -> Path:
    validate_safe_id(session_id, "session_id")
    return data_dir / "sessions" / f"{session_id}.json"


def load_session(data_dir: Path, session_id: str) -> dict[str, Any]:
    p = session_path(data_dir, session_id)
    if not p.exists():
        raise HarnessError(f"Session not found: {session_id}")
    rec = read_json_file(p, f"session {session_id}")
    check_version(rec, "session")
    return rec


def save_session(data_dir: Path, rec: dict[str, Any]) -> None:
    rec["updatedAt"] = iso_now()
    atomic_write_json(session_path(data_dir, rec["id"]), rec)


def ensure_session_writable(rec: dict[str, Any]) -> None:
    """Reject mutating completed sessions; auto-reactivate paused sessions on activity."""
    status = rec.get("status", "active")
    if status == "completed":
        raise HarnessError(
            f"Session {rec['id']} is marked completed. Run `session resume {rec['id']}` to reopen it first."
        )
    if status == "paused":
        rec["status"] = "active"
        rec.pop("closedAt", None)


def active_question_of(session: dict[str, Any]) -> dict[str, Any] | None:
    for st in reversed(session.get("steps", [])):
        if st.get("status") == "open":
            return st
    return None


def active_problem_of(session: dict[str, Any]) -> dict[str, Any] | None:
    practice = session.get("practice") or {}
    for prob in reversed(practice.get("problems", [])):
        if prob.get("status") == "active":
            return prob
    return None


def _match_mc_option(learner_answer: str, options: list[dict[str, str]]) -> dict[str, str] | None:
    """Match MC answer prioritizing displayed letter FIRST, then label, then internal value.
    Prevents shuffled option letters from being hijacked by internal values like 'a'/'b'.
    """
    raw = learner_answer.strip()
    if not raw:
        return None
    m = MC_LETTER_RE.match(raw)
    if m:
        letter = m.group(1).upper()
        for opt in options:
            if opt["letter"].upper() == letter:
                return opt
    low = raw.lower()
    for opt in options:
        if opt["label"].strip().lower() == low:
            return opt
    for opt in options:
        if opt["value"].strip().lower() == low:
            return opt
    return None


def compute_practice_summary(
    session: dict[str, Any],
    graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute per-target evidence, mode progression, difficulty signal, retest queue, and next recommendation."""
    practice = session.get("practice") or {}
    problems = practice.get("problems", [])
    seed_targets = list(practice.get("targets", []))

    target_stats: dict[str, dict[str, Any]] = {}
    for t in seed_targets:
        target_stats[t] = {
            "attempts": 0,
            "cleanSolves": 0,
            "consecutiveMisses": 0,
            "demonstratedModes": [],
            "lastActiveIndex": -1,
            "lastOutcome": None,
            "difficultyGuidance": "open-warm",
            "needsRetest": False,
        }

    retest_queue: list[dict[str, Any]] = []
    recent_targets: list[str] = []

    for idx, prob in enumerate(problems):
        if prob.get("status") != "concluded":
            continue
        targets = prob.get("targets") or ["__untagged__"]
        mode = prob.get("mode") or "recall"
        outcome = prob.get("outcome")
        rung = prob.get("rung")
        retest_flag = bool(prob.get("retest"))
        retested_pid = prob.get("retestsProblemId")
        clean_solve = outcome == "solved" and rung is None

        if prob.get("targets"):
            recent_targets = list(prob["targets"])

        if outcome != "dismissed":
            for t in targets:
                st = target_stats.setdefault(
                    t,
                    {
                        "attempts": 0,
                        "cleanSolves": 0,
                        "consecutiveMisses": 0,
                        "demonstratedModes": [],
                        "lastActiveIndex": -1,
                        "lastOutcome": None,
                        "difficultyGuidance": "hold",
                        "needsRetest": False,
                    },
                )
                st["attempts"] += 1
                st["lastActiveIndex"] = idx
                st["lastOutcome"] = outcome
                if clean_solve:
                    st["cleanSolves"] += 1
                    st["consecutiveMisses"] = 0
                    if mode and mode not in st["demonstratedModes"]:
                        st["demonstratedModes"].append(mode)
                    st["difficultyGuidance"] = "notch-up"
                elif outcome == "solvedWithHints":
                    st["consecutiveMisses"] = 0
                    if prob.get("missClass") == "structural":
                        st["difficultyGuidance"] = "repair-foundation"
                    elif rung in ("R0", "R1"):
                        st["difficultyGuidance"] = "hold"
                    else:
                        st["difficultyGuidance"] = "notch-down"
                else:
                    st["consecutiveMisses"] += 1
                    if prob.get("missClass") == "structural":
                        st["difficultyGuidance"] = "repair-foundation"
                    else:
                        st["difficultyGuidance"] = (
                            "switch-target-and-drop"
                            if st["consecutiveMisses"] >= 2
                            else "notch-down-or-drop-mode"
                        )

        # Manage retest queue with mode parity and duplicate suppression.
        should_queue = (
            (outcome == "dismissed" and retest_flag)
            or (
                outcome != "dismissed"
                and not clean_solve
                and (
                    retest_flag
                    or outcome in ("surrendered", "movedOn")
                    or rung in ("R3", "R4", "R5")
                )
            )
        )

        if clean_solve:
            solved_targets = set(prob.get("targets") or [])
            solved_rank = MODE_RANK.get(mode, 0)
            next_queue = []
            for item in retest_queue:
                if retested_pid and item["problemId"] == retested_pid:
                    continue
                item_rank = MODE_RANK.get(item.get("mode") or "recall", 0)
                if (
                    item["targets"]
                    and solved_targets
                    and set(item["targets"]).issubset(solved_targets)
                    and solved_rank >= item_rank
                ):
                    continue
                next_queue.append(item)
            retest_queue = next_queue
        elif should_queue:
            prob_targets = list(prob.get("targets") or [])
            # Replace superseded entry if this problem was already a retest or matches exact (targets, mode).
            retest_queue = [
                item
                for item in retest_queue
                if not (
                    (retested_pid and item["problemId"] == retested_pid)
                    or (prob_targets and item["targets"] == prob_targets and item.get("mode") == mode)
                )
            ]
            retest_queue.append(
                {
                    "problemId": prob["id"],
                    "targets": prob_targets,
                    "mode": mode,
                    "outcome": outcome,
                    "rung": rung,
                    "missClass": prob.get("missClass"),
                }
            )

    # Recompute `needsRetest` directly from the authoritative retest_queue.
    queued_targets = {t for item in retest_queue for t in (item["targets"] or ["__untagged__"])}
    for t, st in target_stats.items():
        st["needsRetest"] = t in queued_targets
        demo = set(st["demonstratedModes"])
        if "recall" not in demo:
            st["nextMode"] = "recall"
        elif "discrimination" not in demo:
            st["nextMode"] = "discrimination"
        elif "composition" not in demo:
            st["nextMode"] = "composition"
        else:
            st["nextMode"] = "composition"

    # Compute deterministic next-demand recommendation following practice stream rules.
    out_degree: dict[str, int] = defaultdict(int)
    if graph:
        for ch in graph.get("chains", []):
            for prem in ch.get("premises", []):
                out_degree[prem] += 1

    last_set = set(recent_targets)
    real_targets = [t for t in target_stats if t != "__untagged__"]
    recommended_next: dict[str, Any] | None = None

    if real_targets:
        def target_sort_key(tid: str) -> tuple[Any, ...]:
            st = target_stats[tid]
            same_as_last = 1 if (len(real_targets) > 1 and tid in last_set) else 0
            cooldown = 1 if (len(real_targets) > 1 and st["consecutiveMisses"] >= 2 and tid in last_set) else 0
            needs_ret = 0 if st["needsRetest"] else 1
            return (
                cooldown,
                same_as_last,
                needs_ret,
                len(st["demonstratedModes"]),
                st["cleanSolves"],
                -out_degree.get(tid, 0),
                st["lastActiveIndex"],
                tid,
            )

        best_tid = min(real_targets, key=target_sort_key)
        best_st = target_stats[best_tid]
        matching_ret = next(
            (item for item in retest_queue if best_tid in item["targets"]),
            None,
        )
        rec_mode = matching_ret["mode"] if matching_ret else best_st["nextMode"]
        if best_st["needsRetest"]:
            reason = "queued fresh-surface retest (interleaved)"
        elif best_st["attempts"] == 0:
            reason = "untested target (most-served / open-warm)"
        else:
            reason = f"weakest / least-recently-active target for {rec_mode}"
        recommended_next = {
            "target": best_tid,
            "mode": rec_mode,
            "difficultyGuidance": best_st["difficultyGuidance"],
            "retestProblemId": matching_ret["problemId"] if matching_ret else None,
            "reason": reason,
        }
        if graph:
            siblings = find_related_siblings(graph, best_tid, limit=3)
            if siblings:
                recommended_next["confusableCandidates"] = siblings
    elif retest_queue:
        first_ret = retest_queue[0]
        recommended_next = {
            "target": None,
            "mode": first_ret.get("mode") or "recall",
            "difficultyGuidance": "notch-down",
            "retestProblemId": first_ret["problemId"],
            "reason": "queued untagged fresh-surface retest",
        }

    # Wilson et al. (2019) ~85% optimal-challenge zone check over the trailing concluded window.
    evaluated_probs = [
        p for p in problems if p.get("status") == "concluded" and p.get("outcome") != "dismissed"
    ]
    window = evaluated_probs[-4:]
    recent_clean_rate: float | None = None
    difficulty_zone = "calibrating"
    zone_guidance: str | None = None
    if len(window) >= 3:
        clean_cnt = sum(1 for p in window if p.get("outcome") == "solved" and p.get("rung") is None)
        struggle_cnt = sum(
            1
            for p in window
            if p.get("outcome") in ("surrendered", "movedOn") or p.get("rung") in ("R3", "R4", "R5")
        )
        recent_clean_rate = round(clean_cnt / len(window), 2)
        if len(window) >= 4 and clean_cnt == len(window):
            difficulty_zone = "too-easy"
            zone_guidance = (
                "4+ consecutive clean solves (100%): push into the ~85% desirable-difficulty zone by "
                "advancing mode, widening cue distance, or adding a reverse/probe-premises modifier."
            )
        elif struggle_cnt >= 3 or (len(window) == 3 and struggle_cnt >= 2 and clean_cnt == 0):
            difficulty_zone = "too-hard"
            zone_guidance = (
                "High recent struggle rate (<50%): notch difficulty down, drop a mode, or run a brief "
                "worked-example repair to restore productive challenge (~85% target)."
            )
        else:
            difficulty_zone = "optimal"

    return {
        "totalConcluded": sum(1 for p in problems if p.get("status") == "concluded"),
        "activeProblemId": (active_problem_of(session) or {}).get("id"),
        "lastTargets": recent_targets,
        "difficultyZone": difficulty_zone,
        "recentCleanRate": recent_clean_rate,
        "zoneGuidance": zone_guidance,
        "targetEvidence": target_stats,
        "retestQueue": retest_queue,
        "recommendedNext": recommended_next,
    }


# ─── Spaced Recall Scheduler (FSRS-6, Proposition-Level) ─────────────────────


def review_path(data_dir: Path) -> Path:
    return data_dir / "review" / "cards.json"


def load_review_store(data_dir: Path) -> dict[str, Any]:
    p = review_path(data_dir)
    if not p.exists():
        return {"version": FORMAT_VERSION, "desiredRetention": 0.90, "dailyNewLimit": 20, "targets": {}}
    data = read_json_file(p, "review/cards.json")
    check_version(data, "review")
    if not isinstance(data.get("targets"), dict):
        raise HarnessError("review/cards.json is corrupt (`targets` must be an object).")
    return data


def save_review_store(data_dir: Path, store: dict[str, Any]) -> None:
    atomic_write_json(review_path(data_dir), store)


def fsrs6_retrievability(elapsed_days: float, stability: float) -> float:
    w20 = FSRS6_W[20]
    factor = (0.9 ** (-1.0 / w20)) - 1.0
    return (1.0 + factor * max(elapsed_days, 0.0) / max(stability, 0.01)) ** (-w20)


def fsrs6_interval(stability: float, desired_retention: float, max_interval: int = MAX_FSRS_INTERVAL_DAYS) -> int:
    if not (0.5 <= desired_retention <= 0.99):
        raise HarnessError(f"`desiredRetention` must be between 0.50 and 0.99, got {desired_retention!r}.")
    w20 = FSRS6_W[20]
    factor = (0.9 ** (-1.0 / w20)) - 1.0
    raw = (max(stability, 0.01) / factor) * ((desired_retention ** (-1.0 / w20)) - 1.0)
    return min(max_interval, max(1, int(round(raw))))


def fsrs6_init_difficulty(grade: int) -> float:
    d0 = FSRS6_W[4] - math.exp(FSRS6_W[5] * (grade - 1)) + 1.0
    return min(10.0, max(1.0, d0))


def fsrs6_init_stability(grade: int) -> float:
    return max(0.1, FSRS6_W[grade - 1])


def fsrs6_next_difficulty(d: float, grade: int) -> float:
    d0_easy = fsrs6_init_difficulty(4)
    delta_d = -FSRS6_W[6] * (grade - 3)
    d_prime = d + delta_d * ((10.0 - d) / 9.0)
    mean_rev = FSRS6_W[7] * d0_easy + (1.0 - FSRS6_W[7]) * d_prime
    return min(10.0, max(1.0, mean_rev))


def fsrs6_next_stability_recall(d: float, s: float, r: float, grade: int) -> float:
    hard_pen = FSRS6_W[15] if grade == 2 else 1.0
    easy_bon = FSRS6_W[16] if grade == 4 else 1.0
    inc = (
        math.exp(FSRS6_W[8])
        * (11.0 - d)
        * (max(s, 0.01) ** (-FSRS6_W[9]))
        * (math.exp(FSRS6_W[10] * (1.0 - r)) - 1.0)
        * hard_pen
        * easy_bon
    )
    return max(0.1, s * (1.0 + inc))


def fsrs6_next_stability_forget(d: float, s: float, r: float) -> float:
    s_new = (
        FSRS6_W[11]
        * (d ** (-FSRS6_W[12]))
        * (((s + 1.0) ** FSRS6_W[13]) - 1.0)
        * math.exp(FSRS6_W[14] * (1.0 - r))
    )
    s_max = s / math.exp(FSRS6_W[17] * FSRS6_W[18])
    return max(0.1, min(s, s_max, s_new))


def fsrs6_short_term_stability(s: float, grade: int) -> float:
    s_safe = max(0.01, s)
    s_inc = math.exp(FSRS6_W[17] * (grade - 3 + FSRS6_W[18])) * (s_safe ** (-FSRS6_W[19]))
    if grade >= 3:
        s_inc = max(s_inc, 1.0)
    return max(0.1, s_safe * s_inc)


def apply_fsrs6_review(
    sched: dict[str, Any],
    rating: str,
    now: datetime,
    desired_retention: float = 0.90,
) -> dict[str, Any]:
    """Advance proposition-level FSRS-6 schedule deterministically."""
    if rating not in FSRS_RATINGS:
        raise HarnessError(f"Invalid rating {rating!r}; expected one of: again, hard, good, easy.")
    grade = FSRS_RATINGS[rating]
    state = sched.get("state", "new")
    s = float(sched.get("stability", 0.0))
    d = float(sched.get("difficulty", 0.0))
    reps = int(sched.get("reps", 0))
    lapses = int(sched.get("lapses", 0))
    step = int(sched.get("step", 0))
    last_rev_str = sched.get("lastReview")
    elapsed_days = (
        max(0.0, (now - parse_iso(last_rev_str)).total_seconds() / 86400.0) if last_rev_str else 0.0
    )

    if state == "new":
        s = fsrs6_init_stability(grade)
        d = fsrs6_init_difficulty(grade)
        reps = 1
        if grade == 1:
            next_state, next_step = "learning", 0
            due = now + timedelta(minutes=LEARNING_STEPS_MIN[0])
        elif grade == 2:
            next_state, next_step = "learning", 0
            due = now + timedelta(minutes=int(round((LEARNING_STEPS_MIN[0] + LEARNING_STEPS_MIN[-1]) / 2)))
        elif grade == 3:
            if len(LEARNING_STEPS_MIN) > 1:
                next_state, next_step = "learning", 1
                due = now + timedelta(minutes=LEARNING_STEPS_MIN[1])
            else:
                next_state, next_step = "review", 0
                due = now + timedelta(days=fsrs6_interval(s, desired_retention))
        else:
            next_state, next_step = "review", 0
            due = now + timedelta(days=fsrs6_interval(s, desired_retention))
    elif state in ("learning", "relearning"):
        steps = LEARNING_STEPS_MIN if state == "learning" else RELEARNING_STEPS_MIN
        s = fsrs6_short_term_stability(s, grade)
        d = fsrs6_next_difficulty(d, grade)
        reps += 1
        if grade == 1:
            next_state, next_step = state, 0
            due = now + timedelta(minutes=steps[0])
        elif grade == 2:
            next_state, next_step = state, step
            due = now + timedelta(minutes=steps[min(step, len(steps) - 1)])
        elif grade == 3:
            if step + 1 < len(steps):
                next_state, next_step = state, step + 1
                due = now + timedelta(minutes=steps[next_step])
            else:
                next_state, next_step = "review", 0
                due = now + timedelta(days=fsrs6_interval(s, desired_retention))
        else:
            next_state, next_step = "review", 0
            due = now + timedelta(days=fsrs6_interval(s, desired_retention))
    else:  # review
        r = fsrs6_retrievability(elapsed_days, s)
        d = fsrs6_next_difficulty(d, grade)
        reps += 1
        if grade == 1:
            lapses += 1
            s = fsrs6_next_stability_forget(d, s, r)
            next_state, next_step = "relearning", 0
            due = now + timedelta(minutes=RELEARNING_STEPS_MIN[0])
        else:
            if elapsed_days < 1.0:
                s = fsrs6_short_term_stability(s, grade)
            else:
                s = fsrs6_next_stability_recall(d, s, r, grade)
            next_state, next_step = "review", 0
            due = now + timedelta(days=fsrs6_interval(s, desired_retention))

    return {
        "state": next_state,
        "stability": round(s, 4),
        "difficulty": round(d, 4),
        "reps": reps,
        "lapses": lapses,
        "step": next_step,
        "lastReview": iso_now(now),
        "due": iso_now(due),
    }


# ─── Formatting & Compact View Helpers ───────────────────────────────────────


def emit(data: Any, as_json: bool, text_renderer: Any = None) -> None:
    if as_json or text_renderer is None:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(text_renderer(data))


def _sanitize_open_step(st: dict[str, Any], reveal: bool) -> dict[str, Any]:
    out = dict(st)
    if not reveal and out.get("status") == "open":
        out.pop("correctAnswer", None)
        out.pop("explanation", None)
    return out


def _sanitize_active_problem(prob: dict[str, Any], reveal: bool) -> dict[str, Any]:
    out = dict(prob)
    if not reveal and out.get("status") == "active":
        out.pop("modelSolution", None)
    return out


def build_compact_session_view(
    rec: dict[str, Any],
    data_dir: Path,
    reveal: bool = False,
    recent_steps: int = 3,
) -> dict[str, Any]:
    """Build a token-efficient view of a session suitable for resuming across turns/chats."""
    steps = rec.get("steps", [])
    open_q = active_question_of(rec)
    older = steps[:-recent_steps] if len(steps) > recent_steps else []
    recent = steps[-recent_steps:] if steps else []

    step_summaries = []
    for st in older:
        resp = st.get("response") or {}
        summary_entry: dict[str, Any] = {
            "id": st.get("id"),
            "phase": st.get("phase"),
            "role": st.get("role"),
            "nodeId": st.get("node_id"),
            "status": st.get("status"),
            "verdict": resp.get("verdict"),
            "diagnosis": resp.get("diagnosis") or "",
        }
        if st.get("method"):
            summary_entry["method"] = st["method"]
        if st.get("masterySignal"):
            summary_entry["masterySignal"] = st["masterySignal"]
        step_summaries.append(summary_entry)

    recent_methods: list[str] = []
    for st in steps:
        if st.get("phase") != "teach" or st.get("status") == "dismissed":
            continue
        label = st.get("method") if st.get("role") == "teach" else st.get("role")
        if label:
            recent_methods.append(str(label))
    recent_methods = recent_methods[-6:]

    out: dict[str, Any] = {
        "id": rec["id"],
        "kind": rec["kind"],
        "title": rec.get("title", ""),
        "discipline": rec.get("discipline", ""),
        "mechanic": rec.get("mechanic", "free"),
        "phase": rec.get("phase", ""),
        "status": rec.get("status", "active"),
        "createdAt": rec.get("createdAt", ""),
        "updatedAt": rec.get("updatedAt", ""),
        "probeAssessment": rec.get("probeAssessment"),
        "totalSteps": len(steps),
        "recentMethods": recent_methods,
        "openQuestion": _sanitize_open_step(open_q, reveal) if open_q else None,
        "olderStepSummaries": step_summaries,
        "recentSteps": [_sanitize_open_step(st, reveal) for st in recent],
        "teacherNoteCount": len(rec.get("teacherNotes", [])),
        "unresolvedUncertainties": [
            u for u in rec.get("uncertainties", []) if not u.get("resolved")
        ],
    }

    if rec.get("plan"):
        statuses = derive_plan_statuses(rec["plan"], steps)
        node_stats = compute_node_stats(rec["plan"], steps)
        out["planStatuses"] = statuses
        out["nodeStats"] = node_stats
        out["planAscii"] = render_plan_ascii(rec["plan"], statuses)
        out["unverifiedVisited"] = [
            nid for nid in statuses["visited"] if node_stats.get(nid, {}).get("verificationState") == "exposure-only"
        ]
        out["needsRepairNodes"] = [
            nid for nid, st in node_stats.items() if st.get("verificationState") == "needs-repair"
        ]

    cal_summary = compute_calibration_summary(steps)
    if cal_summary:
        out["calibration"] = cal_summary

    if rec.get("kind") == "practice":
        graph = load_graph(data_dir) if (rec.get("practice") or {}).get("targets") else None
        out["practiceSummary"] = compute_practice_summary(rec, graph=graph)
        active_p = active_problem_of(rec)
        out["activeProblem"] = _sanitize_active_problem(active_p, reveal) if active_p else None

    return out


def _render_compact_session_text(view: dict[str, Any]) -> str:
    lines = [
        f"Session {view['id']} — {view['title']} [{view['kind']} | phase: {view['phase']} | status: {view['status']}]",
        f"Discipline: {view.get('discipline') or '(none)'} | Mechanic: {view.get('mechanic')} | Updated: {view.get('updatedAt')}",
    ]
    pa = view.get("probeAssessment")
    if pa:
        lines.append(f"\nGoal: {pa.get('goal') or '(unspecified)'}")
        if pa.get("summary"):
            lines.append(f"Baseline: {pa['summary']}")
        lp = pa.get("learnerProfile")
        if lp:
            lp_str = json.dumps(lp, ensure_ascii=False) if isinstance(lp, dict) else str(lp)
            lines.append(f"Learner profile: {lp_str}")
    if view.get("planAscii"):
        lines.append("\n" + view["planAscii"])
    if view.get("needsRepairNodes"):
        lines.append("Needs repair: " + ", ".join(view["needsRepairNodes"]))
    if view.get("unverifiedVisited"):
        lines.append("Visited without active check (delayed-retrieval candidates): " + ", ".join(view["unverifiedVisited"]))
    if view.get("recentMethods"):
        lines.append("\nRecent teaching trail: " + " -> ".join(view["recentMethods"]))
    if not view.get("openQuestion") and view.get("recentSteps"):
        last_st = view["recentSteps"][-1]
        if last_st.get("role") == "teach":
            sig = f" ({last_st['masterySignal']})" if last_st.get("masterySignal") else ""
            lines.append(
                f"Last beat [{last_st['id']} | {last_st.get('method')}{sig} | node: {last_st.get('node_id') or '-'}]: {last_st.get('taught', '')}"
            )
    wr = view.get("warmReactivation")
    if wr and wr.get("recommended"):
        lines.append(f"\nWarm reactivation: {wr['guidance']}")
    cal = view.get("calibration")
    if cal:
        lines.append(
            f"Calibration ({cal['ratedSteps']} rated): {cal['wellCalibratedHits']} well-calibrated, "
            f"{cal['hypercorrectionErrors']} high-conf errors, {cal['underconfidentHits']} underconfident hits"
        )
    if view.get("openQuestion"):
        oq = view["openQuestion"]
        lines.append(
            f"\nOPEN QUESTION [{oq['id']} | {oq.get('role')} | node: {oq.get('node_id') or '-'}]: {oq['question']}"
        )
        if oq.get("options"):
            for opt in oq["options"]:
                lines.append(f"  {opt['letter']}) {opt['label']}")
    if view.get("activeProblem"):
        ap = view["activeProblem"]
        lines.append(
            f"\nACTIVE PRACTICE PROBLEM [{ap['id']} | {ap.get('mode')}]: {ap['statement']}"
        )
    ps = view.get("practiceSummary")
    if ps:
        lines.append(
            f"\nPractice: {ps['totalConcluded']} concluded | {len(ps['retestQueue'])} pending retests"
        )
        if ps.get("recommendedNext"):
            rn = ps["recommendedNext"]
            lines.append(
                f"Recommended next: target={rn['target'] or '(untagged)'} mode={rn['mode']} ({rn['reason']})"
            )
    uncs = view.get("unresolvedUncertainties") or []
    if uncs:
        lines.append("\nUnresolved uncertainties:")
        for u in uncs:
            lines.append(f"  - [{u['id']}] {u['text']}")
    return "\n".join(lines)


# ─── CLI Handlers ────────────────────────────────────────────────────────────


def cmd_init(args: argparse.Namespace, data_dir: Path) -> None:
    (data_dir / "sessions").mkdir(parents=True, exist_ok=True)
    (data_dir / "graph").mkdir(parents=True, exist_ok=True)
    (data_dir / "review").mkdir(parents=True, exist_ok=True)
    ensure_graph_format(data_dir)
    emit(
        {"ok": True, "dataDir": str(data_dir), "version": FORMAT_VERSION},
        args.format == "json",
        lambda d: f"Initialized OpenTutor data dir at {d['dataDir']} (v{d['version']}).",
    )


def cmd_doctor(args: argparse.Namespace, data_dir: Path) -> None:
    """Read-only integrity & health check across sessions, knowledge graph, and review."""
    issues: list[str] = []
    warnings: list[str] = []

    # 1. Sessions check
    sdir = data_dir / "sessions"
    session_count = 0
    active_sessions: list[str] = []
    open_items: list[dict[str, str]] = []
    unresolved_unc = 0
    if sdir.exists():
        for p in sorted(sdir.glob("*.json")):
            session_count += 1
            try:
                rec = read_json_file(p, p.name)
                check_version(rec, p.name)
                if rec.get("status") == "active":
                    active_sessions.append(rec.get("id", p.stem))
                oq = active_question_of(rec)
                if oq:
                    open_items.append({"sessionId": rec.get("id", p.stem), "type": "question", "id": oq["id"]})
                ap = active_problem_of(rec)
                if ap:
                    open_items.append({"sessionId": rec.get("id", p.stem), "type": "problem", "id": ap["id"]})
                unresolved_unc += sum(1 for u in rec.get("uncertainties", []) if not u.get("resolved"))
            except HarnessError as exc:
                issues.append(str(exc))

    # 2. Knowledge graph check
    graph_nodes = 0
    graph_chains = 0
    orphaned_refs = 0
    try:
        graph = load_graph(data_dir)
        graph_nodes = len(graph["nodes"])
        graph_chains = len(graph["chains"])
        warnings.extend(graph["warnings"])
        node_ids = {n["id"] for n in graph["nodes"]}
        for ch in graph["chains"]:
            missing = [ep for ep in [*ch["premises"], ch["conclusion"]] if ep not in node_ids]
            if missing:
                orphaned_refs += len(missing)
                warnings.append(f"Chain {ch['id']} references missing node(s): {', '.join(missing)}")
    except HarnessError as exc:
        issues.append(str(exc))
        node_ids = set()

    # 3. Review store check
    review_targets = 0
    review_cues = 0
    review_due_now = 0
    leeches = 0
    now_dt = utc_now()
    try:
        store = load_review_store(data_dir)
        for tid, t in store["targets"].items():
            review_targets += 1
            cues = t.get("cues", [])
            review_cues += len(cues)
            if not cues:
                warnings.append(f"Review target {tid} has 0 cues.")
            sched = t.get("schedule") or {}
            if int(sched.get("lapses", 0)) >= LEECH_LAPSE_THRESHOLD:
                leeches += 1
            if cues and sched.get("state") != "new" and sched.get("due"):
                try:
                    if parse_iso(sched["due"]) <= now_dt:
                        review_due_now += 1
                except HarnessError:
                    pass
    except HarnessError as exc:
        issues.append(str(exc))

    report = {
        "ok": len(issues) == 0,
        "dataDir": str(data_dir),
        "sessions": {
            "total": session_count,
            "active": active_sessions,
            "openItems": open_items,
            "unresolvedUncertainties": unresolved_unc,
        },
        "graph": {
            "propositions": graph_nodes,
            "chains": graph_chains,
            "orphanedChainRefs": orphaned_refs,
        },
        "review": {
            "targets": review_targets,
            "cues": review_cues,
            "dueNow": review_due_now,
            "leeches": leeches,
        },
        "issues": issues,
        "warnings": warnings,
    }

    def render_doctor(d: dict[str, Any]) -> str:
        status = "HEALTHY" if d["ok"] else "ISSUES FOUND"
        out = [
            f"OpenTutor Doctor ({status}) — {d['dataDir']}",
            f"  Sessions: {d['sessions']['total']} total, {len(d['sessions']['active'])} active, "
            f"{len(d['sessions']['openItems'])} open item(s), {d['sessions']['unresolvedUncertainties']} unresolved uncertainty(s)",
            f"  Graph:    {d['graph']['propositions']} propositions, {d['graph']['chains']} chains, "
            f"{d['graph']['orphanedChainRefs']} orphaned ref(s)",
            f"  Review:   {d['review']['targets']} targets, {d['review']['cues']} cues, "
            f"{d['review']['dueNow']} due now, {d['review']['leeches']} leech(es)",
        ]
        if d["issues"]:
            out.append("Issues:")
            out.extend(f"  [ERROR] {i}" for i in d["issues"])
        if d["warnings"]:
            out.append("Warnings:")
            out.extend(f"  [WARN]  {w}" for w in d["warnings"])
        return "\n".join(out)

    emit(report, args.format == "json", render_doctor)


def cmd_session_new(args: argparse.Namespace, data_dir: Path) -> None:
    now = iso_now()
    sid = new_id("sess")
    targets: list[str] = []
    if args.targets:
        graph = load_graph(data_dir)
        for raw_t in args.targets.split(","):
            raw_t = raw_t.strip()
            if not raw_t:
                continue
            resolved = resolve_target_id(raw_t, graph["nodes"])
            if not resolved:
                raise HarnessError(f"Unknown graph proposition target: {raw_t!r}")
            if resolved not in targets:
                targets.append(resolved)

    rec: dict[str, Any] = {
        "version": FORMAT_VERSION,
        "id": sid,
        "kind": args.kind,
        "title": args.title,
        "discipline": args.discipline or "",
        "mechanic": args.mechanic,
        "phase": "probe" if args.kind == "teach" else "practice",
        "status": "active",
        "createdAt": now,
        "updatedAt": now,
        "probeAssessment": None,
        "plan": None,
        "steps": [],
        "teacherNotes": [],
        "uncertainties": [],
        "practice": {"targets": targets, "problems": []} if args.kind == "practice" else None,
    }
    save_session(data_dir, rec)
    emit(
        {
            "ok": True,
            "sessionId": sid,
            "kind": rec["kind"],
            "phase": rec["phase"],
            "mechanic": rec["mechanic"],
            "title": rec["title"],
            "targets": targets,
        },
        args.format == "json",
        lambda d: f"Created {d['kind']} session {d['sessionId']} ({d['phase']}): {d['title']}",
    )


def cmd_session_list(args: argparse.Namespace, data_dir: Path) -> None:
    sdir = data_dir / "sessions"
    items: list[dict[str, Any]] = []
    if sdir.exists():
        for p in sorted(sdir.glob("*.json")):
            try:
                rec = read_json_file(p, p.name)
                if args.kind and rec.get("kind") != args.kind:
                    continue
                if args.status and rec.get("status", "active") != args.status:
                    continue
                open_q = active_question_of(rec)
                active_p = active_problem_of(rec)
                items.append(
                    {
                        "id": rec.get("id", p.stem),
                        "kind": rec.get("kind", "teach"),
                        "title": rec.get("title", ""),
                        "discipline": rec.get("discipline", ""),
                        "phase": rec.get("phase", ""),
                        "status": rec.get("status", "active"),
                        "stepCount": len(rec.get("steps", [])),
                        "problemCount": len((rec.get("practice") or {}).get("problems", [])),
                        "hasOpenItem": bool(open_q or active_p),
                        "createdAt": rec.get("createdAt", ""),
                        "updatedAt": rec.get("updatedAt", ""),
                    }
                )
            except Exception as exc:
                items.append({"id": p.stem, "error": str(exc)})
    items.sort(key=lambda x: x.get("updatedAt", ""), reverse=True)
    emit(
        {"dataDir": str(data_dir), "sessions": items},
        args.format == "json",
        lambda d: (
            "No saved sessions."
            if not d["sessions"]
            else "\n".join(
                (
                    f"- {s['id']} | ERROR: {s['error']}"
                    if "error" in s
                    else f"- {s['id']} | {s['title']} [{s['kind']}/{s['phase']}/{s['status']}"
                    + (" | OPEN" if s.get("hasOpenItem") else "")
                    + f"] (updated {s['updatedAt']})"
                )
                for s in d["sessions"]
            )
        ),
    )


def cmd_session_show(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    if args.compact:
        view = build_compact_session_view(rec, data_dir, reveal=args.reveal)
        emit(view, args.format == "json", _render_compact_session_text)
        return

    out = json.loads(json.dumps(rec))  # deep copy
    if not args.reveal:
        for st in out.get("steps", []):
            if st.get("status") == "open":
                st.pop("correctAnswer", None)
                st.pop("explanation", None)
        if out.get("practice"):
            for prob in out["practice"].get("problems", []):
                if prob.get("status") == "active":
                    prob.pop("modelSolution", None)
    if out.get("plan"):
        statuses = derive_plan_statuses(out["plan"], out.get("steps", []))
        out["planStatuses"] = statuses
        out["nodeStats"] = compute_node_stats(out["plan"], out.get("steps", []))
        out["planAscii"] = render_plan_ascii(out["plan"], statuses)
    if out.get("kind") == "practice":
        graph = load_graph(data_dir) if (rec.get("practice") or {}).get("targets") else None
        out["practiceSummary"] = compute_practice_summary(rec, graph=graph)
    emit(
        out,
        args.format == "json",
        lambda _: _render_compact_session_text(build_compact_session_view(rec, data_dir, reveal=args.reveal)),
    )


def cmd_session_resume(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    prev_status = rec.get("status", "active")
    prev_updated = rec.get("updatedAt", "")
    elapsed_hours: float | None = None
    if prev_updated:
        try:
            elapsed_hours = round(max(0.0, (utc_now() - parse_iso(prev_updated)).total_seconds() / 3600.0), 1)
        except HarnessError:
            elapsed_hours = None

    reopened = False
    if prev_status != "active":
        rec["status"] = "active"
        rec.pop("closedAt", None)
        save_session(data_dir, rec)
        reopened = True

    view = build_compact_session_view(rec, data_dir, reveal=args.reveal)
    warm_reactivation: dict[str, Any] | None = None
    if (
        elapsed_hours is not None
        and elapsed_hours >= WARM_REACTIVATION_HOURS
        and view.get("openQuestion") is None
        and view.get("activeProblem") is None
    ):
        if rec.get("kind") == "teach" and rec.get("phase") == "teach" and rec.get("steps"):
            ps = view.get("planStatuses") or {}
            focus_nid = ps.get("current") or (ps.get("visited")[-1] if ps.get("visited") else None)
            target_label = f"`{focus_nid}`" if focus_nid else "the previous core mechanism"
            warm_reactivation = {
                "recommended": True,
                "elapsedHours": elapsed_hours,
                "focusNodeId": focus_nid,
                "guidance": (
                    f"Spaced return ({elapsed_hours}h since last activity): open with a 1-turn cold recall "
                    f"or quick transfer question on {target_label} before recapping — turns the break into spaced retrieval."
                ),
            }
        elif rec.get("kind") == "practice" and (view.get("practiceSummary") or {}).get("totalConcluded", 0) > 0:
            warm_reactivation = {
                "recommended": True,
                "elapsedHours": elapsed_hours,
                "focusNodeId": None,
                "guidance": (
                    f"Spaced return ({elapsed_hours}h since last activity): open warm with a low-cue-distance "
                    "recall demand (or queued retest) to reactivate memory before escalating."
                ),
            }

    view["ok"] = True
    view["previousStatus"] = prev_status
    view["reopened"] = reopened
    view["elapsedHours"] = elapsed_hours
    view["warmReactivation"] = warm_reactivation
    emit(view, args.format == "json", _render_compact_session_text)


def cmd_session_extract_context(args: argparse.Namespace, data_dir: Path) -> None:
    """Compile verified teaching beats, prose & check explanations from disk for Stage-1 KG extraction."""
    rec = load_session(data_dir, args.session_id)
    verified_steps = []
    for st in rec.get("steps", []):
        if st.get("phase") != "teach" or st.get("status") == "dismissed":
            continue
        role = st.get("role")
        if role == "teach":
            item: dict[str, Any] = {
                "id": st.get("id"),
                "role": "teach",
                "method": st.get("method"),
                "nodeId": st.get("node_id"),
                "taught": st.get("taught", ""),
            }
            if st.get("relatedNodes"):
                item["relatedNodes"] = st["relatedNodes"]
            if st.get("masterySignal"):
                item["masterySignal"] = st["masterySignal"]
            if st.get("evidence"):
                item["evidence"] = st["evidence"]
            verified_steps.append(item)
            continue

        item = {
            "id": st.get("id"),
            "role": role,
            "nodeId": st.get("node_id"),
            "verdict": (st.get("response") or {}).get("verdict"),
        }
        if st.get("checkType"):
            item["checkType"] = st["checkType"]
        if st.get("taught"):
            item["taught"] = st["taught"]
        if st.get("explanation"):
            item["explanation"] = st["explanation"]
        if role in ("check", "synthesis") and st.get("correctAnswer"):
            item["committedAnswer"] = st["correctAnswer"]
        verified_steps.append(item)

    ctx = {
        "sessionId": rec["id"],
        "title": rec.get("title", ""),
        "discipline": rec.get("discipline", ""),
        "status": rec.get("status", "active"),
        "goal": (rec.get("probeAssessment") or {}).get("goal", ""),
        "planNodes": (rec.get("plan") or {}).get("nodes", []),
        "planEdges": (rec.get("plan") or {}).get("edges", []),
        "teacherNotes": rec.get("teacherNotes", []),
        "verifiedSteps": verified_steps,
        "unresolvedUncertainties": [
            u for u in rec.get("uncertainties", []) if not u.get("resolved")
        ],
    }

    def render_ctx(d: dict[str, Any]) -> str:
        lines = [f"Extraction Context — {d['sessionId']}: {d['title']}"]
        if d["goal"]:
            lines.append(f"Goal: {d['goal']}")
        if d["planNodes"]:
            lines.append("\nPlan DAG Nodes:")
            for n in d["planNodes"]:
                lines.append(f"  - {n['id']}: {n['title']}")
        if d["teacherNotes"]:
            lines.append("\nTeacher Notes (use messageId for provenance):")
            for note in d["teacherNotes"]:
                lines.append(f"  - [{note['id']}] {note['text']}")
        if d["verifiedSteps"]:
            lines.append("\nVerified Teaching Steps:")
            for vs in d["verifiedSteps"]:
                if vs.get("role") == "teach":
                    tag = f"[{vs['id']} | {vs['nodeId']} | teach:{vs.get('method') or 'exposition'}"
                    if vs.get("masterySignal"):
                        tag += f" ({vs['masterySignal']})"
                    tag += "]"
                    bits = [tag]
                else:
                    bits = [f"[{vs['id']} | {vs['nodeId']} | {vs['role']} -> {vs.get('verdict')}]"]
                if vs.get("taught"):
                    bits.append(f"Taught: {vs['taught']}")
                if vs.get("explanation"):
                    bits.append(f"Principle: {vs['explanation']}")
                elif vs.get("committedAnswer"):
                    bits.append(f"Answer: {vs['committedAnswer']}")
                lines.append("  - " + " | ".join(bits))
        return "\n".join(lines)

    emit(ctx, args.format == "json", render_ctx)


def _advancement_advisory(rec: dict[str, Any], target_node_id: str) -> str | None:
    """Non-blocking advisory when building on an unresolved prerequisite or moving off a broken node."""
    plan = rec.get("plan")
    if not plan:
        return None
    valid_ids = {n["id"] for n in plan["nodes"]}
    prior_teach = [
        st
        for st in rec.get("steps", [])
        if st.get("phase") == "teach" and st.get("status") != "dismissed" and st.get("node_id") in valid_ids
    ]
    if not prior_teach:
        return None

    unresolved_by_node: dict[str, str] = {}
    for st in prior_teach:
        nid = st["node_id"]
        role = st.get("role")
        if role in ("check", "synthesis"):
            v = (st.get("response") or {}).get("verdict")
            if v in ("incorrect", "dont_know"):
                unresolved_by_node[nid] = f"last check on `{nid}` had verdict `{v}`"
            elif v in ("correct", "partial"):
                unresolved_by_node.pop(nid, None)
        elif role == "teach":
            sig = st.get("masterySignal")
            if sig == "misconception":
                unresolved_by_node[nid] = f"latest signal on `{nid}` flagged a misconception"
            elif sig == "solid" and (st.get("method") in INTERACTIVE_TEACH_METHODS or str(st.get("evidence", "")).strip()):
                unresolved_by_node.pop(nid, None)

    if not unresolved_by_node:
        return None

    # 1. Check whether any prerequisite ancestor of `target_node_id` is currently unresolved.
    ancestors = plan_ancestors(plan, target_node_id)
    for anc in sorted(ancestors):
        if anc in unresolved_by_node:
            return (
                f"Advancement advisory: prerequisite `{anc}` is unresolved ({unresolved_by_node[anc]}). "
                f"Verify `{anc}` landed (or repair downward) before building `{target_node_id}` on top of it."
            )

    # 2. Check moving laterally/forward off an immediately preceding broken node (unless repairing downward).
    prev_node = prior_teach[-1]["node_id"]
    if prev_node != target_node_id and target_node_id not in plan_ancestors(plan, prev_node):
        if prev_node in unresolved_by_node:
            return (
                f"Advancement advisory: {unresolved_by_node[prev_node]}. "
                "Verify that node landed (or repair downward) before building on top of it."
            )
    return None


def _pedagogical_rhythm_advisory(
    rec: dict[str, Any],
    incoming_role: str,
    incoming_method: str | None = None,
) -> str | None:
    """Gentle non-blocking balance advisory guarding against pure monologue or rigid quiz loops."""
    prior_teach = [
        st for st in rec.get("steps", []) if st.get("phase") == "teach" and st.get("status") != "dismissed"
    ]
    if incoming_role == "teach" and incoming_method in DELIVERY_TEACH_METHODS:
        streak = 0
        for st in reversed(prior_teach):
            if st.get("role") == "teach" and st.get("method") in DELIVERY_TEACH_METHODS:
                streak += 1
            else:
                break
        if streak >= 3:
            return (
                "Pacing advisory: 4+ consecutive delivery beats without active learner engagement — "
                "consider weaving in co-practice, inquiry, dialogue, or a focused check soon."
            )
    elif incoming_role == "check":
        streak = 0
        for st in reversed(prior_teach):
            if st.get("role") == "check" and (st.get("response") or {}).get("verdict") == "correct":
                streak += 1
            else:
                break
        if streak >= 3:
            return (
                "Variety advisory: 4+ consecutive passing checks without other modalities — "
                "consider varying with exposition, worked examples, demonstrations, co-practice, or inquiry where appropriate."
            )
    return None


def cmd_session_teach(args: argparse.Namespace, data_dir: Path) -> None:
    """Log a non-quiz teaching beat (exposition, visual model, worked example, demo, co-practice, inquiry, synthesis, dialogue)."""
    rec = load_session(data_dir, args.session_id)
    if rec["kind"] != "teach":
        raise HarnessError("`session teach` applies only to teaching sessions.")
    ensure_session_writable(rec)
    if rec["phase"] == "probe":
        raise HarnessError(
            "Cannot log a teaching beat during `probe` — conclude calibration with `session probe-done` and create a plan via `session plan` first."
        )
    if not rec.get("plan"):
        raise HarnessError("No plan exists yet — run `session plan` before logging teaching beats.")
    if active_question_of(rec) is not None:
        raise HarnessError(
            "A question is currently open — record or dismiss its answer via `session answer` before logging a new teaching beat."
        )

    has_flag_inputs = any(
        val is not None
        for val in (args.node, args.method, args.summary, args.evidence, args.mastery, args.related_nodes)
    )
    if (args.json is not None or args.file is not None) and has_flag_inputs:
        raise HarnessError("Use either `--json`/`--file` OR inline flags (`--node`, `--method`, `--summary`), not both.")

    if has_flag_inputs:
        payload: dict[str, Any] = {
            "nodeId": args.node or "",
            "method": args.method or "",
            "taught": args.summary or "",
        }
        if args.evidence is not None:
            payload["evidence"] = args.evidence
        if args.mastery is not None:
            payload["masterySignal"] = args.mastery
        if args.related_nodes:
            payload["relatedNodes"] = [x.strip() for x in args.related_nodes.split(",") if x.strip()]
    else:
        payload = read_json_payload(args.json, args.file)
        if not isinstance(payload, dict):
            raise HarnessError("Payload must be a JSON object.")

    node_id = str(payload.get("nodeId") or payload.get("node_id") or "").strip()
    valid_ids = {n["id"] for n in rec["plan"]["nodes"]}
    if node_id not in valid_ids:
        raise HarnessError(
            f"Invalid `nodeId` {node_id!r}. Must be one of: {', '.join(sorted(valid_ids))}."
        )

    method = str(payload.get("method", "")).strip()
    if method not in TEACH_METHODS:
        raise HarnessError(f"Invalid `method` {method!r}; expected one of: {', '.join(TEACH_METHODS)}.")

    taught = str(payload.get("taught") or payload.get("summary") or "").strip()
    if not taught:
        raise HarnessError("`taught` (or `summary`) must be a non-empty summary of what was taught or explored.")

    evidence = str(payload.get("evidence", "")).strip()
    mastery_signal = payload.get("masterySignal")
    if mastery_signal is not None:
        mastery_signal = str(mastery_signal).strip()
        if mastery_signal == "":
            mastery_signal = None
        elif mastery_signal not in MASTERY_SIGNALS:
            raise HarnessError(
                f"Invalid `masterySignal` {mastery_signal!r}; expected one of: {', '.join(MASTERY_SIGNALS)} (or null)."
            )

    related_nodes: list[str] = []
    raw_related = payload.get("relatedNodes")
    if raw_related is not None:
        if not isinstance(raw_related, list):
            raise HarnessError("`relatedNodes` must be an array of plan node IDs.")
        for rn in raw_related:
            rn_s = str(rn).strip()
            if rn_s not in valid_ids:
                raise HarnessError(
                    f"Invalid related node {rn_s!r}. Must be one of: {', '.join(sorted(valid_ids))}."
                )
            if rn_s != node_id and rn_s not in related_nodes:
                related_nodes.append(rn_s)

    fluency_advisory: str | None = None
    if method in DELIVERY_TEACH_METHODS and mastery_signal == "solid" and not evidence:
        fluency_advisory = (
            f"Fluency-illusion advisory: delivery beat `{method}` marked `solid` without observed learner evidence — "
            "verify via self-explanation, co-practice, or a delayed check before treating as solid mastery."
        )

    advisory = _advancement_advisory(rec, node_id) or fluency_advisory or _pedagogical_rhythm_advisory(rec, "teach", method)
    if rec["phase"] == "plan":
        rec["phase"] = "teach"

    step_id = new_id("t")
    step_rec: dict[str, Any] = {
        "id": step_id,
        "phase": "teach",
        "role": "teach",
        "method": method,
        "node_id": node_id,
        "taught": taught,
        "status": "completed",
        "loggedAt": iso_now(),
    }
    if related_nodes:
        step_rec["relatedNodes"] = related_nodes
    if evidence:
        step_rec["evidence"] = evidence
    if mastery_signal:
        step_rec["masterySignal"] = mastery_signal

    rec["steps"].append(step_rec)
    save_session(data_dir, rec)

    emit(
        {
            "ok": True,
            "stepId": step_id,
            "phase": rec["phase"],
            "nodeId": node_id,
            "method": method,
            "masterySignal": mastery_signal,
            "advisory": advisory,
        },
        args.format == "json",
        lambda d: (
            f"Logged teaching beat {d['stepId']} [{d['method']}] on `{d['nodeId']}`"
            + (f" (signal: {d['masterySignal']})" if d.get("masterySignal") else "")
            + (f"\nAdvisory: {d['advisory']}" if d.get("advisory") else "")
        ),
    )


def cmd_session_pose(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    if rec["kind"] != "teach":
        raise HarnessError("`session pose` is for teaching sessions; use `practice pose` for practice sessions.")
    ensure_session_writable(rec)
    if active_question_of(rec) is not None:
        raise HarnessError("A question is already open — record its answer before posing another.")

    payload = read_json_payload(args.json, args.file)
    if not isinstance(payload, dict):
        raise HarnessError("Payload must be a JSON object.")
    question = str(payload.get("question", "")).strip()
    if not question:
        raise HarnessError("`question` must be non-empty.")

    phase = rec["phase"]
    q_format = payload.get("format", rec.get("mechanic", "free"))
    if q_format not in ("mc", "free"):
        raise HarnessError("`format` must be 'mc' or 'free'.")

    role: str
    node_id: str | None = None
    advisory: str | None = None

    if phase == "probe":
        if payload.get("nodeId") or payload.get("node_id"):
            raise HarnessError("Probe-phase questions must NOT carry `nodeId`. Finish probe and plan first.")
        raw_role = str(payload.get("role", "probe")).strip() or "probe"
        if raw_role != "probe":
            raise HarnessError(
                f"Invalid `role` {raw_role!r} during probe phase (omit `role` or set 'probe')."
            )
        role = "probe"
    elif phase in ("plan", "teach"):
        if not rec.get("plan"):
            raise HarnessError("No plan exists yet — run `session plan` before posing teaching questions.")
        role = str(payload.get("role", "")).strip()
        if role not in TEACH_POSE_ROLES:
            raise HarnessError(
                f"Teaching questions require `role` in: {', '.join(TEACH_POSE_ROLES)}."
            )
        node_id = str(payload.get("nodeId") or payload.get("node_id") or "").strip()
        valid_ids = {n["id"] for n in rec["plan"]["nodes"]}
        if node_id not in valid_ids:
            raise HarnessError(
                f"Invalid `nodeId` {node_id!r}. Must be one of: {', '.join(sorted(valid_ids))}."
            )
        advisory = _advancement_advisory(rec, node_id) or _pedagogical_rhythm_advisory(rec, role)
        if phase == "plan":
            rec["phase"] = "teach"
    else:
        raise HarnessError(f"Cannot pose teaching question in phase {phase!r}.")

    committed_answer = str(payload.get("correctAnswer", "")).strip()
    explanation = str(payload.get("explanation", "")).strip()
    taught = str(payload.get("taught", "")).strip()
    check_type = str(payload.get("checkType", "")).strip()
    if not committed_answer:
        raise HarnessError("Commitment rule violation: `correctAnswer` is required before posing.")

    options_out: list[dict[str, str]] | None = None
    display_correct: str | None = None
    if q_format == "mc":
        raw_opts = payload.get("options")
        if not isinstance(raw_opts, list) or len(raw_opts) < 2:
            raise HarnessError("Multiple-choice questions require an `options` array with at least 2 items.")
        if not explanation:
            raise HarnessError("Multiple-choice questions require `explanation` committed before posing.")
        normalized_opts: list[dict[str, str]] = []
        values_seen: set[str] = set()
        for idx, opt in enumerate(raw_opts):
            if isinstance(opt, str):
                val = str(idx + 1)
                lbl = opt.strip()
            elif isinstance(opt, dict):
                lbl = str(opt.get("label", "")).strip()
                val = str(opt.get("value", idx + 1)).strip()
            else:
                raise HarnessError(f"Invalid option at index {idx}.")
            if not lbl:
                raise HarnessError(f"Empty option label at index {idx}.")
            if val in values_seen:
                raise HarnessError(f"Duplicate option value {val!r}.")
            values_seen.add(val)
            normalized_opts.append({"value": val, "label": lbl})
        if committed_answer not in values_seen:
            raise HarnessError(
                f"`correctAnswer` {committed_answer!r} does not match any option value ({sorted(values_seen)})."
            )
        if args.shuffle:
            rng = random.SystemRandom()
            rng.shuffle(normalized_opts)
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        options_out = []
        for idx, opt in enumerate(normalized_opts):
            letter = letters[idx] if idx < len(letters) else str(idx + 1)
            options_out.append({"letter": letter, "value": opt["value"], "label": opt["label"]})
            if opt["value"] == committed_answer:
                display_correct = letter

    step_id = new_id("q")
    step_rec: dict[str, Any] = {
        "id": step_id,
        "phase": "probe" if phase == "probe" else "teach",
        "role": role,
        "format": q_format,
        "node_id": node_id,
        "question": question,
        "options": options_out,
        "correctAnswer": committed_answer,
        "displayCorrectLetter": display_correct,
        "explanation": explanation,
        "status": "open",
        "posedAt": iso_now(),
        "response": None,
    }
    if taught:
        step_rec["taught"] = taught
    if check_type:
        step_rec["checkType"] = check_type
    rec["steps"].append(step_rec)
    save_session(data_dir, rec)

    resp: dict[str, Any] = {
        "ok": True,
        "questionId": step_id,
        "phase": rec["phase"],
        "role": role,
        "nodeId": node_id,
        "format": q_format,
        "options": [{"letter": o["letter"], "label": o["label"]} for o in options_out] if options_out else None,
        "advisory": advisory,
        "note": "Answer committed and stored privately. Pose the question without leaking correctAnswer/explanation.",
    }
    emit(resp, args.format == "json")


def cmd_session_answer(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    ensure_session_writable(rec)
    active = active_question_of(rec)
    if active is None:
        raise HarnessError("No open question in this session.")

    payload = read_json_payload(args.json, args.file)
    if not isinstance(payload, dict):
        raise HarnessError("Payload must be a JSON object.")
    dismissed = bool(payload.get("dismissed", False))
    dont_know = bool(payload.get("dontKnow", False))
    confidence = payload.get("confidence")
    if confidence is not None:
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not (0 <= confidence <= 100):
            raise HarnessError("`confidence` must be a number between 0 and 100 (or null).")
        confidence = int(round(confidence))
    if dont_know or dismissed:
        confidence = None

    learner_answer = str(payload.get("answer", "")).strip()
    thinking = str(payload.get("thinking", "")).strip()
    reading_thinking = str(payload.get("readingThinking", "")).strip()
    diagnosis = str(payload.get("diagnosis", "")).strip()

    warnings: list[str] = []
    mechanical_correct: bool | None = None
    if active["format"] == "mc" and not dont_know and not dismissed and active.get("options"):
        matched_opt = _match_mc_option(learner_answer, active["options"])
        if matched_opt is not None:
            mechanical_correct = matched_opt["value"] == active["correctAnswer"]
        elif learner_answer:
            warnings.append(
                f"Learner answer {learner_answer!r} did not match any displayed MC letter, label, or value."
            )

    verdict = payload.get("verdict")
    if verdict is not None:
        verdict = str(verdict).strip()
        if verdict not in VALID_TEACH_VERDICTS:
            raise HarnessError(
                f"Invalid `verdict` {verdict!r}; expected one of: {', '.join(sorted(VALID_TEACH_VERDICTS))}."
            )
        if dont_know and verdict == "incorrect":
            warnings.append("`dontKnow` is true: normalized verdict from 'incorrect' to 'dont_know' (IDK is an honest gap, never an error).")
            verdict = "dont_know"
    else:
        if dismissed:
            verdict = "dismissed"
        elif dont_know:
            verdict = "dont_know"
        elif mechanical_correct is True:
            verdict = "correct"
        elif mechanical_correct is False:
            verdict = "incorrect"
        else:
            verdict = "evaluated"

    cal_signal, cal_advisory = classify_calibration(
        confidence,
        verdict,
        str(active.get("format") or "free"),
        len(active.get("options") or []),
    )

    active["status"] = "dismissed" if dismissed else "answered"
    active["answeredAt"] = iso_now()
    active["response"] = {
        "answer": learner_answer,
        "dismissed": dismissed,
        "dontKnow": dont_know,
        "confidence": confidence,
        "thinking": thinking,
        "readingThinking": reading_thinking,
        "mechanicalCorrect": mechanical_correct,
        "verdict": verdict,
        "calibrationSignal": cal_signal,
        "diagnosis": diagnosis,
    }
    save_session(data_dir, rec)

    emit(
        {
            "ok": True,
            "questionId": active["id"],
            "verdict": verdict,
            "mechanicalCorrect": mechanical_correct,
            "calibrationSignal": cal_signal,
            "calibrationAdvisory": cal_advisory,
            "committedAnswer": active["correctAnswer"],
            "displayCorrectLetter": active.get("displayCorrectLetter"),
            "committedExplanation": active.get("explanation", ""),
            "warnings": warnings,
        },
        args.format == "json",
        lambda d: (
            f"Recorded [{d['questionId']}] verdict={d['verdict']}"
            + (f" (MC letter {d['displayCorrectLetter']})" if d.get("displayCorrectLetter") else "")
            + (f" | calibration={d['calibrationSignal']}" if d.get("calibrationSignal") else "")
            + f"\nCommitted answer: {d['committedAnswer']}"
            + (f"\nExplanation: {d['committedExplanation']}" if d.get("committedExplanation") else "")
            + (f"\nCalibration advisory: {d['calibrationAdvisory']}" if d.get("calibrationAdvisory") else "")
        ),
    )


def cmd_session_probe_done(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    if rec["kind"] != "teach":
        raise HarnessError("`probe-done` applies only to teaching sessions.")
    ensure_session_writable(rec)
    if rec["phase"] != "probe":
        raise HarnessError(f"Probe is already concluded (current phase: {rec['phase']}).")
    if active_question_of(rec) is not None:
        raise HarnessError("A probe question is still open — resolve it before calling `probe-done`.")

    payload = read_json_payload(args.json, args.file)
    if not isinstance(payload, dict):
        raise HarnessError("Payload must be a JSON object.")
    strands = payload.get("strands")
    if not isinstance(strands, list) or not strands:
        raise HarnessError("`strands` must be a non-empty array of dependency strand assessments.")
    for idx, s in enumerate(strands):
        if not isinstance(s, dict) or not str(s.get("strand", "")).strip() or not str(s.get("assessment", "")).strip():
            raise HarnessError(f"strands[{idx}] requires non-empty `strand` and `assessment`.")

    probe_assessment: dict[str, Any] = {
        "goal": str(payload.get("goal", "")).strip(),
        "strands": strands,
        "summary": str(payload.get("summary", "")).strip(),
        "concludedAt": iso_now(),
    }
    learner_profile = payload.get("learnerProfile")
    if learner_profile is not None:
        if isinstance(learner_profile, str):
            lp_clean = learner_profile.strip()
            if lp_clean:
                probe_assessment["learnerProfile"] = lp_clean
        elif isinstance(learner_profile, dict) and learner_profile:
            probe_assessment["learnerProfile"] = learner_profile
        else:
            raise HarnessError("`learnerProfile` must be a non-empty string or object (or omitted).")

    rec["probeAssessment"] = probe_assessment
    rec["phase"] = "plan"
    save_session(data_dir, rec)
    emit(
        {
            "ok": True,
            "phase": "plan",
            "strandCount": len(strands),
            "note": "Baseline calibration concluded. Build the minimal dependency DAG via `session plan` and align on the roadmap before teaching.",
        },
        args.format == "json",
        lambda d: f"Probe concluded ({d['strandCount']} strand(s)). Phase -> plan.",
    )


def cmd_session_plan(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    if rec["kind"] != "teach":
        raise HarnessError("`session plan` applies only to teaching sessions.")
    ensure_session_writable(rec)
    if rec["phase"] == "probe":
        raise HarnessError("Cannot create a plan during `probe` — conclude the probe with `session probe-done` first.")

    mermaid = read_text_payload(args.mermaid, args.file)
    parsed = parse_mermaid_plan(mermaid)
    structure = analyze_plan_structure(parsed)
    prev_ver = rec["plan"]["version"] if rec.get("plan") else 0
    plan_obj = {
        "version": prev_ver + 1,
        "nodes": parsed["nodes"],
        "edges": parsed["edges"],
        "layers": parsed["layers"],
        "mermaid": mermaid.strip(),
        "updatedAt": iso_now(),
    }
    rec["plan"] = plan_obj
    save_session(data_dir, rec)

    statuses = derive_plan_statuses(plan_obj, rec.get("steps", []))
    ascii_map = render_plan_ascii(plan_obj, statuses)
    confirm_hint = (
        " Present the approach + ASCII roadmap and align with the learner before beginning."
        if rec["phase"] == "plan"
        else " Mid-lesson replan recorded silently; continue teaching."
    )
    result = {
        "ok": True,
        "version": plan_obj["version"],
        "nodeIds": [n["id"] for n in plan_obj["nodes"]],
        "roots": structure["roots"],
        "sinks": structure["sinks"],
        "warnings": structure["warnings"],
        "ascii": ascii_map,
        "reminder": "Use ONLY these exact `nodeIds` on teaching beats (`session teach`) and checks/prompts (`session pose`)." + confirm_hint,
    }
    emit(
        result,
        args.format == "json",
        lambda r: (
            r["ascii"]
            + "\n\nNode IDs: "
            + ", ".join(r["nodeIds"])
            + ("\nWarnings:\n" + "\n".join(f"  - {w}" for w in r["warnings"]) if r["warnings"] else "")
        ),
    )


def cmd_session_note(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    if args.resolve:
        found = False
        for u in rec.get("uncertainties", []):
            if u.get("id") == args.resolve:
                u["resolved"] = True
                u["resolvedAt"] = iso_now()
                found = True
                break
        if not found:
            raise HarnessError(f"Uncertainty not found: {args.resolve}")
        save_session(data_dir, rec)
        emit(
            {"ok": True, "resolvedUncertaintyId": args.resolve},
            args.format == "json",
            lambda d: f"Resolved uncertainty {d['resolvedUncertaintyId']}.",
        )
        return
    text = read_text_payload(args.text, args.file).strip()
    if not text:
        raise HarnessError("Note text must be non-empty.")
    if args.uncertainty:
        uid = new_id("unc")
        rec["uncertainties"].append({"id": uid, "text": text, "resolved": False, "createdAt": iso_now()})
        save_session(data_dir, rec)
        emit(
            {"ok": True, "uncertaintyId": uid},
            args.format == "json",
            lambda d: f"Logged uncertainty {d['uncertaintyId']}.",
        )
    else:
        mid = new_id("msg")
        rec["teacherNotes"].append({"id": mid, "text": text, "createdAt": iso_now()})
        save_session(data_dir, rec)
        emit(
            {"ok": True, "messageId": mid},
            args.format == "json",
            lambda d: f"Logged teacher note {d['messageId']}.",
        )


def cmd_session_close(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    rec["status"] = "paused" if args.pause else "completed"
    rec["closedAt"] = iso_now()
    save_session(data_dir, rec)
    open_unc = [u for u in rec.get("uncertainties", []) if not u.get("resolved")]
    open_q = active_question_of(rec)
    active_p = active_problem_of(rec)
    out: dict[str, Any] = {
        "ok": True,
        "sessionId": rec["id"],
        "status": rec["status"],
        "openQuestionId": open_q["id"] if open_q else None,
        "activeProblemId": active_p["id"] if active_p else None,
        "unresolvedUncertainties": open_unc,
    }
    if rec["kind"] == "practice":
        graph = load_graph(data_dir) if (rec.get("practice") or {}).get("targets") else None
        out["practiceSummary"] = compute_practice_summary(rec, graph=graph)
    emit(
        out,
        args.format == "json",
        lambda d: (
            f"Session {d['sessionId']} marked {d['status']}."
            + (f" Open question: {d['openQuestionId']}." if d.get("openQuestionId") else "")
            + (f" Active problem: {d['activeProblemId']}." if d.get("activeProblemId") else "")
            + (
                f" Unresolved uncertainties: {len(d['unresolvedUncertainties'])}."
                if d["unresolvedUncertainties"]
                else ""
            )
        ),
    )


# ─── Practice CLI Handlers ───────────────────────────────────────────────────


def cmd_practice_pose(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    if rec["kind"] != "practice":
        raise HarnessError("`practice pose` requires a practice session (`session new --kind practice`).")
    ensure_session_writable(rec)
    if active_problem_of(rec) is not None:
        raise HarnessError("A practice problem is already active — run `practice conclude` before posing the next.")

    payload = read_json_payload(args.json, args.file)
    if not isinstance(payload, dict):
        raise HarnessError("Payload must be a JSON object.")
    statement = str(payload.get("statement", "")).strip()
    mode = str(payload.get("mode", "")).strip()
    modifier = payload.get("modifier")
    model_solution = str(payload.get("modelSolution", "")).strip()

    if not statement:
        raise HarnessError("`statement` is required.")
    if mode not in PRACTICE_MODES:
        raise HarnessError(f"`mode` must be one of: {', '.join(PRACTICE_MODES)}.")
    if modifier is not None and modifier not in PRACTICE_MODIFIERS:
        raise HarnessError(f"`modifier` must be one of: {', '.join(PRACTICE_MODIFIERS)} (or null).")
    if not model_solution:
        raise HarnessError("Commitment rule violation: `modelSolution` must be committed BEFORE posing.")

    resolved_targets: list[str] = []
    raw_targets = payload.get("targets")
    if raw_targets:
        if not isinstance(raw_targets, list):
            raise HarnessError("`targets` must be an array of proposition IDs (or omitted).")
        graph = load_graph(data_dir)
        for t in raw_targets:
            rid = resolve_target_id(str(t), graph["nodes"])
            if not rid:
                raise HarnessError(
                    f"Unknown target proposition {t!r}. Omit `targets` for untagged free-form practice."
                )
            if rid not in resolved_targets:
                resolved_targets.append(rid)

    summary_before = compute_practice_summary(rec)
    seed_targets = rec["practice"].get("targets", [])
    single_seed_only = len(seed_targets) == 1 and set(seed_targets) == set(resolved_targets)
    interleaving_warning = None
    if (
        resolved_targets
        and summary_before["lastTargets"]
        and set(summary_before["lastTargets"]) == set(resolved_targets)
        and not single_seed_only
    ):
        interleaving_warning = (
            "Interleaving notice: same target(s) as the immediately preceding problem. "
            "Prefer switching targets unless only one target exists."
        )

    retests_pid = payload.get("retestsProblemId")
    if retests_pid is not None:
        retests_pid = validate_safe_id(str(retests_pid), "retestsProblemId")
        existing_pids = {p["id"] for p in rec["practice"].get("problems", [])}
        if retests_pid not in existing_pids:
            raise HarnessError(
                f"Unknown `retestsProblemId` {retests_pid!r}: no such problem in session {rec['id']}."
            )

    pid = new_id("prob")
    prob = {
        "id": pid,
        "status": "active",
        "mode": mode,
        "modifier": modifier,
        "targets": resolved_targets,
        "retestsProblemId": retests_pid,
        "statement": statement,
        "modelSolution": model_solution,
        "posedAt": iso_now(),
        "hints": [],
        "outcome": None,
        "verdict": None,
        "rung": None,
        "missClass": None,
        "retest": False,
    }
    rec["practice"]["problems"].append(prob)
    save_session(data_dir, rec)

    emit(
        {
            "ok": True,
            "problemId": pid,
            "mode": mode,
            "modifier": modifier,
            "targets": resolved_targets,
            "interleavingWarning": interleaving_warning,
            "note": "Model solution committed privately. Pose ONLY the statement; never announce the target proposition.",
        },
        args.format == "json",
        lambda d: (
            f"Posed practice problem {d['problemId']} [{d['mode']}"
            + (f" + {d['modifier']}" if d.get("modifier") else "")
            + "]"
            + (f"\nWARNING: {d['interleavingWarning']}" if d.get("interleavingWarning") else "")
        ),
    )


def cmd_practice_hint(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    ensure_session_writable(rec)
    prob = active_problem_of(rec)
    if prob is None:
        raise HarnessError("No active practice problem.")
    if args.rung not in HINT_RUNGS:
        raise HarnessError(f"`--rung` must be one of: {', '.join(HINT_RUNGS)}.")
    prob["hints"].append({"rung": args.rung, "note": args.note or "", "at": iso_now()})
    save_session(data_dir, rec)
    highest = max(prob["hints"], key=lambda h: HINT_RUNGS.index(h["rung"]))["rung"]
    emit(
        {"ok": True, "problemId": prob["id"], "highestRung": highest, "hintCount": len(prob["hints"])},
        args.format == "json",
        lambda d: f"Logged hint on {d['problemId']} (highest rung: {d['highestRung']}, total: {d['hintCount']}).",
    )


def cmd_practice_conclude(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    ensure_session_writable(rec)
    prob = active_problem_of(rec)
    if prob is None:
        raise HarnessError("No active practice problem to conclude.")

    payload = read_json_payload(args.json, args.file)
    if not isinstance(payload, dict):
        raise HarnessError("Payload must be a JSON object.")
    outcome = str(payload.get("outcome", "")).strip()
    verdict = str(payload.get("verdict", "")).strip()
    rung = payload.get("rung")
    miss_class = payload.get("missClass")
    retest = bool(payload.get("retest", False))

    if outcome not in PRACTICE_OUTCOMES:
        raise HarnessError(f"`outcome` must be one of: {', '.join(PRACTICE_OUTCOMES)}.")
    if not verdict:
        raise HarnessError("`verdict` is required.")
    if rung is not None and rung not in HINT_RUNGS:
        raise HarnessError(f"`rung` must be one of {HINT_RUNGS} or null.")
    if miss_class is not None and miss_class not in MISS_CLASSES:
        raise HarnessError(f"`missClass` must be one of {MISS_CLASSES} or null.")

    # Auto-derive highest rung if hints were logged and caller omitted rung.
    if rung is None and prob.get("hints"):
        rung = max(prob["hints"], key=lambda h: HINT_RUNGS.index(h["rung"]))["rung"]
    if outcome == "solved" and rung is not None:
        raise HarnessError(
            f"Honest-verdict guard: hint rung {rung} was used — record outcome as 'solvedWithHints', not 'solved'."
        )
    if outcome == "solvedWithHints" and rung is None:
        raise HarnessError(
            "Honest-verdict guard: `outcome: 'solvedWithHints'` requires logged hints (`practice hint`) or explicit `rung`."
        )

    prob["status"] = "concluded"
    prob["outcome"] = outcome
    prob["verdict"] = verdict
    prob["rung"] = rung
    prob["missClass"] = miss_class
    prob["retest"] = retest
    prob["concludedAt"] = iso_now()
    save_session(data_dir, rec)

    graph = load_graph(data_dir) if (rec.get("practice") or {}).get("targets") else None
    summary = compute_practice_summary(rec, graph=graph)
    queued_now = any(item["problemId"] == prob["id"] for item in summary["retestQueue"])
    repair_advisory = (
        "Structural gap detected: pause drilling this target and offer a brief visual/worked-example repair "
        "(or pivot to Teaching) before retesting on a fresh surface."
        if miss_class == "structural"
        else None
    )
    emit(
        {
            "ok": True,
            "problemId": prob["id"],
            "outcome": outcome,
            "rung": rung,
            "missClass": miss_class,
            "retest": retest,
            "queuedForRetest": queued_now,
            "revealedSolution": prob["modelSolution"],
            "retestQueueCount": len(summary["retestQueue"]),
            "difficultyZone": summary["difficultyZone"],
            "zoneGuidance": summary["zoneGuidance"],
            "repairAdvisory": repair_advisory,
            "recommendedNext": summary["recommendedNext"],
            "pauseReminder": "PAUSE LAW: Reveal solution and brief closing credit, then STOP. Do NOT pose the next problem until the learner explicitly asks to move on.",
        },
        args.format == "json",
        lambda d: (
            f"Concluded {d['problemId']} | outcome={d['outcome']}"
            + (f" | rung={d['rung']}" if d.get("rung") else "")
            + (f" | miss={d['missClass']}" if d.get("missClass") else "")
            + f" | retestQueue={d['retestQueueCount']} | zone={d['difficultyZone']}"
            + f"\nModel solution:\n{d['revealedSolution']}"
            + (f"\nRepair advisory: {d['repairAdvisory']}" if d.get("repairAdvisory") else "")
            + (f"\nChallenge zone: {d['zoneGuidance']}" if d.get("zoneGuidance") else "")
            + f"\n\n{d['pauseReminder']}"
        ),
    )


def cmd_practice_status(args: argparse.Namespace, data_dir: Path) -> None:
    rec = load_session(data_dir, args.session_id)
    if rec["kind"] != "practice":
        raise HarnessError("Not a practice session.")
    graph = load_graph(data_dir) if (rec.get("practice") or {}).get("targets") else None
    summary = compute_practice_summary(rec, graph=graph)

    def render_status(d: dict[str, Any]) -> str:
        rate_s = f" (recent clean: {int(round(d['recentCleanRate'] * 100))}%)" if d.get("recentCleanRate") is not None else ""
        lines = [
            f"Practice Status — {d['totalConcluded']} concluded | active: {d['activeProblemId'] or 'none'} "
            f"| retest queue: {len(d['retestQueue'])} | zone: {d['difficultyZone']}{rate_s}"
        ]
        if d.get("zoneGuidance"):
            lines.append(f"Zone guidance: {d['zoneGuidance']}")
        if d.get("recommendedNext"):
            rn = d["recommendedNext"]
            lines.append(
                f"Recommended next: target={rn['target'] or '(untagged)'} | mode={rn['mode']} | difficulty={rn['difficultyGuidance']} ({rn['reason']})"
            )
            if rn.get("confusableCandidates"):
                cands_s = ", ".join(f"{c['name']} ({c['id']})" for c in rn["confusableCandidates"])
                lines.append(f"Confusable/related rivals: {cands_s}")
        if d["targetEvidence"]:
            lines.append("\nTarget Evidence:")
            for tid, st in d["targetEvidence"].items():
                modes = ",".join(st["demonstratedModes"]) or "-"
                flag = " [RETEST]" if st["needsRetest"] else ""
                lines.append(
                    f"  - {tid}: {st['cleanSolves']}/{st['attempts']} clean | modes=[{modes}] | next={st['nextMode']} ({st['difficultyGuidance']}){flag}"
                )
        if d["retestQueue"]:
            lines.append("\nRetest Queue:")
            for item in d["retestQueue"]:
                tgts = ",".join(item["targets"]) or "(untagged)"
                lines.append(
                    f"  - {item['problemId']} | targets={tgts} | mode={item['mode']} | outcome={item['outcome']} | rung={item['rung'] or '-'}"
                )
        return "\n".join(lines)

    emit(summary, args.format == "json", render_status)


# ─── Graph CLI Handlers ──────────────────────────────────────────────────────


def cmd_graph_sessions(args: argparse.Namespace, data_dir: Path) -> None:
    graph = load_graph(data_dir)
    sources = load_sources(data_dir)
    counts: dict[str, int] = defaultdict(int)
    for n in graph["nodes"]:
        bs = birth_source_of(n)
        if bs:
            counts[bs] += 1

    entries: list[dict[str, Any]] = []
    for sid, count in counts.items():
        meta = sources.get(sid, {})
        entries.append(
            {
                "id": sid,
                "label": meta.get("label", sid),
                "kind": meta.get("kind", "session" if sid.startswith("sess_") else "file"),
                "propositions": count,
                "createdAt": meta.get("createdAt"),
                "updatedAt": meta.get("updatedAt"),
            }
        )
    entries.sort(key=lambda e: (e.get("updatedAt") or "", e.get("createdAt") or "", e["id"]), reverse=True)
    emit(
        {"dataDir": str(data_dir), "sessions": entries, "warnings": graph["warnings"]},
        args.format == "json",
        lambda d: (
            "Knowledge graph is empty."
            if not d["sessions"]
            else "\n".join(
                f"{i}. {s['label']} ({s['kind']}, {s['propositions']} prop{'s' if s['propositions'] != 1 else ''}, updated {s['updatedAt'] or 'unknown'}) — id: {s['id']}"
                for i, s in enumerate(d["sessions"], 1)
            )
        ),
    )


def cmd_graph_propositions(args: argparse.Namespace, data_dir: Path) -> None:
    graph = load_graph(data_dir)
    nodes = graph["nodes"]
    if args.session:
        nodes = [n for n in nodes if birth_source_of(n) == args.session]
    nodes.sort(key=lambda n: n["id"])
    if args.full:
        out_nodes = nodes
    else:
        out_nodes = [{"id": n["id"], "name": n["name"], "birthSource": birth_source_of(n)} for n in nodes]
    emit(
        {"count": len(out_nodes), "propositions": out_nodes, "warnings": graph["warnings"]},
        args.format == "json",
        lambda d: (
            "No propositions found."
            if not d["propositions"]
            else "\n".join(
                (
                    f"- {p['id']} | {p['name']}: {p['statement']}"
                    if args.full
                    else f"- {p['id']} | {p['name']}"
                )
                for p in d["propositions"]
            )
        ),
    )


def cmd_graph_inspect(args: argparse.Namespace, data_dir: Path) -> None:
    """Inspect a single proposition with its incoming/outgoing chains and review cues."""
    graph = load_graph(data_dir)
    resolved = resolve_target_id(args.node_id, graph["nodes"])
    if not resolved:
        raise HarnessError(f"Proposition not found: {args.node_id!r}")
    nodes_by_id = {n["id"]: n for n in graph["nodes"]}
    node = nodes_by_id[resolved]
    name_by_id = {n["id"]: n["name"] for n in graph["nodes"]}

    def format_chain(c: dict[str, Any]) -> dict[str, Any]:
        return {
            **c,
            "readable": " ∧ ".join(name_by_id.get(p, p) for p in c["premises"])
            + " ⇒ "
            + name_by_id.get(c["conclusion"], c["conclusion"]),
        }

    incoming = [format_chain(c) for c in graph["chains"] if c["conclusion"] == resolved]
    outgoing = [format_chain(c) for c in graph["chains"] if resolved in c["premises"]]
    siblings = find_related_siblings(graph, resolved, limit=5)
    store = load_review_store(data_dir)
    rev_target = store["targets"].get(resolved)

    result = {
        "proposition": node,
        "incomingChains": incoming,
        "outgoingChains": outgoing,
        "relatedSiblings": siblings,
        "review": {
            "cueCount": len(rev_target.get("cues", [])) if rev_target else 0,
            "schedule": rev_target.get("schedule") if rev_target else None,
            "cues": rev_target.get("cues", []) if rev_target else [],
        },
    }

    def render_inspect(d: dict[str, Any]) -> str:
        p = d["proposition"]
        lines = [f"{p['id']} | {p['name']}", f"  Statement: {p['statement']}"]
        if p.get("altNames"):
            lines.append(f"  Alt names: {', '.join(p['altNames'])}")
        if p.get("aliases"):
            lines.append(f"  Aliases:   {'; '.join(p['aliases'])}")
        srcs = list(dict.fromkeys(pt.get("sourceId", "") for pt in p.get("provenance", [])))
        lines.append(f"  Sources:   {', '.join(srcs) or '(none)'}")
        if d["incomingChains"]:
            lines.append("\nDerived from (incoming chains):")
            lines.extend(f"  - [{c['id']}] {c['readable']}" for c in d["incomingChains"])
        if d["outgoingChains"]:
            lines.append("\nUsed to derive (outgoing chains):")
            lines.extend(f"  - [{c['id']}] {c['readable']}" for c in d["outgoingChains"])
        if d.get("relatedSiblings"):
            lines.append("\nRelated/confusable neighbors:")
            lines.extend(f"  - {s['id']} | {s['name']} ({s['relation']})" for s in d["relatedSiblings"])
        rev = d["review"]
        if rev["cueCount"]:
            lines.append(
                f"\nReview cues: {rev['cueCount']} (state: {(rev['schedule'] or {}).get('state')}, due: {(rev['schedule'] or {}).get('due')})"
            )
        return "\n".join(lines)

    emit(result, args.format == "json", render_inspect)


def cmd_graph_chains(args: argparse.Namespace, data_dir: Path) -> None:
    graph = load_graph(data_dir)
    name_by_id = {n["id"]: n["name"] for n in graph["nodes"]}
    chains = graph["chains"]
    if args.node:
        chains = [c for c in chains if c["conclusion"] == args.node or args.node in c["premises"]]
    if args.session:
        chains = [c for c in chains if any(pt.get("sourceId") == args.session for pt in c.get("provenance", []))]
    rendered = [
        {
            **c,
            "readable": " ∧ ".join(name_by_id.get(p, p) for p in c["premises"])
            + " ⇒ "
            + name_by_id.get(c["conclusion"], c["conclusion"]),
        }
        for c in chains
    ]
    emit(
        {"count": len(rendered), "chains": rendered, "warnings": graph["warnings"]},
        args.format == "json",
        lambda d: (
            "No reasoning chains found."
            if not d["chains"]
            else "\n".join(f"- [{c['id']}] {c['readable']}" for c in d["chains"])
        ),
    )


def cmd_graph_find(args: argparse.Namespace, data_dir: Path) -> None:
    graph = load_graph(data_dir)
    pattern = args.query.strip()
    if not pattern:
        raise HarnessError("Query must be non-empty.")
    if "*" in pattern:
        rx = re.compile("^" + re.escape(pattern).replace(r"\*", ".*") + "$", re.IGNORECASE | re.DOTALL)
        matcher = lambda s: bool(rx.search(s))
    else:
        low = pattern.lower()
        matcher = lambda s: low in s.lower()

    hits = []
    for n in graph["nodes"]:
        haystacks = [n["name"], n["statement"], *n.get("aliases", []), *n.get("altNames", [])]
        if any(matcher(h) for h in haystacks):
            hits.append(n)
    emit(
        {"query": pattern, "count": len(hits), "matches": hits},
        args.format == "json",
        lambda d: (
            f"No matches for {d['query']!r}."
            if not d["matches"]
            else "\n".join(f"- {n['id']} | {n['name']}: {n['statement']}" for n in d["matches"])
        ),
    )


def cmd_graph_digest(args: argparse.Namespace, data_dir: Path) -> None:
    if args.file_source and args.source_id:
        raise HarnessError("Provide either positional `source_id` or `--file-source`, not both.")
    if args.file_source:
        sid = source_id_for_path(args.file_source)
    elif args.source_id:
        sid = args.source_id
    else:
        raise HarnessError("Provide a `source_id` or `--file-source <path>`.")

    graph = load_graph(data_dir)
    name_by_id = {n["id"]: n["name"] for n in graph["nodes"]}
    ours = [n for n in graph["nodes"] if any(pt.get("sourceId") == sid for pt in n.get("provenance", []))]
    our_chains = [
        c for c in graph["chains"] if any(pt.get("sourceId") == sid for pt in c.get("provenance", []))
    ]
    lines: list[str] = []
    if ours or our_chains:
        lines.append("THE GRAPH SO FAR — reference these IDs verbatim:")
        for n in ours:
            stmt = re.sub(r"\s+", " ", n["statement"]).strip()
            lines.append(f"  {n['id']} | {n['name']} | {stmt}")
        if our_chains:
            lines.append("DERIVATIONS ALREADY RECORDED:")
            for c in our_chains:
                names = " ∧ ".join(name_by_id.get(p, p) for p in c["premises"])
                conc_name = name_by_id.get(c["conclusion"], c["conclusion"])
                lines.append(f"  [{' + '.join(c['premises'])} ⇒ {c['conclusion']}]  {names} ⇒ {conc_name}")
    digest_text = "\n".join(lines)
    emit(
        {"sourceId": sid, "nodeCount": len(ours), "chainCount": len(our_chains), "digest": digest_text},
        args.format == "json",
        lambda d: d["digest"] or "(No propositions extracted from this source yet.)",
    )


def cmd_graph_candidates(args: argparse.Namespace, data_dir: Path) -> None:
    graph = load_graph(data_dir)
    payload = read_json_payload(args.json, args.file)
    requests = payload.get("propositions") if isinstance(payload, dict) else payload
    if not isinstance(requests, list) or not requests:
        raise HarnessError("Expected a non-empty list of proposed propositions (or `{propositions: [...]}`).")
    result = bm25_candidate_search(graph["nodes"], requests, page_size=args.limit)
    emit(result, args.format == "json")


def cmd_graph_merge(args: argparse.Namespace, data_dir: Path) -> None:
    payload = read_json_payload(args.json, args.file)
    if not isinstance(payload, dict):
        raise HarnessError("Merge payload must be a JSON object.")
    source_id = args.source
    if args.file_source:
        source_id = source_id or source_id_for_path(args.file_source)
        source_kind = "file"
        label = args.label or args.file_source
    else:
        if not source_id:
            raise HarnessError("Provide `--source <id>` or `--file-source <path>`.")
        source_kind = args.source_kind
        label = args.label or source_id
    res = merge_graph_findings(data_dir, source_id, source_kind, label, payload)
    emit(res, args.format == "json")


def cmd_graph_stats(args: argparse.Namespace, data_dir: Path) -> None:
    graph = load_graph(data_dir)
    sources = load_sources(data_dir)
    node_ids = {n["id"] for n in graph["nodes"]}
    conclusions = {c["conclusion"] for c in graph["chains"]}
    premises = {p for c in graph["chains"] for p in c["premises"]}
    roots = [n["id"] for n in graph["nodes"] if n["id"] not in conclusions and n["id"] in premises]
    isolated = [n["id"] for n in graph["nodes"] if n["id"] not in conclusions and n["id"] not in premises]
    orphaned = sum(
        1 for c in graph["chains"] for ep in [*c["premises"], c["conclusion"]] if ep not in node_ids
    )
    emit(
        {
            "dataDir": str(data_dir),
            "propositions": len(graph["nodes"]),
            "chains": len(graph["chains"]),
            "sources": len(sources),
            "foundationNodes": len(roots),
            "isolatedNodes": len(isolated),
            "orphanedChainRefs": orphaned,
            "warnings": graph["warnings"],
        },
        args.format == "json",
        lambda d: (
            f"Knowledge Graph ({d['dataDir']}): {d['propositions']} propositions, {d['chains']} chains, "
            f"{d['sources']} sources ({d['foundationNodes']} foundations, {d['isolatedNodes']} standalone)"
            + (f" | {d['orphanedChainRefs']} orphaned ref(s)" if d["orphanedChainRefs"] else "")
        ),
    )


# ─── Spaced Recall Review CLI Handlers ───────────────────────────────────────


def cmd_review_add_cue(args: argparse.Namespace, data_dir: Path) -> None:
    store = load_review_store(data_dir)
    payload = read_json_payload(args.json, args.file)
    items = payload if isinstance(payload, list) else [payload]
    graph = load_graph(data_dir)
    nodes_by_id = {n["id"]: n for n in graph["nodes"]}
    sources = load_sources(data_dir)

    added: list[dict[str, str]] = []
    warnings: list[str] = []
    now = iso_now()

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            raise HarnessError(f"Cue item [{idx}] must be an object.")
        question = str(item.get("question", "")).strip()
        answer = str(item.get("answer", "")).strip()
        if not question or not answer:
            raise HarnessError(f"Cue item [{idx}] requires non-empty `question` and `answer`.")
        prop_id = str(item.get("propositionId") or "").strip()
        if prop_id:
            validate_safe_id(prop_id, "propositionId")
            node = nodes_by_id.get(prop_id)
            name = str(item.get("name") or (node["name"] if node else prop_id)).strip()
            bs = birth_source_of(node) if node else None
            default_deck = (sources.get(bs, {}).get("label") if bs else None) or "General"
        else:
            prop_id = new_id("card")
            name = str(item.get("name") or question[:48]).strip()
            default_deck = "General"
        deck = str(item.get("deck") or default_deck).strip()

        target = store["targets"].get(prop_id)
        if target is None:
            target = {
                "id": prop_id,
                "name": name,
                "decks": [deck],
                "cues": [],
                "schedule": {
                    "state": "new",
                    "stability": 0.0,
                    "difficulty": 0.0,
                    "reps": 0,
                    "lapses": 0,
                    "step": 0,
                    "lastReview": None,
                    "due": now,
                },
                "pinnedCueId": None,
                "createdAt": now,
            }
            store["targets"][prop_id] = target
        elif deck not in target["decks"]:
            target["decks"].append(deck)

        norm_q = re.sub(r"\s+", " ", question).lower()
        if any(re.sub(r"\s+", " ", c.get("question", "")).lower() == norm_q for c in target["cues"]):
            warnings.append(f"Cue item [{idx}] duplicates an existing question on target {prop_id}.")

        cue_id = new_id("cue")
        target["cues"].append(
            {
                "id": cue_id,
                "question": question,
                "answer": answer,
                "lastRating": None,
                "lastReviewedAt": None,
                "createdAt": now,
            }
        )
        added.append({"targetId": prop_id, "cueId": cue_id, "deck": deck})

    save_review_store(data_dir, store)
    emit(
        {"ok": True, "addedCount": len(added), "added": added, "warnings": warnings},
        args.format == "json",
        lambda d: f"Added {d['addedCount']} cue(s)." + (f" Warnings: {len(d['warnings'])}" if d["warnings"] else ""),
    )


def _select_cue(target: dict[str, Any]) -> dict[str, Any]:
    cues = target.get("cues") or []
    if not cues:
        raise HarnessError(f"Review target {target.get('id', '?')!r} has no cues attached.")
    pinned = target.get("pinnedCueId")
    if target["schedule"]["state"] in ("learning", "relearning") and pinned:
        for c in cues:
            if c["id"] == pinned:
                return c

    # Prefer unrated cues, then lowest recent rating, then least-recently reviewed (ensures rotation).
    def cue_priority(c: dict[str, Any]) -> tuple[int, str, str]:
        lr = c.get("lastRating")
        score = 0 if lr is None else FSRS_RATINGS.get(lr, 3)
        return (score, str(c.get("lastReviewedAt") or ""), c["id"])

    return min(cues, key=cue_priority)


def cmd_review_due(args: argparse.Namespace, data_dir: Path) -> None:
    validate_positive_int(args.limit, "limit")
    if args.new_limit is not None and args.new_limit < 0:
        raise HarnessError("`--new-limit` must be >= 0.")

    store = load_review_store(data_dir)
    now = parse_iso(args.now) if args.now else utc_now()
    if args.cram:
        cram_cards: list[dict[str, Any]] = []
        for tid, t in sorted(store["targets"].items()):
            if args.deck and args.deck not in t.get("decks", []):
                continue
            for c in t.get("cues", []):
                cram_cards.append(
                    {
                        "targetId": tid,
                        "name": t["name"],
                        "decks": t["decks"],
                        "state": t["schedule"]["state"],
                        "cueId": c["id"],
                        "question": c["question"],
                        "answer": c["answer"] if args.reveal else "(hidden until recall attempt)",
                    }
                )
        emit(
            {
                "now": iso_now(now),
                "mode": "cram",
                "note": "Extra practice mode does not change your review schedule — do NOT call `review rate`.",
                "queue": cram_cards[: args.limit],
            },
            args.format == "json",
            lambda d: (
                "No cues available for cram mode."
                if not d["queue"]
                else f"Cram Queue ({len(d['queue'])} cue(s), unscheduled):\n"
                + "\n".join(f"  - [{c['targetId']}/{c['cueId']}] {c['question']}" for c in d["queue"])
            ),
        )
        return

    today_key = now.strftime("%Y-%m-%d")
    new_limit = args.new_limit if args.new_limit is not None else int(store.get("dailyNewLimit", 20))

    intro_counts: dict[str, int] = defaultdict(int)
    for t in store["targets"].values():
        intro_day = t.get("introducedDay")
        if intro_day == today_key:
            for dk in t.get("decks", []):
                intro_counts[dk] += 1

    learning_ready: list[dict[str, Any]] = []
    review_due: list[dict[str, Any]] = []
    new_items: list[dict[str, Any]] = []

    for tid, t in store["targets"].items():
        if not t.get("cues"):
            continue
        if args.deck and args.deck not in t.get("decks", []):
            continue
        sched = t["schedule"]
        state = sched["state"]
        due_dt = parse_iso(sched["due"])
        cue = _select_cue(t)
        retrievability: float | None = None
        if state == "review" and sched.get("lastReview"):
            elapsed_d = max(0.0, (now - parse_iso(sched["lastReview"])).total_seconds() / 86400.0)
            retrievability = round(fsrs6_retrievability(elapsed_d, float(sched.get("stability", 0.1))), 3)
        card_out = {
            "targetId": tid,
            "name": t["name"],
            "decks": t["decks"],
            "state": state,
            "due": sched["due"],
            "retrievability": retrievability,
            "cueId": cue["id"],
            "question": cue["question"],
            "answer": cue["answer"] if args.reveal else "(hidden until recall attempt)",
        }
        if state in ("learning", "relearning"):
            if due_dt <= now:
                learning_ready.append(card_out)
        elif state == "review":
            if due_dt <= now:
                review_due.append(card_out)
        else:
            check_decks = [args.deck] if args.deck else t.get("decks", ["General"])
            if any(intro_counts[dk] < new_limit for dk in check_decks):
                new_items.append(card_out)

    learning_ready.sort(key=lambda c: c["due"])
    review_due.sort(key=lambda c: c["due"])
    new_items.sort(key=lambda c: c["targetId"])

    admitted_new: list[dict[str, Any]] = []
    running_intros = dict(intro_counts)
    for item in new_items:
        check_decks = [args.deck] if args.deck else item["decks"]
        if any(running_intros.get(dk, 0) < new_limit for dk in check_decks):
            admitted_new.append(item)
            for dk in item["decks"]:
                running_intros[dk] = running_intros.get(dk, 0) + 1

    ordered = (learning_ready + review_due + admitted_new)[: args.limit]
    emit(
        {
            "now": iso_now(now),
            "counts": {
                "learningReady": len(learning_ready),
                "reviewDue": len(review_due),
                "newAdmissible": len(admitted_new),
            },
            "queue": ordered,
        },
        args.format == "json",
        lambda d: (
            "No cards due right now."
            if not d["queue"]
            else f"Due Queue ({d['counts']['learningReady']} learning, {d['counts']['reviewDue']} review, {d['counts']['newAdmissible']} new):\n"
            + "\n".join(
                f"  - [{c['targetId']}/{c['cueId']} | {c['state']}"
                + (f" | R={int(round(c['retrievability'] * 100))}%" if c.get("retrievability") is not None else "")
                + f"] {c['question']}"
                for c in d["queue"]
            )
        ),
    )


def cmd_review_rate(args: argparse.Namespace, data_dir: Path) -> None:
    store = load_review_store(data_dir)
    target = store["targets"].get(args.target_id)
    if target is None:
        raise HarnessError(f"Review target not found: {args.target_id}")
    if not target.get("cues"):
        raise HarnessError(f"Review target {args.target_id!r} has no cues to rate.")
    now = parse_iso(args.now) if args.now else utc_now()

    cue_id = args.cue
    if not cue_id:
        cue_id = _select_cue(target)["id"]
    matched_cue = None
    for c in target["cues"]:
        if c["id"] == cue_id:
            matched_cue = c
            break
    if matched_cue is None:
        raise HarnessError(f"Cue {cue_id!r} not found on target {args.target_id}.")

    was_new = target["schedule"]["state"] == "new"
    next_sched = apply_fsrs6_review(
        target["schedule"],
        args.rating,
        now,
        desired_retention=float(store.get("desiredRetention", 0.90)),
    )
    target["schedule"] = next_sched
    matched_cue["lastRating"] = args.rating
    matched_cue["lastReviewedAt"] = iso_now(now)
    if was_new:
        target["introducedDay"] = now.strftime("%Y-%m-%d")
    if next_sched["state"] in ("learning", "relearning"):
        target["pinnedCueId"] = cue_id
    else:
        target["pinnedCueId"] = None

    is_leech = next_sched["lapses"] >= LEECH_LAPSE_THRESHOLD
    leech_notice = (
        f"Leech alert ({next_sched['lapses']} lapses): consider repairing the underlying understanding "
        "in a short Teach/Practice session or rewriting this cue instead of brute-force repetition."
        if is_leech
        else None
    )

    save_review_store(data_dir, store)
    emit(
        {
            "ok": True,
            "targetId": args.target_id,
            "cueId": cue_id,
            "rating": args.rating,
            "answer": matched_cue["answer"],
            "schedule": next_sched,
            "isLeech": is_leech,
            "leechNotice": leech_notice,
        },
        args.format == "json",
        lambda d: (
            f"Rated {d['targetId']}/{d['cueId']} -> {d['rating']} | state={d['schedule']['state']} "
            f"| stability={d['schedule']['stability']}d | due={d['schedule']['due']}"
            + (f"\n[LEECH] {d['leechNotice']}" if d.get("leechNotice") else "")
        ),
    )


def cmd_review_stats(args: argparse.Namespace, data_dir: Path) -> None:
    store = load_review_store(data_dir)
    now = parse_iso(args.now) if args.now else utc_now()
    by_state = {"new": 0, "learning": 0, "review": 0, "relearning": 0}
    overdue = 0
    due_now = 0
    due_today = 0
    end_today = now.replace(hour=23, minute=59, second=59)
    leeches: list[dict[str, Any]] = []
    deck_counts: dict[str, int] = defaultdict(int)
    cue_total = 0

    for tid, t in store["targets"].items():
        if not t.get("cues"):
            continue
        if args.deck and args.deck not in t.get("decks", []):
            continue
        cue_total += len(t["cues"])
        for dk in t.get("decks", []):
            deck_counts[dk] += 1
        sched = t["schedule"]
        st = sched["state"]
        by_state[st] = by_state.get(st, 0) + 1
        if int(sched.get("lapses", 0)) >= LEECH_LAPSE_THRESHOLD:
            leeches.append({"targetId": tid, "name": t["name"], "lapses": sched["lapses"]})
        if st != "new":
            due_dt = parse_iso(sched["due"])
            if due_dt <= now:
                due_now += 1
                if due_dt < now:
                    overdue += 1
            elif due_dt <= end_today:
                due_today += 1

    emit(
        {
            "targets": sum(by_state.values()),
            "cues": cue_total,
            "byState": by_state,
            "overdue": overdue,
            "dueNow": due_now,
            "dueToday": due_today,
            "leechCount": len(leeches),
            "leeches": leeches,
            "decks": dict(sorted(deck_counts.items())),
            "desiredRetention": store.get("desiredRetention", 0.90),
        },
        args.format == "json",
        lambda d: (
            f"Review Stats: {d['targets']} target(s), {d['cues']} cue(s) | "
            f"new={d['byState']['new']}, learning={d['byState']['learning']}, "
            f"review={d['byState']['review']}, relearning={d['byState']['relearning']} | "
            f"dueNow={d['dueNow']}, laterToday={d['dueToday']}, leeches={d['leechCount']}"
        ),
    )


def cmd_review_list(args: argparse.Namespace, data_dir: Path) -> None:
    store = load_review_store(data_dir)
    rows: list[dict[str, Any]] = []
    for tid, t in sorted(store["targets"].items()):
        if args.deck and args.deck not in t.get("decks", []):
            continue
        sched = t["schedule"]
        if args.state and sched.get("state") != args.state:
            continue
        if args.leeches and int(sched.get("lapses", 0)) < LEECH_LAPSE_THRESHOLD:
            continue
        rows.append(
            {
                "targetId": tid,
                "name": t["name"],
                "decks": t.get("decks", []),
                "state": sched["state"],
                "due": sched["due"],
                "lapses": sched.get("lapses", 0),
                "cues": t.get("cues", []),
            }
        )
    emit(
        {"count": len(rows), "targets": rows},
        args.format == "json",
        lambda d: (
            "No matching review targets."
            if not d["targets"]
            else "\n".join(
                f"- {t['targetId']} | {t['name']} [{t['state']}, lapses={t['lapses']}, cues={len(t['cues'])}]\n"
                + "\n".join(f"    * {c['id']}: {c['question']}" for c in t["cues"])
                for t in d["targets"]
            )
        ),
    )


def cmd_review_remove_cue(args: argparse.Namespace, data_dir: Path) -> None:
    store = load_review_store(data_dir)
    found_tid: str | None = None
    for tid, t in list(store["targets"].items()):
        cues = t.get("cues", [])
        new_cues = [c for c in cues if c.get("id") != args.cue_id]
        if len(new_cues) != len(cues):
            found_tid = tid
            t["cues"] = new_cues
            if t.get("pinnedCueId") == args.cue_id:
                t["pinnedCueId"] = None
            if not new_cues and not args.keep_empty:
                del store["targets"][tid]
            break
    if found_tid is None:
        raise HarnessError(f"Cue not found: {args.cue_id}")
    save_review_store(data_dir, store)
    pruned = found_tid not in store["targets"]
    emit(
        {"ok": True, "removedCueId": args.cue_id, "targetId": found_tid, "targetPruned": pruned},
        args.format == "json",
        lambda d: f"Removed cue {d['removedCueId']} from {d['targetId']}" + (" (pruned empty target)." if d["targetPruned"] else "."),
    )


# ─── Argument Parser ─────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="opentutor.py",
        description="OpenTutor — zero-dependency adaptive learning harness state & knowledge-graph engine.",
    )
    p.add_argument("--data-dir", default=None, help="Override learning data directory (default: ~/.local/share/opentutor).")
    p.add_argument("--format", choices=("json", "text"), default="json", help="Output format (default: json).")

    sub = p.add_subparsers(dest="group", required=True)

    # init
    sp_init = sub.add_parser("init", help="Initialize learning data directories.")
    sp_init.set_defaults(func=cmd_init)

    # doctor
    sp_doc = sub.add_parser("doctor", help="Run read-only integrity diagnostics across sessions, graph, and review.")
    sp_doc.set_defaults(func=cmd_doctor)

    # session
    sp_sess = sub.add_parser("session", help="Manage teaching/probing sessions, plans, and commitments.")
    ssub = sp_sess.add_subparsers(dest="action", required=True)

    s_new = ssub.add_parser("new", help="Create a new teaching or practice session.")
    s_new.add_argument("--kind", choices=("teach", "practice"), default="teach")
    s_new.add_argument("--title", required=True, help="Session title / learning goal label.")
    s_new.add_argument("--discipline", default="", help="Optional discipline label (e.g. physics, history, law).")
    s_new.add_argument("--mechanic", choices=("mc", "free"), default="free", help="Default format for formal checks or probes (free or mc).")
    s_new.add_argument("--targets", default="", help="Comma-separated graph proposition IDs/names for practice.")
    s_new.set_defaults(func=cmd_session_new)

    s_list = ssub.add_parser("list", help="List saved sessions.")
    s_list.add_argument("--kind", choices=("teach", "practice"), default=None)
    s_list.add_argument("--status", choices=("active", "paused", "completed"), default=None)
    s_list.set_defaults(func=cmd_session_list)

    s_show = ssub.add_parser("show", help="Show session state and derived plan progress.")
    s_show.add_argument("session_id")
    s_show.add_argument("--compact", action="store_true", help="Token-efficient summary with recent steps and open items.")
    s_show.add_argument("--reveal", action="store_true", help="Include hidden commitments for open items.")
    s_show.set_defaults(func=cmd_session_show)

    s_res = ssub.add_parser("resume", help="Reactivate a paused/completed session (or inspect active) and show compact resume brief.")
    s_res.add_argument("session_id")
    s_res.add_argument("--reveal", action="store_true", help="Include hidden commitments for open items.")
    s_res.set_defaults(func=cmd_session_resume)

    s_ext = ssub.add_parser("extract-context", help="Compile verified session material from disk for Stage-1 graph extraction.")
    s_ext.add_argument("session_id")
    s_ext.set_defaults(func=cmd_session_extract_context)

    s_teach = ssub.add_parser(
        "teach",
        help="Log a teaching beat (exposition, visual-model, worked-example, demonstration, co-practice, inquiry, synthesis, dialogue).",
    )
    s_teach.add_argument("session_id")
    s_teach.add_argument("--json", default=None)
    s_teach.add_argument("--file", default=None)
    s_teach.add_argument("--node", default=None, help="Plan node slug covered by this beat.")
    s_teach.add_argument("--method", choices=TEACH_METHODS, default=None, help="Pedagogical method used.")
    s_teach.add_argument("--summary", default=None, help="Standalone summary of what was taught, demonstrated, or discovered.")
    s_teach.add_argument("--evidence", default=None, help="Observed learner reasoning or engagement signal.")
    s_teach.add_argument("--mastery", choices=MASTERY_SIGNALS, default=None, help="Qualitative mastery signal (solid/developing/fragile/misconception).")
    s_teach.add_argument("--related-nodes", default=None, help="Comma-separated extra plan node slugs touched (e.g. for synthesis).")
    s_teach.set_defaults(func=cmd_session_teach)

    s_pose = ssub.add_parser("pose", help="Commit answer/criteria and open a probe, predict, inquiry, check, or synthesis prompt.")
    s_pose.add_argument("session_id")
    s_pose.add_argument("--json", default=None)
    s_pose.add_argument("--file", default=None)
    s_pose.add_argument("--shuffle", action="store_true", help="Randomize displayed MC option order.")
    s_pose.set_defaults(func=cmd_session_pose)

    s_ans = ssub.add_parser("answer", help="Record learner response, thinking, confidence, and reveal commitment.")
    s_ans.add_argument("session_id")
    s_ans.add_argument("--json", default=None)
    s_ans.add_argument("--file", default=None)
    s_ans.set_defaults(func=cmd_session_answer)

    s_pd = ssub.add_parser("probe-done", help="Record structured Baseline Assessment and transition probe -> plan.")
    s_pd.add_argument("session_id")
    s_pd.add_argument("--json", default=None)
    s_pd.add_argument("--file", default=None)
    s_pd.set_defaults(func=cmd_session_probe_done)

    s_plan = ssub.add_parser("plan", help="Validate Mermaid DAG plan, persist it, and render layered ASCII map.")
    s_plan.add_argument("session_id")
    s_plan.add_argument("--mermaid", default=None)
    s_plan.add_argument("--file", default=None)
    s_plan.set_defaults(func=cmd_session_plan)

    s_note = ssub.add_parser("note", help="Record teacher prose passage (for provenance) or flag/resolve uncertainty.")
    s_note.add_argument("session_id")
    s_note.add_argument("--text", default=None)
    s_note.add_argument("--file", default=None)
    s_note.add_argument("--uncertainty", action="store_true", help="Flag an unresolved doubt to revisit at session end.")
    s_note.add_argument("--resolve", default=None, help="Mark an existing uncertainty ID as resolved.")
    s_note.set_defaults(func=cmd_session_note)

    s_close = ssub.add_parser("close", help="Mark session completed or paused and list unresolved uncertainties.")
    s_close.add_argument("session_id")
    s_close.add_argument("--pause", action="store_true")
    s_close.set_defaults(func=cmd_session_close)

    # practice
    sp_prac = sub.add_parser("practice", help="Run adaptive inactive-retrieval practice problem lifecycle.")
    psub = sp_prac.add_subparsers(dest="action", required=True)

    p_pose = psub.add_parser("pose", help="Commit modelSolution and open one practice problem.")
    p_pose.add_argument("session_id")
    p_pose.add_argument("--json", default=None)
    p_pose.add_argument("--file", default=None)
    p_pose.set_defaults(func=cmd_practice_pose)

    p_hint = psub.add_parser("hint", help="Log a hint-ladder rung (R0-R5) on the active problem.")
    p_hint.add_argument("session_id")
    p_hint.add_argument("--rung", required=True, choices=HINT_RUNGS)
    p_hint.add_argument("--note", default="")
    p_hint.set_defaults(func=cmd_practice_hint)

    p_conc = psub.add_parser("conclude", help="Conclude active problem, reveal committed solution, update retest queue.")
    p_conc.add_argument("session_id")
    p_conc.add_argument("--json", default=None)
    p_conc.add_argument("--file", default=None)
    p_conc.set_defaults(func=cmd_practice_conclude)

    p_stat = psub.add_parser("status", help="Show target evidence matrix, mode progression, retest queue, and recommendation.")
    p_stat.add_argument("session_id")
    p_stat.set_defaults(func=cmd_practice_status)

    # graph
    sp_graph = sub.add_parser("graph", help="Query, audit, and merge the persistent proposition & chain graph.")
    gsub = sp_graph.add_subparsers(dest="action", required=True)

    g_sess = gsub.add_parser("sessions", help="List birth sources (teaching sessions & imported files).")
    g_sess.set_defaults(func=cmd_graph_sessions)

    g_props = gsub.add_parser("propositions", help="List propositions (names only by default; --full for statements).")
    g_props.add_argument("--session", default=None, help="Filter to propositions born in this source ID.")
    g_props.add_argument("--full", action="store_true", help="Include full statements, aliases, and provenance.")
    g_props.set_defaults(func=cmd_graph_propositions)

    g_insp = gsub.add_parser("inspect", help="Inspect one proposition with its incoming/outgoing chains and review cues.")
    g_insp.add_argument("node_id", help="Proposition ID or exact name.")
    g_insp.set_defaults(func=cmd_graph_inspect)

    g_ch = gsub.add_parser("chains", help="List jointly-entailing reasoning chains.")
    g_ch.add_argument("--node", default=None, help="Filter to chains involving this proposition ID.")
    g_ch.add_argument("--session", default=None, help="Filter to chains asserted by this source ID.")
    g_ch.set_defaults(func=cmd_graph_chains)

    g_find = gsub.add_parser("find", help="Search propositions by substring or wildcard (*).")
    g_find.add_argument("query")
    g_find.set_defaults(func=cmd_graph_find)

    g_dig = gsub.add_parser("digest", help="Render THE GRAPH SO FAR digest for incremental same-source extraction.")
    g_dig.add_argument("source_id", nargs="?", default=None)
    g_dig.add_argument("--file-source", default=None, help="Resolve deterministic src_ ID from a file path.")
    g_dig.set_defaults(func=cmd_graph_digest)

    g_cand = gsub.add_parser("candidates", help="Multilingual BM25 lexical + stem-ngram candidate search for identity auditing.")
    g_cand.add_argument("--json", default=None)
    g_cand.add_argument("--file", default=None)
    g_cand.add_argument("--limit", type=int, default=5)
    g_cand.set_defaults(func=cmd_graph_candidates)

    g_merge = gsub.add_parser("merge", help="Deterministically merge audited propositions, links, and chains.")
    g_merge.add_argument("--source", default=None, help="Source ID (session ID or src_...).")
    g_merge.add_argument("--source-kind", choices=("session", "file"), default="session")
    g_merge.add_argument("--file-source", default=None, help="File path for notes import (hashes to deterministic src_ ID).")
    g_merge.add_argument("--label", default="", help="Human-readable display label for the source.")
    g_merge.add_argument("--json", default=None)
    g_merge.add_argument("--file", default=None)
    g_merge.set_defaults(func=cmd_graph_merge)

    g_stat = gsub.add_parser("stats", help="Show knowledge graph summary statistics.")
    g_stat.set_defaults(func=cmd_graph_stats)

    # review
    sp_rev = sub.add_parser("review", help="Proposition-level spaced recall cues with FSRS-6 scheduling.")
    rsub = sp_rev.add_subparsers(dest="action", required=True)

    r_add = rsub.add_parser("add-cue", help="Add one or more recall cue cards attached to a proposition or target.")
    r_add.add_argument("--json", default=None)
    r_add.add_argument("--file", default=None)
    r_add.set_defaults(func=cmd_review_add_cue)

    r_due = rsub.add_parser("due", help="List ready learning, due review, and admissible new review cues.")
    r_due.add_argument("--deck", default=None)
    r_due.add_argument("--limit", type=int, default=20)
    r_due.add_argument("--new-limit", type=int, default=None)
    r_due.add_argument("--reveal", action="store_true")
    r_due.add_argument("--cram", action="store_true", help="Extra practice over all cues without schedule changes.")
    r_due.add_argument("--now", default=None, help="Override ISO timestamp (useful for testing).")
    r_due.set_defaults(func=cmd_review_due)

    r_rate = rsub.add_parser("rate", help="Submit self-rating (again/hard/good/easy) and update FSRS-6 schedule.")
    r_rate.add_argument("target_id")
    r_rate.add_argument("--rating", required=True, choices=("again", "hard", "good", "easy"))
    r_rate.add_argument("--cue", default=None)
    r_rate.add_argument("--now", default=None)
    r_rate.set_defaults(func=cmd_review_rate)

    r_stat = rsub.add_parser("stats", help="Show spaced-repetition library counts, due summary, and leeches.")
    r_stat.add_argument("--deck", default=None)
    r_stat.add_argument("--now", default=None)
    r_stat.set_defaults(func=cmd_review_stats)

    r_list = rsub.add_parser("list", help="List review targets and cues (filter by deck, state, or leeches).")
    r_list.add_argument("--deck", default=None)
    r_list.add_argument("--state", choices=("new", "learning", "review", "relearning"), default=None)
    r_list.add_argument("--leeches", action="store_true", help="Show only leech targets (lapses >= 4).")
    r_list.set_defaults(func=cmd_review_list)

    r_rm = rsub.add_parser("remove-cue", help="Remove a cue by ID (prunes target if empty unless --keep-empty).")
    r_rm.add_argument("cue_id")
    r_rm.add_argument("--keep-empty", action="store_true")
    r_rm.set_defaults(func=cmd_review_remove_cue)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    data_dir = resolve_data_dir(args.data_dir)
    try:
        args.func(args, data_dir)
        return 0
    except HarnessError as exc:
        err = {"ok": False, "error": str(exc)}
        if args.format == "json":
            print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
