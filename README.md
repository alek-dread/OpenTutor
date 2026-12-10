# OpenTutor — Universal Adaptive Learning Agent Skill

**OpenTutor** is a zero-dependency, universal [Agent Skills](https://agentskills.io) package built from scratch for **Antigravity CLI** (and compatible Agent Skills clients). It reproduces the core pedagogical methodology, deterministic session machinery, adaptive practice engine, persistent knowledge graph, and spaced recall scheduler of [LearnHarness](https://github.com/amosblomqvist/learnharness)—without requiring a separate desktop app, web server, database, or external dependencies.

## Why OpenTutor

Most AI tutoring prompts devolve into passive lecturing or repetitive flashcards. OpenTutor reproduces LearnHarness's rigorous learning loop directly inside your terminal:

1. **Measure (Baseline Probing)**: Checks your prior knowledge graph first, clarifies a concrete learning goal, and uses binary-search probing across dependency strands to bracket what you reliably reason from (**floor**) and where reasoning runs out (**ceiling**), reading your *thinking out loud* alongside explicit and implicit confidence cues.
2. **Plan (Minimal Dependency DAG)**: Builds the smallest dependency graph from your current floor to the goal, stress-tests every root to ensure it is an *unconditional truth*, validates acyclicity, permanent slugs, and connectivity, and renders a terminal-friendly layered ASCII map for your confirmation before teaching begins. Rewrites dynamically mid-lesson whenever your live reasoning reveals a different boundary.
3. **Teach (Two Principles, One Step at a Time)**:
   - **Principle i — Unconditional truths first**: Caveat-free foundations the brain commits to safely.
   - **Principle ii — Motivated discovery**: Every derived step answers *"how could I have discovered this?"* so loose facts collapse into generators (**the click**).
   - **Predict → Teach → Check**: Sharply separates low-stakes productive-failure predictions from single-claim mastery checks, pre-commits answers/explanations before posing, enforces advancement gates, and uses contrastive counterfactuals to repair persistent misconceptions before anything is built on top.
4. **Practice (Inactive-State Retrieval)**: Separate practice sessions draw from your knowledge graph (`graph inspect` neighborhood awareness), files, free-form topics, or outside problems. Moves straight into interleaved problems across three prerequisite-ordered modes (**Recall → Discrimination → Composition**) with three modifiers (**reverse**, **discriminate**, **probe-premises**), an **R0–R5 hint ladder**, a 5-class miss taxonomy, strict **Pause Law** after concluding, deterministic next-demand recommendations, and **mode-parity fresh-surface retests** before closing.
5. **Persistent Knowledge Graph & Notes Import**: Objective, standalone propositions and jointly-entailing reasoning chains (`premises[] ⇒ conclusion`) stored as plain human-inspectable JSONL. Uses a 3-stage pipeline: **Digest-Aware Extraction** (including disk-backed `session extract-context` across conversations) **→ Multilingual BM25 Identity Audit** (word + stem-ngram + CJK tokenization) **→ Deterministic Merge & Cycle-Safe Chain Simplification** (`prefer-fewest-premises` + strict `ancestry-cover`).
6. **Spaced Recall Review (FSRS-6)**: Optional proposition-level cue cards scheduled with deterministic FSRS-6, automatic multi-cue rotation, cue maintenance (`list` / `remove-cue`), and leech detection (`lapses >= 4`).
7. **Universal Across Disciplines**: Designed from the ground up for STEM, humanities, law, philosophy, medicine, languages, music, and practical skills.

## Architecture

```text
skills/opentutor/
├── SKILL.md                      # Concise progressive-disclosure orchestrator (<200 lines)
├── references/                   # Loaded on demand per mode
│   ├── probe.md                  # Phase 1: Baseline probing & explicit/implicit confidence reading
│   ├── plan-and-teach.md         # Phase 2 & 3: Minimal DAG planning, Two Principles, Predict-Teach-Check
│   ├── practice.md               # Inactive-retrieval practice, R0-R5 hints, Pause Law, mode-parity retests
│   ├── knowledge-graph.md        # 3-stage extraction, multilingual BM25 audit, merge & chain simplification
│   └── review.md                 # Proposition->Cue design, FSRS-6 review loop, leech & cue maintenance
└── scripts/
    └── opentutor.py              # Single zero-dependency Python 3.10+ stdlib engine
```

### Engine Command Overview

- **`session`**: `new`, `list`, `show [--compact]`, `resume`, `extract-context`, `probe-done`, `plan`, `pose`, `answer`, `note`, `close`
- **`practice`**: `pose`, `hint`, `conclude`, `status`
- **`graph`**: `sessions`, `propositions`, `inspect`, `chains`, `find`, `digest`, `candidates`, `merge`, `stats`
- **`review`**: `add-cue`, `due`, `rate`, `stats`, `list`, `remove-cue`
- **`init` / `doctor`**: initialize storage or run read-only integrity diagnostics across sessions, graph, and review stores.

### Local Learning Data

Persistent local learning records live in `~/.local/share/opentutor` (overrideable via `OPENTUTOR_DATA_DIR` or `--data-dir`), completely separate from the skill installation directory:

```text
<data-dir>/
├── sessions/<session-id>.json    # Session phases, plans, committed answers, practice evidence
├── graph/
│   ├── nodes.jsonl               # Append-only propositions & equivalence link appends
│   ├── chains.jsonl              # Joint-premise reasoning chains (simplified deterministically)
│   ├── sources.json              # Birth-source metadata (sessions & imported files)
│   └── format.json               # Schema version stamp (v1)
└── review/cards.json             # Optional proposition-level FSRS-6 cues & schedules
```

If `python3` is unavailable in an environment, every pedagogical protocol still runs cleanly in plain-file fallback mode.

## Installation & Upgrading in Antigravity CLI

Install or upgrade `skills/opentutor` into your Antigravity CLI global skills folder (existing learning data in `~/.local/share/opentutor` is stored separately and preserved automatically):

```bash
mkdir -p ~/.gemini/antigravity-cli/skills
rm -rf ~/.gemini/antigravity-cli/skills/opentutor
cp -r skills/opentutor ~/.gemini/antigravity-cli/skills/opentutor
```

In a running Antigravity CLI session, refresh skills with `/skills reload` (or start a new session), then invoke directly via `/opentutor` or naturally ask to master, practice, import notes, resume a session, or review a subject.

Verify your installation and existing learning records at any time with:

```bash
python3 -B ~/.gemini/antigravity-cli/skills/opentutor/scripts/opentutor.py --format text doctor
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
