# Phase 1 — Probing (Measuring Baseline & Goal)

Probing defines both boundary states of a teaching session:
- **Current understanding**: what the learner reliably reasons from (the **floor**) and where their reasoning runs out (the **ceiling**).
- **Goal understanding**: a concrete target state clear enough to derive a minimal dependency path.

Probing is measurement, not teaching. Do not explain the terrain or correct misconceptions at length during the probe—record them so the plan and teaching target them precisely.

## 1. Use Evidence Already Available

1. Check the persistent knowledge graph first (if initialized):
   ```bash
   python3 -B <skill-dir>/scripts/opentutor.py --format text graph sessions
   ```
   For relevant prior sessions/files, inspect compact proposition names or search specific concepts:
   ```bash
   python3 -B <skill-dir>/scripts/opentutor.py --format text graph propositions --session <source-id>
   python3 -B <skill-dir>/scripts/opentutor.py --format text graph find "<key term>"
   ```
   A dependency strand clearly covered recently needs only light verification—not probing from scratch. Remember: graph presence shows prior exposure, not guaranteed active retention.
2. If the learner references local notes, a textbook, a PDF, an image, or a codebase, inspect it directly with `read_file` before asking questions.
3. Initialize the teaching session record once the topic is known:
   ```bash
   python3 -B <skill-dir>/scripts/opentutor.py session new --kind teach --title "<concise goal>" --discipline "<domain>" --mechanic free
   ```
   If the learner has a preference between **free-recall** (answering in their own words—default, highest signal) and **multiple-choice** (faster, lettered diagnostic options), clarify with `ask_question` (or your client's structured-question tool / plain text) only when helpful.

## 2. Make the Goal Concrete

A broad request ("I want to understand neural networks", "Teach me the French Revolution", "Explain contract law") hides ten different lessons.
- If the direction is open, ask **one** short clarifying question using `ask_question` (2–4 concrete options, putting the recommended option first prefixed with `(Recommended)`; plain text if no structured question tool exists).
- If the learner genuinely doesn't know the terrain well enough to pick, record that the goal starts with orientation—do **not** lecture the terrain during the probe.

## 3. Binary-Search the Dependency Strands

Reason backward from the goal: what foundational ideas must the lesson build on? Each prerequisite cluster is a **dependency strand**.

- **Budget: typically 2–5 high-signal questions.** Probing is calibration, not an exam—never drag it into a 10-question interrogation.
- **Start near the high end** of what the goal and existing evidence suggest is plausible—never waste turns warming up with elementary trivia the learner clearly holds.
- **Maximize insight per question without overloading.** Prefer one concise, concrete scenario where different mental models yield different predictions, explanations, or choices. Keep each probe focused (avoid bundling 3 unrelated sub-questions into one prompt).
- **Jump adaptively like binary search:**
  - Well-reasoned hit → jump upward boldly or move directly to the next consequential strand.
  - Tentative hit or lucky guess → probe the *why* before calling it a floor.
  - Miss → step downward to locate where solid reasoning actually begins; do not drill minor details unless the distinction changes the lesson plan.
- **Pose one probe question at a time** via `session pose` (commits answer/explanation privately; omit `nodeId` during probe; use `--shuffle` for MC):
  ```bash
  python3 -B <skill-dir>/scripts/opentutor.py session pose <session-id> --shuffle --json '{
    "format": "mc",
    "question": "...",
    "options": [{"value": "a", "label": "..."}, {"value": "b", "label": "..."}, {"value": "c", "label": "..."}],
    "explanation": "Why the right claim holds (reasoned BEFORE committing).",
    "correctAnswer": "a"
  }'
  ```
  Present ONLY the question (and shuffled lettered options if MC) to the learner, with a lightweight cue:
  `_Answer briefly with your reasoning (optional: confidence 0–100% or "IDK")._`
  Then **STOP**.

## 4. Read Thinking and Confidence

When the learner responds, **always log full diagnostic fields** via `session answer` (or pass `"dismissed": true` if the learner skips/redirects):
```bash
python3 -B <skill-dir>/scripts/opentutor.py session answer <session-id> --json '{
  "answer": "Learner response text or chosen letter",
  "thinking": "What reasoning or mental model the learner actually showed.",
  "readingThinking": "Confidence & hedge reading (note explicit % or implicit hedges like maybe/probably/наверное).",
  "confidence": null,
  "dontKnow": false,
  "verdict": "correct|partial|incorrect|dont_know",
  "diagnosis": "Floor/ceiling/misconception update for this strand."
}'
```

Interpret all channels together (including **implicit confidence cues** when numeric `%` is omitted—hedges like *"maybe"*, *"I guess"*, *"probably"*, *"наверное"*, *"вроде"* mean hesitant/tentative):

| Signal | Interpretation | Action |
| --- | --- | --- |
| Confident (80–100% or crisp certainty) + sound reasoning + right | Solid floor established | Move up or shift to next untested strand |
| Confident + right pick + confused reasoning | Fragile / coincidental match | Do not treat as floor; note fragile premise |
| Hesitant (<60% or hedged prose) + right | Lucky or unstable understanding | Mark as weak/uncertain; verify before building |
| Confident + wrong | Active misconception | Record exact wrong model; step down to locate sound ground |
| Hesitant + wrong | Gap or near-miss | Record ceiling; narrow toward floor if plan depends on it |
| Confidence <= chance (`1/n`) on MC | Distrusted forced choice | Treat as honest doubt, not confident error |
| `"I don't know"` (`dontKnow: true`) | Clean boundary of current knowledge | Genuine gap, never an error (`verdict: "dont_know"`); step down or mark ceiling |

## 5. Hand Off When Ready to Plan

Conclude probing as soon as the goal is concrete and you have enough evidence across the load-bearing strands to choose a starting point and plan a minimal dependency path.
- If the learner has already demonstrated what a strand requires, stop escalating on it—never force a miss just to watch them fail.
- Never report an untested boundary as an established floor or gap; label untested premises explicitly so teaching checks them before building on them.

Record the Baseline Assessment via `session probe-done` (refused if a probe question is still open):
```bash
python3 -B <skill-dir>/scripts/opentutor.py session probe-done <session-id> --json '{
  "goal": "Concrete target understanding",
  "strands": [
    {"strand": "Strand name", "assessment": "Floor: ... Ceiling: ... Misconceptions/Untested: ..."}
  ],
  "summary": "Where the lesson starts and the main bridge to the goal."
}'
```

Display a crisp **Baseline Assessment** summary to the learner, then immediately read [plan-and-teach.md](plan-and-teach.md) and transition into **Phase 2 (Planning)** in the same turn so assessment flows smoothly into the proposed plan.
