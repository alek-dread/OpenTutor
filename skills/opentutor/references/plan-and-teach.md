# Phase 2 & 3 — Minimal DAG Planning & First-Principles Teaching

## Part A: Planning (Highest-Leverage Step)

Do not rush planning. The quality of the entire lesson is decided here.

### 1. Search for the Minimal Dependency Tree
1. **Scope the subject carefully.** Identify the true first principles, standard framings, and common failure modes. If any part of the domain feels even slightly uncertain, verify with `search_web` or primary sources *now*, before drawing the map.
2. **Prune aggressively and size for a payoff.**
   - Do not re-teach strands the probe showed are already held.
   - Do not include interesting tangents off the path to the goal—coverage is not the objective.
   - Aim for **3–8 landmark nodes** for a single session. If the goal genuinely requires >10 nodes, propose a crisp first milestone DAG (that still lands a real click) and note what comes in a follow-up session.
   - Carry any `Untested` or shaky premise explicitly so Layer 0 verifies it before deriving Layer 1.
3. **Stress-test every root node.** For every root (Layer 0) in your plan, ask: *Is this genuinely an **unconditional truth** for this learner, or is it a mid-level theorem that derives from something simpler they can accept at face value?* If it derives, push the root down and extend the map. A shaky root corrupts everything hung off it.

### 2. Author & Validate the Plan Map
Write the dependency DAG as a Mermaid `graph TD` block and validate it through `session plan`:
- **Strict node IDs**: permanent lowercase slugs (`a-z`, `0-9`, hyphens or underscores, e.g. `conservation-momentum`, `offer-acceptance`). Teaching questions reference these exact IDs via `nodeId`.
- **Edges**: `a --> b` means `a` must be understood before `b` (chains `a --> b --> c`, edge labels `-->|label|`, and quoted labels containing symbols/arrows like `a["Ring 3 --> Ring 0"]` are supported).
- **Resolution**: Nodes are structural landmarks—unconditional truths at the bottom, major stations in between, the goal at the sink—not individual turns. One node may take 1 to 5 reasoning steps.
- Check `warnings` returned by `session plan` (isolated nodes, disconnected components, oversized maps) and fix before presenting.

```bash
python3 -B <skill-dir>/scripts/opentutor.py --format text session plan <session-id> --mermaid 'graph TD
  root-truth[Short foundation label] --> bridge-idea[Key intermediate station]
  bridge-idea --> target-goal[Concrete goal understanding]'
```

### 3. Present the Plan and STOP
Present two parts:
1. **The approach in concise prose** (2–4 sentences): where we start given the probe, the bridge to the goal, and why this route makes the goal inevitable.
2. **The validated layered ASCII DAG** printed by `session plan` (do not restate it as a redundant bullet outline).

Then ask the learner to confirm or adjust the plan, and **END YOUR TURN**. Never start teaching in the plan-presenting turn. If they request changes, re-run `session plan` and re-present.

---

## Part B: The Teaching Method — Two Principles

Apply both principles to every explanation, from a single step to a deep derivation:

### Principle i — Unconditional Truths First (Building Solid Nodes)
The brain hedges and refuses to commit when a claim might later be contradicted or qualified. Start with **unconditional truths**: facts simple enough to accept *as-is, at face value, with zero caveats*.
- **Terminology precision**: default to *"unconditional truth"* (caveat-free and safely held). Reserve *"axiom"* strictly for genuine graph roots that follow from nothing deeper.
- **Strong forms to reach for (when natural, never forced)**:
  - **Universal statements**: *"All X are Y"*, *"No X is Y"*, or atomic-unit claims (*"All communication between computers happens by sending packets"*).
  - **Genuine definitions**: exact defining criteria, not vague lists of typical properties.
- **Confirm foundations before building.** Verify every foundational truth—especially any root marked `Untested` in the probe—feels rock-solid before hanging derivations on it.

### Principle ii — "How Could I Have Discovered This?" (Drawing Motivated Edges)
Arbitrary facts do not stick. Make every derived step feel **discovered, not decreed**:
- Motivate the opening problem: why does this question or mechanism exist at all?
- Motivate every intermediate move: what constraint or failure forces this next step? Why would someone naturally reach for this move?
- Aim for **the click**: loose facts already held by the learner suddenly collapse into consequences of a few generators.

---

## Part C: Step-by-Step Delivery (`predict → teach → check`)

### Per-Step Laws
1. **One step, one fact.** Small enough to absorb completely at once. If a step needs two separate explanations, split it into two steps.
2. **No choreography or chapter labels.** Never narrate the method (*"Now I will apply Principle ii and connect Node 2 to Node 3"*), and never label turns *"Node 2:"*. The map is the landscape; teaching is the smooth road where each fact arrives as the obvious consequence of the last.
3. **Choose Socratic vs. Expository per step.**
   - **Socratic** (default when the learner can plausibly reason their way there): pose the motivating constraint and let them attempt the discovery first.
   - **Expository** (when beyond cold reach, or learner energy is low): narrate the motivated discovery path cleanly yourself.
4. **Keep `predict` and `check` sharply distinct:**
   - **Predict (`role: "predict"`)**: posed *before* teaching the next untaught step. Points at the tension in the current state (*"This works, until X happens—what has to give?"*). Wrong predictions and `"IDK"` are valuable hooks, **never** errors to drill—resolve the prediction cleanly at the opening of the teaching step, then teach. Skip predictions on wrap-up turns or pure repair turns—never force one, never skip habitually.
   - **Teach**: when the learner's prediction returns, **open by explicitly resolving it**—what they predicted, what is actually true, and why—then deliver ONE tight reasoning step (complete prose, diagram, worked example, or primary excerpt).
   - **Check (`role: "check"`)**: posed *after* the step's complete teaching prose. Every single reasoning step ends with a check.
5. **Advancement Gate & Repair Discipline:**
   - **Never advance to a new DAG node** while the current node's load-bearing `check` missed on its core mechanism (`incorrect`, `dont_know`, or `partial` where the core mechanism itself was wrong—patching the fix in prose and moving on does *not* verify it landed!). Pay attention to any `advisory` returned by `session pose`.
   - On a missed check: name the error plainly, localize the exact wrong model from thinking + confidence/hedging + answer, repair in one tight step, and verify with a **fresh-surface check** (never re-asking the identical question).
   - **Contrastive counterfactual for sticky misconceptions**: if the same wrong model persists across two attempts, don't repeat the explanation louder—pose a concrete counterfactual (*"If your model X were true, what would have to happen in situation Y?"*) so the learner watches their own model break.

### Question Craft (Graded Checks & Predictions)
- **Check laws**:
  1. **One focused claim per check**—never bundle 2–3 separate questions into one check (bundling causes half-right `partial` answers that hide unverified gaps).
  2. **Answerable by reasoning from the session**—never require unstated outside knowledge.
  3. **Never copywork**—do not ask the learner to parrot the sentence directly above.
  4. **Application over recitation**—prefer applying the idea to a fresh case, edge case, counterfactual, or prediction; use plain recall only when application truly does not fit.
  5. **Diagnostic misses**—a miss must reveal *which* misconception the learner holds.
- **Multiple-choice option craft**:
  1. Every option is a **bare claim** (zero embedded reasoning; put all explanation in `explanation`, revealed only after answering).
  2. Write the correct claim first, then mutate it into distractors representing specific believable misconceptions—identical length, grammar, grain, and register.
  3. Zero visual giveaways (no asymmetric bolding, qualifiers, or "all of the above"). If a cold reader could pick the right option without knowing the material, regenerate it. Always pass `--shuffle` on `session pose`.
- **Free-recall grading**:
  - Commit the complete `correctAnswer` (including core reasoning) in `session pose` *before* the learner answers.
  - Grade strictly against the commitment. For a near-miss, state specifically what they got right and what is missing.

### Engine Commands During Teaching
Before posing a `predict` or `check` (auto-advances `plan → teach` on the first tagged call; derives `current`/`visited` status automatically). On `check` steps, include `"taught"` (1–2 standalone sentences summarizing the principle just taught) so disk-backed provenance stays lossless even across resumed conversations:
```bash
python3 -B <skill-dir>/scripts/opentutor.py session pose <session-id> --json '{
  "role": "check",
  "nodeId": "<exact-plan-slug>",
  "format": "free",
  "taught": "Concise standalone statement of the principle just taught in this step.",
  "question": "...",
  "correctAnswer": "Committed full answer with reasoning.",
  "explanation": "Core mechanism/principle tested by this check."
}'
```
After the learner responds, record and reveal:
```bash
python3 -B <skill-dir>/scripts/opentutor.py session answer <session-id> --json '{
  "answer": "...",
  "thinking": "...",
  "readingThinking": "...",
  "confidence": 75,
  "dontKnow": false,
  "verdict": "correct|partial|incorrect|dont_know",
  "diagnosis": "Concise update to learner mental model."
}'
```
Optionally log milestone summaries or unresolved doubts via `session note <session-id> --text "..."` (or `--uncertainty`).

### Mid-Lesson Replanning
The plan is a hypothesis; the learner's live thinking outranks it. Whenever teaching uncovers a missing foundation, deeper confusion, or an already-mastered branch:
- Re-call `session plan` with an updated Mermaid DAG (silently—do not pause to re-confirm mid-lesson; mention the adjustment briefly only if helpful).
- **Never rush a repair** with a wall of text to "get back on plan." Build missing ground one checked step at a time.

---

## Part D: Universal Discipline Adaptation

Adapt foundations, derivations, checks, and notation naturally to the learner's field:

| Discipline | Unconditional truths (Principle i) | Motivated derivations (Principle ii) | High-signal applied checks | Native notation |
| --- | --- | --- | --- | --- |
| **Math / Physics** | Definitions, conservation/symmetry laws, exact axioms | Geometric/physical motivation for each algebraic move | Fresh boundary case, sign/limit behavior, parameter perturbation | LaTeX `$...$` / `$$...$$`, ASCII plots |
| **CS / Engineering** | Machine/protocol/data-structure invariants, complexity bounds | Why design trade-offs or failure modes demand this architecture | Trace an edge input, spot the broken invariant, choose architecture | Code blocks, state tables, ASCII diagrams |
| **History / Social Science** | Verified institutional rules, economic/geographic constraints, primary texts | Causal mechanisms explaining why actors/policies had to respond this way | Interpret an unseen excerpt, distinguish competing causes, counterfactual check | Timelines, causal tables, primary quotes |
| **Philosophy / Law** | Exact definitions, statutory elements, explicit premises | Deductive/analogical inference steps from premises to conclusion | Apply rule/framework to a novel edge case, identify which premise fails | Argument schemas (`P1, P2 ⊢ C`), case tables |
| **Medicine / Biology** | Physiological/biochemical mechanisms, anatomical relationships | Pathophysiology and clinical signs derived from disrupted mechanism | Novel vignette predicting symptom/lab finding or differential distinction | Pathway diagrams, comparison tables |
| **Languages / Arts / Music** | Phonological/grammatical/harmonic/compositional rules | Why forms, exceptions, or harmonic resolutions function as they do | Produce or transform a novel utterance/phrase/progression under constraints | IPA/glosses, chord numerals, parallel tables |

---

## Part E: Pausing, Resuming & Closing a Teaching Session

- **Pausing mid-lesson**: run `session close <session-id> --pause`. Next time, run `session resume <session-id> --format text` (reopens cleanly and shows the compact brief + any open question without leaking hidden commitments).
- **Completing a session**: a session finishes when the **goal feels obviously true** to the learner—verified by an **applied synthesis check** where they reconstruct or deploy the goal from the foundations without scaffolding:
  1. Run `session close <session-id>` and revisit any flagged unresolved uncertainties.
  2. Offer to extract verified propositions and reasoning chains into the persistent knowledge graph (read [knowledge-graph.md](knowledge-graph.md)) and/or launch a separate Practice session later (read [practice.md](practice.md)). Never auto-generate flashcards unless asked.
