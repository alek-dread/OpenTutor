# OpenTutor

A personal AI tutor built as an [Agent Skill](https://agentskills.io) for **Antigravity CLI** and compatible coding/terminal agents.

Learn any subject deeply—programming, math, physics, history, law, medicine, languages, or music—with zero external dependencies and all progress saved locally on your machine.

## Why OpenTutor?

Most AI tutoring prompts fall into two traps: endless walls of text, or a rigid `"question → answer → explanation"` quiz loop. OpenTutor teaches the way a good mentor does:

- **Adapts to the topic and your level.** Combines clear theory, visual diagrams (concreteness fading), annotated & faded worked examples, live demonstrations, guided co-practice, exploratory inquiry, and targeted checks—managing cognitive load for novices and fading scaffolding as mastery grows.
- **Breaks the fluency illusion.** Tracks metacognitive calibration, seizes high-confidence errors with immediate refutational repair, calibrates practice toward the ~85% optimal-challenge zone, and turns session breaks into spaced warm-reactivation.
- **Starts from where you are.** Quickly aligns on your goal and background (without quizzing beginners on things they don't know yet), then maps a short, focused roadmap.
- **Works directly with your files.** Point it at local notes, PDFs, images, or code—no copy-pasting needed.
- **Remembers what you learn.** Keeps your sessions, personal knowledge graph, and optional spaced-repetition cards locally in plain JSON/JSONL files.
- **Zero dependencies.** Runs on Markdown instructions plus a single Python 3 standard-library script (and falls back cleanly to plain files if Python isn't available).

## What You Can Do

Start with `/opentutor` or just ask naturally:

| Mode | What it does | Example prompts |
| --- | --- | --- |
| **Learn** | Builds a focused roadmap and teaches using the right mix of theory, visuals, examples, demos, co-practice, and checks | *"Teach me how Linux virtual memory works"*<br>*"Explain contract law from first principles"* |
| **Practice** | Tests real recall and application with interleaved problems, gradual hints, and automatic retesting of weak spots | *"Let's practice what we learned last session"*<br>*"Help me solve the problems in `hw3.pdf`"* |
| **Knowledge Graph** | Saves key ideas and reasoning links from lessons, Markdown notes, or PDFs into a local searchable graph | *"Save this session to my knowledge graph"*<br>*"Import my notes from `notes/biology.md`"* |
| **Spaced Review** | Optional FSRS-6 flashcard review built from your concepts (only created when you ask) | *"Make review cards from today's lesson"*<br>*"Run my due reviews"* |
| **Pause & Resume** | Pick up right where you left off in a new chat | *"Pause this lesson"*<br>*"Resume my last OpenTutor session"* |

## Installation

### Antigravity CLI

Clone the repo and copy `skills/opentutor` into your Antigravity CLI skills directory:

```bash
git clone https://github.com/alek-dread/OpenTutor.git
cd OpenTutor
mkdir -p ~/.gemini/antigravity-cli/skills
rm -rf ~/.gemini/antigravity-cli/skills/opentutor
cp -r skills/opentutor ~/.gemini/antigravity-cli/skills/opentutor
```

Then run `/skills reload` inside Antigravity CLI (or start a new session) and type `/opentutor`.

> **Upgrading?** Run the same `rm` + `cp` commands above—your learning data lives separately in `~/.local/share/opentutor` and is never overwritten.

### Other Agent Skills Clients

Copy `skills/opentutor/` into your client's skills folder. No extra packages, servers, or databases are required.

## Where Your Data Lives

All personal progress is stored locally in `~/.local/share/opentutor` (override with `OPENTUTOR_DATA_DIR`):

```text
~/.local/share/opentutor/
├── sessions/        # Saved teaching and practice sessions
├── graph/           # Your propositions, reasoning chains, and imported sources
└── review/          # Optional spaced-repetition cards and schedules
```

Check your setup and data health anytime:

```bash
python3 -B ~/.gemini/antigravity-cli/skills/opentutor/scripts/opentutor.py --format text doctor
```

## Repository Layout

```text
skills/opentutor/
├── SKILL.md                   # Core methodology & mode router
├── references/                # Detailed guides loaded on demand
│   ├── probe.md               # Baseline calibration & goal framing
│   ├── plan-and-teach.md      # Roadmap planning & adaptive teaching methods
│   ├── practice.md            # Independent retrieval practice & hints
│   ├── knowledge-graph.md     # Extraction, deduplication & notes import
│   └── review.md              # Spaced recall review (FSRS-6)
└── scripts/
    └── opentutor.py           # Zero-dependency Python 3 stdlib engine
```

## Development & Tests

Run the full test suite (engine, end-to-end workflows, and Agent Skills compliance):

```bash
python3 -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
