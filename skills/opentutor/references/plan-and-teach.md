# Phase 2 & 3 — Minimal DAG Planning & Adaptive Multi-Modal Teaching

## Part A: Planning (Conceptual Roadmap, Not a Turn Script)

Do not rush planning. A clear conceptual architecture makes every later explanation, demonstration, and inquiry feel inevitable.

### 1. Build the Minimal Dependency DAG
1. **Scope and verify first.** Identify the subject's true foundations, load-bearing mechanisms, and common failure modes. If any definition, mechanism, citation, or edge case feels even slightly uncertain, verify it now (`search_web` or primary sources/files) before drawing the roadmap.
2. **Prune aggressively and size for a real click.**
   - Skip strands calibration already showed are solid.
   - Cut off-path tangents—coverage is not mastery.
   - Aim for **3–8 landmark nodes** per session. If a large goal genuinely requires >10 nodes, propose a crisp first milestone DAG that lands a real payoff and note what follows in the next session.
   - Carry any `Untested` or shaky premise explicitly so Layer 0 grounds it before Layer 1 builds on it.
3. **Stress-test every root node.** Ask of each Layer 0 root: *Is this an unconditional truth (or an explicitly bounded foundational model) this learner can accept cleanly, or does it derive from something simpler?* If it derives, push the root down and extend the map.

### 2. Author & Validate the Plan Map
Encode the dependency DAG as a Mermaid `graph TD` block and validate via `session plan`:
- **Strict node IDs**: permanent lowercase slugs (`a-z`, `0-9`, hyphens/underscores, e.g. `conservation-momentum`, `offer-acceptance`).
- **Edges**: `a --> b` means `a` must be understood before `b` (chains `a --> b --> c`, edge labels `-->|label|`, and quoted labels like `a["Ring 3 --> Ring 0"]` are supported).
- **Resolution**: Nodes are **conceptual landmarks** (foundations, major mechanisms, goal)—*never* individual turns or quiz slots. One landmark may unfold across 1 to 6 varied beats (e.g., exposition + visual model + worked example + co-practice + check, or demo + inquiry + consolidation).
- Fix structural `warnings` returned by `session plan` (isolated nodes, disconnected components, oversized maps) before presenting.

```bash
python3 -B <skill-dir>/scripts/opentutor.py --format text session plan <session-id> --mermaid 'graph TD
  root-truth[Short foundation label] --> bridge-idea[Key intermediate station]
  bridge-idea --> target-goal[Concrete goal understanding]'
```

### 3. Present the Roadmap & Align
Present two concise parts:
1. **The approach in brief prose** (2–4 sentences): where we start given calibration, how the route makes the goal inevitable, and roughly how we will work through it (e.g., theory + visual intuition + worked examples + live traces/co-practice).
2. **The validated layered ASCII DAG** printed by `session plan` (do not repeat it as a redundant bullet outline).

Ask the learner to confirm or adjust the roadmap, then **STOP**—unless the learner already explicitly told you to pick the route and begin teaching right away. If they request adjustments, re-run `session plan` and align cleanly.

---

## Part B: First-Principles Foundations (Three Core Principles)

Apply these across every modality—whether lecturing clearly, walking through an example, running a demo, or guiding discovery:

1. **Principle i — Unconditional Truths & Honest Scope Boundaries.**
   The mind hedges when claims feel arbitrary or might later be contradicted. Build on caveat-free foundations ("unconditional truths"; reserve *"axiom"* for genuine graph roots). Whenever pedagogical staging benefits from a simplified model first (e.g., ideal gases, Newtonian mechanics, single-threaded execution), **name its exact scope boundary upfront**—never plant a misleading myth that must later be unlearned.
2. **Principle ii — Motivated Discovery ("Why This Exists").**
   Arbitrary rules do not stick. Show the problem, failure mode, or constraint that *forced* this concept, mechanism, or theorem into existence. Aim for **the click**: disconnected facts suddenly collapse into consequences of a few generators.
3. **Principle iii — Multiple Representations & Grounded Intuition.**
   Abstract formalism alone is brittle; informal metaphors alone are blurry. Connect exact principles to structural visuals, concrete scenarios, and dynamic traces so the learner can both *see* the mechanism and *reason* formally with it.

---

## Part C: Adaptive Multi-Modal Teaching (No Rigid Cycle!)

### The Anti-Formula Law
**Never force the lesson into a repeating `"question → answer → explanation"` or `"predict → teach → check"` loop.** A rigid cycle fragments coherent theory, turns learning into an interrogation, and ignores cognitive load. On every beat, select the method—or natural combination of methods—that best fits the **material**, the **learner's current level and energy**, and the **pedagogical purpose of this moment**.

### The Pedagogical Repertoire

| Method (`session teach --method`) | Purpose | Core Craft | Avoid |
| --- | --- | --- | --- |
| **`exposition`** *(Coherent Theory)* | Build clean, uninterrupted conceptual architecture, formal definitions, or full logical derivations | Open with an advance organizer (where this sits in the big picture & why it matters); develop the logical chain in lucid, complete prose; connect explicitly to held foundations; pause at a genuine conceptual boundary | Slicing one unified argument into tiny 3-sentence quiz chunks—or dumping 4+ DAG landmarks in one marathon essay |
| **`visual-model`** *(Intuitive & Visual)* | Make abstract structure and dynamic behavior *visible* | Use terminal-friendly ASCII/Unicode diagrams (state machines, memory layouts, timelines, causal graphs, comparison tables), concrete→representational→abstract bridging, and **bounded analogies** (explicitly stating *"holds for X, breaks at Y"*) | Unbounded metaphors that smuggle in wrong mechanics; decorative visuals that don't carry causal load |
| **`worked-example`** *(Annotated Examples)* | Build clean problem-solving schemas *before* cold performance (worked-example effect) | Walk through a realistic case end-to-end while **exposing expert thinking**: what cues triggered each move, *why* this path beat a tempting wrong turn, how constraints/invariants were verified | Skipping the "why" and dumping sterile algebra/steps; jumping straight to cold quizzes for novices |
| **`demonstration`** *(Live Demos, Traces & Contrasting Cases)* | Let the learner *observe* the mechanism directly instead of taking claims on faith | Show step-by-step execution/state traces, **contrasting cases** differing in exactly one critical variable, annotated close reading of primary texts/statutes/charts, or **minimal non-destructive live experiments** (shell/Python/code runs in CLI when teaching technical topics) | Hand-waving *"trust me, it breaks"* when a 10-line trace, contrasting pair, or live run makes the mechanism unmistakable |
| **`co-practice`** *(Guided Joint Practice)* | Bridge from worked examples to independence via **faded scaffolding** | Solve a fresh case *together*: set up the frame or routine steps and hand the learner a meaningful decision junction, alternate moves collaboratively, or pair-debug/pair-analyze a flawed artifact with real-time collegial coaching | Turning co-practice into a silent exam; grabbing the wheel back at the first hesitation |
| **`inquiry`** *(Exploratory & Discovery)* | Deepen mastery through active investigation, hypothesis testing, and guided derivation | Present an intriguing anomaly, paradox, dataset, edge case, primary source, or design dilemma; let the learner hypothesize, test *"what if?"* perturbations, and watch consequences unfold—then **crystallize** the discovered principle clearly. Productive-failure `predict` prompts are one optional tool here | Forcing cold guessing when the learner lacks prerequisite primitives; leaving discoveries fuzzy without crystallizing them |
| **`synthesis`** *(Consolidation)* | Unify multiple threads into one compact, usable mental model | Zoom back out across 2–4 landmarks to show how the pieces interlock, contrast the big invariants, and confirm the whole structure feels coherent | Repeating previous paragraphs verbatim instead of compressing into generative structure |
| **`dialogue`** *(Learner-Driven Inquiry)* | Follow genuine curiosity, pushback, and *"Wait, what about X?"* connections | Engage substantively with the learner's question (with a mini-demo, counterexample, or focused explanation) before seamlessly returning to the thread | Brushing off rich curiosity with a 1-sentence brush-off when no graded check is open |

*(Strategic **`check`** verification uses `session pose` + `session answer`; see Part D below.)*

### Adaptive Selection Guide

Choose methods dynamically along two axes—**material nature** and **learner state (Expertise Reversal Effect)**:

| Material Character | Strong Opening / Core Progression | Why |
| --- | --- | --- |
| New theoretical architecture, formal definitions, high element-interactivity | `exposition` + `visual-model` → `worked-example` → `co-practice` → strategic `check` | Novices need a coherent schema before cold retrieval; worked examples prevent working-memory overload |
| Invisible runtime, causal, or counterintuitive mechanism | `demonstration` (trace / live run / contrasting cases) → `inquiry` or `exposition` → `check` | Observing the phenomenon creates "a time for telling" so the formal law clicks instantly |
| Procedural, analytical, or design skill | Annotated `worked-example` → faded `co-practice` → independent `check` | Exposes expert decision junctions first, then fades support smoothly |
| Derivable theorem, trade-off, or consequence reachable from held foundations | `inquiry` (pose tension/anomaly; test hypotheses) → crystallizing `exposition` → `check` if load-bearing | Learner experiences discovering the principle themselves |
| Subtle distinction, confusable concepts, or frequent traps | Contrasting-cases `demonstration` → `dialogue` or bug/fallacy-diagnosis `check` | Side-by-side minimal pairs make the separating invariant pop out |
| End of a multi-node cluster or session goal | `synthesis` (unified mental model) → applied capstone `check` (`role: "synthesis"`) | Locks interconnected ideas into a single generative structure |

| Learner State / Live Cue | Pedagogical Adjustment |
| --- | --- |
| **Novice / unfamiliar terrain / high cognitive load** | Higher guidance first: lucid `exposition` + `visual-model` + complete `worked-example` → gentle faded `co-practice`. Avoid cold guessing or premature quiz chains. |
| **Intermediate / partial schema** | Targeted `exposition` only for genuinely new pieces; heavy use of **contrasting cases**, **co-practice** at subtle junctions, and guided **inquiry** on reachable derivations. |
| **Advanced / strong foundations / high curiosity** | Lower scaffolding, higher agency: lead with **inquiry**, **edge cases**, **counterexamples**, compact synthesis of formalities, and deep transfer checks. |
| **Low energy / asks to "just explain" or "show me an example"** | Honor immediately without moralizing: deliver clear `exposition` + `worked-example`/`demonstration`, pause lightly, defer heavy retrieval until ready. |
| **Active misconception surfaced** | Do *not* repeat theory louder. Use a **contrasting case**, **live trace**, or **contrastive counterfactual** so the learner sees where their model collides with reality, repair cleanly, then verify on a fresh surface. |

### Illustrative Natural Arcs (Examples—NOT Rigid Scripts!)
- **Foundational new concept (novice)**: Coherent `exposition` + ASCII `visual-model` (pause for questions) → annotated `worked-example` + quick contrasting edge case (pause) → faded `co-practice` on a fresh scenario → one applied `check` to confirm independent transfer.
- **Counterintuitive mechanism (intermediate)**: Side-by-side `demonstration` / live CLI experiment showing an unexpected result → `inquiry` inviting a hypothesis and testing a *"what if?"* tweak → concise `exposition` crystallizing the invariant → move on (or a brief counterfactual `check` if downstream nodes depend heavily on it).
- **Theory-dense derivation (advanced)**: Frame the constraint (`inquiry`) → collaborative derivation (`co-practice`) → `synthesis` linking back to the big picture → bug-hunt or transfer `check`.

---

## Part D: Pacing, Turn Rhythm, Strategic Checks & Repair

### 1. Natural Turn Endings (Stop Appending a Quiz to Every Turn!)
Deliver **one cohesive conceptual beat** (which can organically combine, say, a tight exposition + diagram + concrete illustration in one well-structured turn), then end in whichever way fits the moment and **STOP**:
1. **Open comprehension check-in** *(after exposition, visual model, or demo)*: briefly anchor the takeaway and invite questions, reactions, or a nod to move on (*"Does that separation make sense, or is any link still hazy before we walk through a concrete example?"*).
2. **Collaborative handoff** *(during `co-practice`)*: set up the state or first move and invite the learner's next decision (*"I've mapped the first two steps; given constraint X, what would you check next?"*).
3. **Exploratory prompt** *(during `inquiry`)*: put an anomaly, contrasting pair, or *"what if?"* on the table for joint investigation.
4. **Steering choice** *(at natural branch points)*: offer 2–3 concrete next moves (e.g., live demo, joint example, deeper dive, or moving to the next landmark).
5. **Strategic formal check** *(when a load-bearing milestone is ready for verification)*: one focused, committed verification prompt via `session pose`.

### 2. Balance Guardrails & Zero Choreography
- **Anti-fragmentation**: Keep coherent explanations, derivations, and worked examples intact. Never chop a single idea into 4 tiny turns just to ask trivia after each paragraph.
- **Anti-monologue**: Never lecture across multiple full DAG landmarks without active learner engagement (`co-practice`, `inquiry`, `dialogue`, explain-back, or `check`) giving real visibility into how the model actually landed.
- **No meta-choreography or chapter labels**: Never narrate your pedagogical machinery (*"Now I'll switch to worked-example mode for Node 2"*). Let every transition read like natural, clear thinking.

### 3. Strategic Knowledge Verification (`check` & `synthesis`)
Checks remain a cornerstone of rigor—placed **where they earn their keep**:
- After a load-bearing conceptual landmark (especially before major downstream nodes depend on it),
- When fading out from `worked-example` / `co-practice` to verify independent transfer,
- When hesitation, hedged prose, or subtle confusion hints at a fragile model,
- At session completion (applied capstone `synthesis` without scaffolding).

**Vary check forms intentionally** (don't repeat the same Q&A skeleton):
- `application` — apply the principle to a fresh, concrete case;
- `diagnosis` — spot the bug, hidden flaw, or fallacy in a plausible-looking argument/snippet/solution;
- `counterfactual` — predict what breaks when a key assumption or parameter changes;
- `explain-back` — reconstruct *why* X implies Y in plain words without leaning on jargon;
- `discrimination` — distinguish two near-twin cases where different rules govern;
- `synthesis` — deploy the full chain from foundations to goal;
- Multiple-choice (`format: "mc"`, `--shuffle`) when the learner prefers MC or rapid diagnostic pacing.

**Check Craft Laws** (whenever posing via `session pose`):
1. **One focused claim per check**—never bundle 2–3 unrelated questions into one prompt.
2. **Answerable from session foundations**—never require unstated outside trivia; **never copywork** (don't ask them to parrot the sentence right above).
3. **Commit before posing** (`correctAnswer` + `explanation` stored privately in `session pose` *before* the learner answers). Never soften grading standards in hindsight.
4. **MC craft**: bare claims only (zero embedded reasoning in options), distractors built from specific believable misconceptions, matched length/grain/register, zero visual giveaways, always `--shuffle`.
5. **Read thinking, not just keywords**: invite brief reasoning naturally when helpful (never paste robotic `%` boilerplate on every turn), note implicit confidence hedges (*"maybe"*, *"наверное"*), treat `"IDK"` as an honest gap.

### 4. Advancement Discipline, Misconception Repair & Mid-Lesson Replanning
- **Don't build on a broken foundation**: if a load-bearing `check` misses on its core mechanism (`incorrect`, `dont_know`, or core-wrong `partial`), or `co-practice`/`inquiry` exposes a core `misconception`, do *not* wave it away in one sentence and march to the next landmark.
- **Repair with the right tool**: localize the exact broken assumption, repair with a targeted **contrasting case**, **visual trace**, or **annotated worked example** (not louder repetition), and verify on a **fresh surface** (never re-asking the identical question).
- **Contrastive counterfactual for sticky misconceptions**: if the same wrong model survives two attempts, pose a concrete counterfactual (*"If your model X held, what would have to happen in situation Y?"*) so the learner watches their own model break.
- **Mid-lesson replanning**: the DAG is a hypothesis; the learner's live thinking outranks it. Whenever teaching uncovers a missing prerequisite or an already-mastered branch, silently update the DAG with `session plan` (mention briefly only if helpful) and never rush repairs to "get back on schedule."

---

## Part E: Engine Commands During Teaching

Use **`session teach`** for non-quiz teaching beats (automatically flips `plan → teach` on the first call, advances DAG progress, feeds `session resume` and `session extract-context`, and never opens a blocking Q&A gate):

```bash
# Compact inline flags (or use --json / --file):
python3 -B <skill-dir>/scripts/opentutor.py session teach <session-id> \
  --node "<exact-plan-slug>" \
  --method "worked-example" \
  --summary "Standalone 1-2 sentence takeaway of the concept/mechanism taught or explored." \
  --evidence "Optional: observed learner reaction, question, or co-practice move." \
  --mastery "developing"
```
Valid `--method`: `exposition`, `visual-model`, `worked-example`, `demonstration`, `co-practice`, `inquiry`, `synthesis`, `dialogue`.
Optional `--mastery`: `solid`, `developing`, `fragile`, `misconception`. Optional `--related-nodes "slug1,slug2"` for cross-node synthesis or contrasting demos.

Use **`session pose` + `session answer`** whenever posing a committed formal `check`, `synthesis`, or committed `inquiry`/`predict` prompt:

```bash
python3 -B <skill-dir>/scripts/opentutor.py session pose <session-id> --json '{
  "role": "check",
  "checkType": "diagnosis",
  "nodeId": "<exact-plan-slug>",
  "format": "free",
  "taught": "Optional concise standalone statement of the principle verified here.",
  "question": "...",
  "correctAnswer": "Committed full answer with core reasoning.",
  "explanation": "Core mechanism/principle tested."
}'
```
After the learner responds, record and reveal:
```bash
python3 -B <skill-dir>/scripts/opentutor.py session answer <session-id> --json '{
  "answer": "...",
  "thinking": "...",
  "readingThinking": "...",
  "confidence": null,
  "dontKnow": false,
  "verdict": "correct|partial|incorrect|dont_know",
  "diagnosis": "Concise update to learner mental model."
}'
```
Pay attention to any non-blocking `advisory` returned by `session teach` or `session pose` (advancement guard, pacing guard against long monologues, or variety guard against consecutive check chains). Log standalone insights, tangents to revisit, or unresolved doubts via `session note <session-id> --text "..."` (or `--uncertainty`).

---

## Part F: Universal Discipline Adaptation

Adapt every modality—not only checks—to the native fabric of the learner's discipline:

| Discipline | Foundations & Visual Models | Worked Examples & Demonstrations | Co-Practice & Inquiry | High-Signal Strategic Checks |
| --- | --- | --- | --- | --- |
| **Math / Physics** | Exact definitions, conservation/symmetry laws; geometric sketches, ASCII plots, dimensional maps | Complete annotated derivations exposing *why* each algebraic move works; limiting-case & sign-check contrasting pairs | Co-deriving a proof step by step; investigating boundary limits (`k → 0`, `n → ∞`) to conjecture a law | Fresh boundary/perturbation case, spot the subtle invalid step in a proof, Feynman geometric explanation |
| **CS / Engineering** | Machine/protocol/data-structure invariants; memory layouts, state tables, packet/architecture diagrams | Annotated trace of an algorithm/protocol; **live minimal CLI/code demo** showing actual execution or failure mode; A-vs-B contrasting snippets | Pair-debugging a subtle race/bug; fading a design from scaffolded skeleton to full implementation; probing failure modes | Trace an edge input, diagnose a broken invariant, evaluate an architectural trade-off under constraints |
| **History / Social Science** | Verified institutional rules, economic/geographic constraints; timelines, actor-incentive matrices | Close annotated reading of a primary source/treaty; contrasting two polities facing similar shocks with different outcomes | Co-analyzing an unseen primary excerpt; investigating *"why didn't actors choose the seemingly obvious policy?"* | Interpret a novel excerpt, separate structural causes from triggers, evaluate a historical counterfactual |
| **Philosophy / Law** | Exact definitions, statutory elements, explicit premises; argument trees (`P1, P2 ⊢ C`), rule-element matrices | Annotated case opinion or philosophical argument showing which premise carries the weight; twin fact patterns differing in one legal element | Co-applying a doctrine to an ambiguous fact pattern; stress-testing a principle against edge-case thought experiments | Spot the hidden equivocation/missing element, apply framework to a novel borderline case, construct a counterexample |
| **Medicine / Biology** | Physiological/biochemical mechanisms, anatomical pathways; feedback-loop diagrams, lab-pattern tables | Annotated clinical reasoning trace from mechanism → findings; contrasting twin vignettes separating two look-alike pathologies | Joint differential-diagnosis walkthrough; predicting compensatory responses when one pathway is blocked | Novel clinical vignette predicting lab/symptom shift, explain *why* a treatment helps A but harms B |
| **Languages / Arts / Music** | Phonological/grammatical/harmonic/compositional rules; glossed parallel tables, chord-function maps, voice-leading diagrams | Annotated phrase/passage/progression showing *why* each form works; minimal-pair contrasts showing shifts in nuance or tension | Co-constructing or transforming sentences/phrases/progressions under constraints; analyzing a real piece together | Produce/transform a novel utterance or progression under constraints, diagnose why a natural-sounding variant fails |

---

## Part G: Pausing, Resuming & Completing a Teaching Session

- **Pausing mid-lesson**: run `session close <session-id> --pause`. Next time, run `session resume <session-id> --format text`—shows the compact roadmap, recent teaching trail, last beat summary, and any open question without leaking hidden commitments.
- **Completing a session**: a session is ready to close when the **goal feels self-evident and usable**—verified through an **applied synthesis** (reconstructing, explaining, or deploying the whole chain from foundations to goal without scaffolding):
  1. Run `session close <session-id>` and revisit any flagged unresolved uncertainties or bookmarked tangents.
  2. Offer to distill verified propositions and reasoning chains into the persistent knowledge graph (read [knowledge-graph.md](knowledge-graph.md)) and/or launch an independent Practice session later (read [practice.md](practice.md)). Never auto-generate flashcards unless asked.
