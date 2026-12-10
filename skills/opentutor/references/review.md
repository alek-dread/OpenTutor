# Spaced Fact-Recall Review (Proposition Cues + FSRS-6)

Spaced review solidifies long-term **availability** of individual propositions already understood (**successive relearning**). It complements—never replaces—conceptual teaching or multi-step interleaved reasoning practice (`practice.md`).

## 1. Central Model: Deck → Proposition → Cue

- Each **proposition** (graph node ID `n_...`, or standalone card target) owns **one FSRS-6 schedule**, regardless of how many cues attach to it.
- Each **cue** is a distinct question/answer pair representing a different **reason or situation** in which that proposition must come to mind. The scheduler automatically rotates across cues and prioritizes unrated or weaker cues while pinning a cue during learning/relearning.
- **Generation principle**: *search for different reasons the proposition would need to come to mind—not merely paraphrases of the same question.*
- **No fixed quota**: some propositions merit 1 crisp cue, others 2–3 distinct access routes. When existing cues already cover useful routes, adding 0 cues is valid.
- **Respect joint premises**: inspect `graph inspect <node-id>` before writing cues—never turn *"A ∧ B ⇒ C"* into the false cue *"A alone implies C"*.

## 2. Explicit Generation (Only on Request)

Never auto-generate flashcards silently after teaching. When the learner asks to create review cues from graph propositions or a file:
1. Inspect the chosen propositions and their reasoning neighborhoods (`graph inspect <id>` or `graph propositions --full`), or read the requested file directly with `read_file`.
2. Write atomic, precise, recognition-resistant Q&A cues where self-assessment is unambiguous:
   - **Prefer**: mechanism → consequence, symptom/constraint → cause, boundary condition → what breaks, crisp **why-explanation** (elaborative interrogation), or micro-scenario cues.
   - **Interference-proof contrasts**: when two propositions are easily confused (`relatedSiblings` in `graph inspect`), write an explicit **contrast/discrimination cue** separating A vs. B rather than two near-identical isolated cards that collide in memory.
   - **Avoid**: yes/no trivia (50% guess floor), broad essay prompts (*"Explain everything about X"*), or session-context leaks (*"In lesson 2, what was node 3?"*).
3. Persist via `review add-cue` (default deck = birth source label, or learner-chosen deck):
   ```bash
   python3 -B <skill-dir>/scripts/opentutor.py review add-cue --json '[
     {
       "propositionId": "n_abc123def456",
       "deck": "Thermodynamics",
       "question": "What condition makes a reversible isothermal expansion do maximum work?",
       "answer": "Internal pressure remains infinitesimally close to external pressure throughout, preventing irreversible dissipation."
     }
   ]'
   ```

## 3. Running a Review Session

1. Fetch the ordered review queue (priority: **ready learning/relearning** → **due reviews** → **new propositions** up to per-deck daily cap, default 20/day):
   ```bash
   python3 -B <skill-dir>/scripts/opentutor.py review due --limit 20
   ```
   Optionally filter with `--deck "<name>"`, or pass `--cram` for extra unscheduled practice (never call `review rate` in cram mode—it does not modify FSRS schedules).
2. Present **one cue at a time**—show ONLY the question (do not leak the answer or proposition label if it gives away the answer), and **STOP**.
   - **Effortful recall before reveal (errorful generation)**: encourage a genuine 5–10 second closed-book recall attempt (mentally or in text) before saying `"show"`—even an unsuccessful retrieval attempt primes memory for stronger re-encoding once the answer appears.
3. Once they respond or ask to reveal:
   - Show the answer (and proposition name if helpful).
   - If their typed recall clearly missed a nuance—especially a **confident slip**—give one crisp elaborated line explaining *why* without turning review into a lecture.
   - Ask them to self-rate: **`again`** (forgot), **`hard`** (recalled with serious strain), **`good`** (solid recall), or **`easy`** (instant/effortless).
4. Record the rating with FSRS-6 (each due `review` card in `review due` also reports estimated `retrievability`):
   ```bash
   python3 -B <skill-dir>/scripts/opentutor.py review rate <target-id> --cue <cue-id> --rating good
   ```
   Report the next due interval briefly, then present the next due cue—or wrap up cleanly with `review stats --format text` when the queue is clear or the learner stops.

## 4. Leech Detection & Cue Maintenance

- **Leeches (`lapses >= 4`)**: `review rate` and `review stats` flag repeatedly forgotten targets as leeches. Do **not** grind rote repetition on a leech—diagnose *why* it keeps slipping:
  1. **Ambiguous or overloaded cue** → split or rewrite with a sharper access cue (`review remove-cue` + `review add-cue`).
  2. **Interference with a twin concept** → replace isolated recall with a side-by-side **discrimination cue**.
  3. **Missing underlying mental model** → run a brief Teach or Practice repair on the concept before resuming spaced review.
- **Inspect & prune cues**:
  - `review list [--deck "<name>"] [--state new|learning|review|relearning] [--leeches]`
  - `review remove-cue <cue-id>` (removes weak/duplicate cues; prunes empty targets automatically unless `--keep-empty`)
  - `review stats [--deck "<name>"] --format text`
