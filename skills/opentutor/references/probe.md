# Phase 1 — Proportional Baseline Calibration & Goal Framing

Calibration defines three things before the lesson begins:
- **Current understanding**: what the learner reliably reasons from (the **floor**) and where their understanding runs out (the **ceiling**).
- **Goal understanding**: a concrete target state clear enough to derive a minimal conceptual roadmap.
- **Learner profile**: experience level, cognitive load cues, and preferred pacing/style so Phase 3 picks the right opening methods (e.g., lucid exposition + worked examples for unfamiliar terrain vs. exploratory inquiry for strong foundations).

Calibration is orientation and diagnosis, not an interrogation exam. Keep it brisk, human, and strictly proportional to what is actually unknown.

## 1. Use Evidence Already Available First

1. Check the persistent knowledge graph (if initialized):
   ```bash
   python3 -B <skill-dir>/scripts/opentutor.py --format text graph sessions
   ```
   For relevant prior sessions/files, inspect compact proposition names or search key terms:
   ```bash
   python3 -B <skill-dir>/scripts/opentutor.py --format text graph propositions --session <source-id>
   python3 -B <skill-dir>/scripts/opentutor.py --format text graph find "<key term>"
   ```
   A strand covered recently needs at most light verification—never re-probe from scratch. (Graph presence shows prior exposure, not guaranteed active recall.)
2. If the learner mentions local notes, textbooks, PDFs, images, or code, inspect them directly with `read_file` before asking questions.
3. Initialize the teaching session once the topic is known:
   ```bash
   python3 -B <skill-dir>/scripts/opentutor.py session new --kind teach --title "<concise goal>" --discipline "<domain>" --mechanic free
   ```

## 2. Make the Goal Concrete

A broad request (*"I want to understand neural networks"*, *"Teach me the French Revolution"*, *"Explain contract law"*) hides ten different lessons.
- If the direction is open, ask **one** focused clarifying question using `ask_question` (2–4 concrete options, recommended first prefixed with `(Recommended)`; plain text if no structured tool exists) or conversational prose.
- If the learner doesn't yet know the terrain well enough to pick, note that the lesson opens with big-picture orientation and propose a clean concrete target in Phase 2.

## 3. Match Calibration Depth to Uncertainty (0–4 Turns)

Choose the lightest calibration path that gives you real signal:

- **Fast-track (0–1 turn)** — use when the learner explicitly states they are starting from scratch (*"I have zero background in X"*), asks for a foundational overview, OR already supplied rich baseline evidence (detailed prompt, attached code/notes, or strong prior graph coverage). Do **not** quiz a self-described beginner for 4 turns on material they just told you they don't know! Confirm the goal and any adjacent anchor they already know, then move straight to `probe-done` and Phase 2.
- **Adaptive binary search (1–4 turns)** — use when the learner has partial, uneven, or self-reported mixed background where locating the real floor vs. ceiling avoids boring them with basics or losing them in advanced leaps:
  - **Beware self-reported familiarity (illusion of competence).** *"I've seen X before"* often reflects passive recognition, not active command. Never ask *"Do you know X?"*—use a crisp, concrete scenario or diagnosis where competing mental models diverge.
  - Reason backward from the goal into key prerequisite **dependency strands**.
  - Start near the high end of what looks plausible; jump upward boldly on a crisp, well-reasoned hit, verify the *why* on a tentative guess, and step downward on a miss to locate solid ground.
  - Frame calibration misses constructively as **pretesting / schema activation** (never grades): attempting a diagnostic scenario primes attention for Phase 3 even when the learner misses or says *"IDK"*.
  - Keep the tone conversational and collegial. If the learner asks a quick clarifying question during calibration, answer briefly and naturally rather than stonewalling, while holding full teaching for Phase 3. Also note any stated time/energy budget or depth preference (e.g., *applied intuition* vs. *formal derivation*) for `learnerProfile`.

When posing a diagnostic probe question via `session pose` (commits answer/explanation privately; omit `nodeId` during probe; use `--shuffle` for MC):
```bash
python3 -B <skill-dir>/scripts/opentutor.py session pose <session-id> --shuffle --json '{
  "format": "mc",
  "question": "...",
  "options": [{"value": "a", "label": "..."}, {"value": "b", "label": "..."}, {"value": "c", "label": "..."}],
  "explanation": "Why the right claim holds (reasoned BEFORE committing).",
  "correctAnswer": "a"
}'
```
Present the question naturally—invite them to share brief reasoning or say *"not sure / IDK"* in plain, human language (never stamp a robotic form footer onto every turn), then **STOP**.

## 4. Read Thinking and Confidence

When the learner responds to a posed probe, log diagnostic fields via `session answer` (or `"dismissed": true` if they skip/redirect):
```bash
python3 -B <skill-dir>/scripts/opentutor.py session answer <session-id> --json '{
  "answer": "Learner response text or chosen letter",
  "thinking": "What reasoning or mental model the learner actually showed.",
  "readingThinking": "Confidence & hedge reading (explicit % or implicit hedges like maybe/probably/наверное).",
  "confidence": null,
  "dontKnow": false,
  "verdict": "correct|partial|incorrect|dont_know",
  "diagnosis": "Floor/ceiling/misconception update for this strand."
}'
```

Interpret all channels together (including **implicit confidence cues** such as *"maybe"*, *"I guess"*, *"probably"*, *"наверное"*, *"вроде"*):

| Signal | Interpretation | Action |
| --- | --- | --- |
| Confident + sound reasoning + right | Solid floor established | Jump up or move to next untested strand |
| Confident + right pick + confused reasoning | Fragile / coincidental match | Do not treat as floor; note fragile premise |
| Hesitant (<60% or hedged prose) + right | Unstable / lucky understanding | Mark weak/uncertain; ground before building |
| Confident + wrong (`hypercorrection-window`) | Active misconception | Record exact wrong model as a prime conceptual-change target for Phase 3 (give a 1-line honest note if helpful; reserve full refutational repair for Phase 3) |
| Hesitant + wrong (`calibrated-gap`) | Gap or near-miss | Record ceiling; step down only if the plan depends on it |
| Confidence <= chance (`1/n`) on MC (`chance-level-guess`) | Forced guess | Treat as honest doubt, not confident error |
| `"I don't know"` (`dontKnow: true`) | Clean boundary of current knowledge | Honest gap, never an error (`verdict: "dont_know"`); record ceiling |

*(The engine's `session answer` automatically classifies numeric `confidence` + `verdict` into `calibrationSignal` and surfaces `calibrationAdvisory` when a hypercorrection window, underconfident hit, or chance-level guess appears.)*

## 5. Hand Off Smoothly to Planning

Conclude calibration as soon as the goal is concrete and you know enough across the load-bearing strands to design a clean minimal roadmap—never force a miss just to watch the learner fail. Label any untested premises explicitly so Phase 3 grounds them cleanly.

Record the Baseline Assessment via `session probe-done` (works cleanly with 0 or more probe questions; refused only if a probe question is still open):
```bash
python3 -B <skill-dir>/scripts/opentutor.py session probe-done <session-id> --json '{
  "goal": "Concrete target understanding",
  "strands": [
    {"strand": "Strand name", "assessment": "Floor: ... Ceiling: ... Misconceptions/Untested: ..."}
  ],
  "learnerProfile": "Novice/intermediate/advanced; preferred depth or pacing; optimal opening approach (e.g. exposition + worked examples vs. inquiry-led).",
  "summary": "Where the lesson starts and the main conceptual bridge to the goal."
}'
```

Share a crisp **Baseline Summary** (2–4 lines, no bureaucratic boilerplate), then immediately read [plan-and-teach.md](plan-and-teach.md) and present the **Phase 2 Roadmap** in the same turn so calibration flows seamlessly into the proposed plan.
