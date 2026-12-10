# OpenTutor — Universal Adaptive Learning Agent Skill

**OpenTutor** is a zero-dependency, universal [Agent Skills](https://agentskills.io) package built for **Antigravity CLI** (and compatible Agent Skills clients). It delivers deep, adaptive, multi-modal tutoring—paired with a deterministic session engine, inactive-retrieval practice, a persistent proposition and reasoning-chain knowledge graph, and FSRS-6 spaced recall scheduling—without requiring a separate desktop app, web server, database, or external dependencies.

## Why OpenTutor

Most AI tutoring prompts fall into one of two traps: passive walls of text, or a monotonous, fragmented `"question → answer → explanation"` quiz treadmill. OpenTutor v2.0 avoids both extremes by adapting the teaching method to the **nature of the material**, the **learner's level and cognitive load**, and **pedagogical purpose**:

1. **Calibrate Proportionally (Baseline & Goal)**: Checks your prior knowledge graph and local files first, frames a concrete learning goal, and calibrates depth proportionally to what is actually unknown—fast-tracking (0–1 turn) when your starting point is already clear, or using brisk binary-search probes (1–4 turns) across dependency strands when mapping uneven prior knowledge.
2. **Plan (Minimal Dependency DAG Roadmap)**: Builds the smallest dependency graph from your current floor to the goal, stress-tests every root to ensure caveat-free foundations (or explicitly scoped foundational models), validates acyclicity, permanent slugs, and connectivity, and renders a terminal-friendly layered ASCII roadmap. Nodes are **conceptual landmarks** (not rigid micro-turns), and the map adapts silently mid-lesson whenever live thinking reveals a different boundary.
3. **Teach Adaptively (Multi-Modal Repertoire — No Rigid Cycle)**:
   - **Coherent Theoretical Exposition (`exposition`)**: Uninterrupted, logically structured conceptual arcs and derivations with advance organizers—never chopped into artificial quiz fragments.
   - **Visual & Intuitive Models (`visual-model`)**: ASCII/Unicode diagrams, state/memory layouts, timelines, multiple representations, and explicitly bounded analogies.
   - **Annotated Worked Examples (`worked-example`)**: Complete walkthroughs exposing expert decision-making, invariant checks, and avoided traps before demanding cold performance.
   - **Live Demonstrations & Contrasting Cases (`demonstration`)**: Step-by-step execution traces, side-by-side minimal pairs differing in one critical variable, annotated primary sources, and minimal non-destructive live CLI/code experiments.
   - **Guided Co-Practice (`co-practice`)**: Collaborative problem-solving with faded scaffolding bridging worked examples to independence.
   - **Exploratory & Discovery Learning (`inquiry`)**: Posing genuine anomalies, puzzles, or *"what if?"* experiments to hypothesize, test, and crystallize principles when prerequisites are held.
   - **Strategic Verification & Consolidation (`check` / `synthesis`)**: Purposeful, pre-committed checks placed at load-bearing milestones, scaffolding fade-out, suspected fragility, or capstone synthesis—varying forms (application, bug/fallacy diagnosis, counterfactual perturbation, Feynman explain-back, discrimination, MC) with honest grading and contrastive-counterfactual repair for sticky misconceptions.
4. **Independent Practice (Inactive-State Retrieval)**: Separate practice sessions draw from your knowledge graph (`graph inspect` neighborhood awareness), files, free-form topics, or outside problems. Moves straight into interleaved problems across three prerequisite-ordered modes (**Recall → Discrimination → Composition**) with three modifiers (**reverse**, **discriminate**, **probe-premises**), an **R0–R5 hint ladder**, a 5-class miss taxonomy (with clean micro-repair or Teach pivot on structural gaps), strict **Pause Law**, deterministic next-demand recommendations, and **mode-parity fresh-surface retests**.
5. **Persistent Knowledge Graph & Notes Import**: Objective, standalone propositions and jointly-entailing reasoning chains (`premises[] ⇒ conclusion`) stored as plain human-inspectable JSONL. Uses a 3-stage pipeline: **Digest-Aware Extraction** (compiling both multi-modal `session teach` beats and verified checks via disk-backed `session extract-context`) **→ Multilingual BM25 Identity Audit** (word + stem-ngram + CJK tokenization) **→ Deterministic Merge & Cycle-Safe Chain Simplification** (`prefer-fewest-premises` + strict `ancestry-cover`).
6. **Spaced Recall Review (FSRS-6)**: Optional proposition-level cue cards scheduled with deterministic FSRS-6, automatic multi-cue rotation, cue maintenance (`list` / `remove-cue`), and leech detection (`lapses >= 4`).
7. **Universal Across Disciplines**: Designed from the ground up for STEM, humanities, law, philosophy, medicine, languages, music, and practical skills.

## Architecture

```text
skills/opentutor/
├── SKILL.md                      # Concise progressive-disclosure orchestrator (<150 lines)
├── references/                   # Loaded on demand per mode
│   ├── probe.md                  # Phase 1: Proportional baseline calibration & learner profile
│   ├── plan-and-teach.md         # Phase 2 & 3: Minimal DAG roadmap & adaptive multi-modal pedagogy
│   ├── practice.md               # Inactive-retrieval practice, R0-R5 hints, Pause Law, mode-parity retests
│   ├── knowledge-graph.md        # 3-stage extraction, multilingual BM25 audit, merge & chain simplification
│   └── review.md                 # Proposition->Cue design, FSRS-6 review loop, leech & cue maintenance
└── scripts/
    └── opentutor.py              # Single zero-dependency Python 3.10+ stdlib engine
```

### Engine Command Overview

- **`session`**: `new`, `list`, `show [--compact]`, `resume`, `extract-context`, `probe-done`, `plan`, `teach`, `pose`, `answer`, `note`, `close`
- **`practice`**: `pose`, `hint`, `conclude`, `status`
- **`graph`**: `sessions`, `propositions`, `inspect`, `chains`, `find`, `digest`, `candidates`, `merge`, `stats`
- **`review`**: `add-cue`, `due`, `rate`, `stats`, `list`, `remove-cue`
- **`init` / `doctor`**: initialize storage or run read-only integrity diagnostics across sessions, graph, and review stores.

### Local Learning Data

Persistent local learning records live in `~/.local/share/opentutor` (overrideable via `OPENTUTOR_DATA_DIR` or `--data-dir`), completely separate from the skill installation directory:

```text
<data-dir>/
├── sessions/<session-id>.json    # Session phases, plans, teaching beats, committed checks, practice evidence
├── graph/
│   ├── nodes.jsonl               # Append-only propositions & equivalence link appends
│   ├── chains.jsonl              # Joint-premise reasoning chains (simplified deterministically)
│   ├── sources.json              # Birth-source metadata (sessions & imported files)
│   └── format.json               # Schema version stamp (v1, backward-compatible)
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
