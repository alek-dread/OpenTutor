# Knowledge Graph & Notes Import (3-Stage Pipeline)

The knowledge graph carries objective domain understanding across sessions and feeds future **Probe**, **Practice**, and **Review** sessions.

## 1. What the Graph Stores (and Does NOT Store)

- **Propositions (`graph/nodes.jsonl`)**: self-contained, true, world-facing claims with a short textbook-headword `name`, precise `statement`, optional `aliases`, and source `provenance`.
- **Reasoning chains (`graph/chains.jsonl`)**: jointly-entailing arguments `premises[] ⇒ conclusion`. All premises in one chain work **together**; independent arguments for the same conclusion are separate chains.
- **Two strict boundaries**:
  1. **No learner psychology or mastery scores.** Never store *"the learner understands X"* or confidence ratings—store *"X"*. A misconception discussed in a lesson enters only as its **true correction**.
  2. **Standalone truth with explicit scope boundaries.** Strip all session/document scaffolding (*"Claim 3"*, *"As discussed above"*, *"Step 2"*). Every proposition must make complete sense to a reader who never saw the source, and include its applicability condition whenever a law or model has a boundary (*"Under condition C, X implies Y"* rather than an overgeneralized rule). This directly powers future `probe-premises` and `discrimination` practice.

## 2. Entailment Discipline Across Disciplines

Only genuine **entailment** earns a chain (upward direction: foundations at bottom → derived conclusions above):
- **Earns a chain**: mathematical/logical derivations, physical/biological mechanisms entailing outcomes, statutory/philosophical premises entailing a ruling or thesis, structural/economic constraints causally entailing an institutional result, grammatical rules entailing surface form.
- **Does NOT earn a chain**: pure chronological sequence (*"A happened in 1789, then B in 1791"*), narrative exposition (*"Author X argued Y before Author Z"*), or mere topic-outline containment (*"Chapter 3 covers A and B"*). Keep those as bare propositions in `propositions` (with `chains: []` if no derivation exists).

## 3. Running the 3-Stage Pipeline

Use this exact three-stage pipeline for **both** extracting from a teaching session AND importing notes/files (Markdown, text, PDFs read via `read_file`). For large files, process in coherent stretches sequentially so each stretch sees the prior digest.

### Stage 1 — Extract Findings (Digest-Aware)
1. Check what has already been extracted from this source:
   ```bash
   # Teaching session:
   python3 -B <skill-dir>/scripts/opentutor.py --format text graph digest <session-id>
   # Notes/file import (resolves deterministic src_ ID automatically):
   python3 -B <skill-dir>/scripts/opentutor.py --format text graph digest --file-source "/path/to/notes.md"
   ```
   When extracting a teaching session in a fresh conversation (without chat history in context), inspect its verified material from disk first:
   ```bash
   python3 -B <skill-dir>/scripts/opentutor.py --format text session extract-context <session-id>
   ```
2. Extract ONLY **new** propositions (`p1`, `p2`, ...) and **chains** (`premises` + `conclusion` referencing local IDs `"p1"` OR existing digest IDs `"n_..."` verbatim):
   - **Teaching-session mode**: extract from verified **teacher prose**, logged `session teach` summaries (exposition, visual models, worked examples, demonstrations, co-practice, inquiry, synthesis), `check`/`synthesis` explanations, and `session note` entries (never learner guesses or unverified errors). Focus on the load-bearing ideas arguments run through; drop throwaway examples, notation glosses, and redundant restatements. Attach `messageId` when citing a logged `session note`.
   - **Notes-import mode**: preserve substantive definitions, formulas, facts, claims, and stated derivations faithfully—even standalone facts without derivations—without inventing arguments the notes do not support.

### Stage 2 — Identity Audit (Multilingual BM25 Candidate Search)
Never dump the entire graph into context. Query ranked lexical + stem-ngram + CJK candidates for your proposed findings:
```bash
python3 -B <skill-dir>/scripts/opentutor.py graph candidates --json '{
  "propositions": [
    {"id": "p1", "name": "...", "statement": "...", "aliases": [], "hints": ["optional synonym or cross-language term"]}
  ]
}'
```
For each proposed finding, review its top-5 candidates (paginate with `"offset": 5` or add `hints` when a plausible match might use different terminology or another language—e.g. include English technical keywords in `hints` when auditing Russian findings against a bilingual graph):
- **LINK (`{"id": "p1", "linkTo": "n_existing"}`)** when an existing node's `statement` OR `matchedAliases` already expresses the **same core knowledge point** (paraphrase, compression, alternate wording, or translation).
  - Example LINK: *"Net force equals mass times acceleration ($F = ma$)"* ↔ *"An object's acceleration is proportional to net force and inversely proportional to mass."*
- **KEEP SEPARATE** when the claim is a **specialization, consequence, converse, or adjacent topic**—even in the exact same subject.
  - Example SEPARATE (connect via a chain instead): *"Newton's Second Law ($F = ma$)"* vs. *"Centripetal force in uniform circular motion ($F_c = mv^2/r$)"*.
- **Links only**: the auditor never invents cross-source chains—sources connect purely through identified proposition equivalences.

### Stage 3 — Deterministic Merge & Chain Simplification
Submit `propositions`, `chains`, and audited `links` to `graph merge`:
```bash
# Teaching session extraction:
python3 -B <skill-dir>/scripts/opentutor.py graph merge \
  --source <session-id> --source-kind session --label "<Session Title>" \
  --json '{
    "propositions": [
      {"id": "p1", "name": "Short Headword", "statement": "Complete standalone true claim.", "aliases": []}
    ],
    "chains": [
      {"premises": ["p1", "n_existing123"], "conclusion": "p2"}
    ],
    "links": [
      {"id": "p1", "linkTo": "n_existing456"}
    ]
  }'

# Notes / file import:
python3 -B <skill-dir>/scripts/opentutor.py graph merge \
  --file-source "/path/to/notes.md" --label "Course Notes — Ch. 2" --json '{ ... }'
```

The deterministic merger automatically:
1. Validates all local IDs (rejecting duplicates), link targets, and chain endpoints before touching disk.
2. Appends link lines for matched propositions (keeping the canonical `name`/`statement`, preserving alternate headwords in `altNames`, unioning phrasings into `aliases`, and unioning `provenance`).
3. Deduplicates repeated chains per source.
4. Runs **cycle-safe, order-independent chain simplification** over the graph:
   - *Prefer fewest premises*: drops a chain whose premise set is a strict superset of a leaner chain for the same conclusion.
   - *Strict ancestry cover*: drops a shortcut chain whose premises are already covered by a leaner or more-proximate chain and its transitive ancestors (`[A,B] ⇒ X` + `[X,C] ⇒ Y` simplifies `[A,B,C] ⇒ Y`, and `[A] ⇒ X` + `[X] ⇒ Y` simplifies `[A] ⇒ Y`).

## 4. Exploring & Auditing the Graph

- `graph sessions` — birth-source clusters (most recently updated first).
- `graph propositions [--session <id>] [--full]` — compact names (Prober view) or full statements + aliases.
- `graph inspect <node-id-or-name>` — full neighborhood view: statement, aliases, provenance, incoming derivations, outgoing uses, `relatedSiblings` (structurally related/confusable neighbors for `discrimination` practice and contrast cues), and attached review cues.
- `graph chains [--node <id>] [--session <id>]` — readable `Premise A ∧ Premise B ⇒ Conclusion` derivations.
- `graph find "*term*"` — case-insensitive substring or wildcard search across names, alternate names, statements, and aliases.
- `graph stats` — overall counts of propositions, chains, foundations, standalone nodes, and orphaned-reference warnings.
