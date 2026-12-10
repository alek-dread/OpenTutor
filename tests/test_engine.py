"""Comprehensive unit and integration tests for OpenTutor's deterministic engine."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE_PATH = ROOT / "skills" / "opentutor" / "scripts" / "opentutor.py"

spec = importlib.util.spec_from_file_location("opentutor", ENGINE_PATH)
assert spec and spec.loader
ot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ot)


class EngineTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(
        self,
        *args: str,
        stdin_text: str | None = None,
        expect_ok: bool = True,
    ) -> tuple[int, str, str]:
        proc = subprocess.run(
            [sys.executable, "-B", str(ENGINE_PATH), "--data-dir", str(self.data_dir), *args],
            input=stdin_text,
            capture_output=True,
            text=True,
            check=False,
        )
        if expect_ok:
            self.assertEqual(
                proc.returncode,
                0,
                f"CLI failed for {args}\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}",
            )
        return proc.returncode, proc.stdout, proc.stderr

    def run_json(self, *args: str, stdin_text: str | None = None) -> dict:
        _, out, _ = self.run_cli(*args, stdin_text=stdin_text, expect_ok=True)
        return json.loads(out)


class TestMermaidPlanDAG(unittest.TestCase):
    def test_valid_diamond_dag_and_ascii_render(self) -> None:
        mermaid = """
        %% Comment line
        graph TD
          atom_a[Foundation A] --> mid_c["Intermediate C"]
          atom_b("Foundation B") --> mid_c
          mid_c ==> goal_z[Final Goal]
          atom_a -.-> goal_z
        """
        parsed = ot.parse_mermaid_plan(mermaid)
        node_ids = [n["id"] for n in parsed["nodes"]]
        self.assertEqual(node_ids, ["atom_a", "mid_c", "atom_b", "goal_z"])
        self.assertEqual(len(parsed["edges"]), 4)
        self.assertEqual(parsed["layers"], [["atom_a", "atom_b"], ["mid_c"], ["goal_z"]])

        plan = {"version": 1, **parsed}
        steps = [
            {"phase": "teach", "node_id": "atom_a"},
            {"phase": "teach", "node_id": "atom_a"},
            {"phase": "teach", "node_id": "mid_c"},
        ]
        statuses = ot.derive_plan_statuses(plan, steps)
        self.assertEqual(statuses["current"], "mid_c")
        self.assertEqual(statuses["visited"], ["atom_a"])
        self.assertIn("goal_z", statuses["upcoming"])

        ascii_map = ot.render_plan_ascii(plan, statuses)
        self.assertIn("[✓] atom_a", ascii_map)
        self.assertIn("[▶] mid_c", ascii_map)
        self.assertIn("← atom_a, atom_b", ascii_map)
        self.assertIn("Final Goal ★", ascii_map)

    def test_collects_multiple_errors_with_line_numbers(self) -> None:
        bad = """
        BAD HEADER
        UpperCase[Bad] --> self_loop --> self_loop
        """
        with self.assertRaises(ot.HarnessError) as ctx:
            ot.parse_mermaid_plan(bad)
        msg = str(ctx.exception)
        self.assertIn("line 2:", msg)
        self.assertIn("UpperCase", msg)
        self.assertIn("self-loop", msg)

    def test_cycle_detection(self) -> None:
        cyclic = """
        graph TD
          a[A] --> b[B] --> c[C] --> a
        """
        with self.assertRaises(ot.HarnessError) as ctx:
            ot.parse_mermaid_plan(cyclic)
        self.assertIn("Cycle detected", str(ctx.exception))

    def test_fenced_mermaid_edge_labels_semicolons_and_revisit_counts(self) -> None:
        fenced = """```mermaid
        graph TD
          root[Root Truth] -->|requires| mid[Middle Step];
          mid ==>|entails| goal[Target Goal];
        ```"""
        parsed = ot.parse_mermaid_plan(fenced)
        self.assertEqual([n["id"] for n in parsed["nodes"]], ["root", "mid", "goal"])
        self.assertEqual(len(parsed["edges"]), 2)

        # Revisit: root -> mid -> root must keep visited disjoint from current
        plan = {"version": 1, **parsed}
        steps = [
            {"phase": "teach", "status": "answered", "node_id": "root"},
            {"phase": "teach", "status": "answered", "node_id": "mid"},
            {"phase": "teach", "status": "answered", "node_id": "root"},
            # Dismissed step on goal must NOT affect status!
            {"phase": "teach", "status": "dismissed", "node_id": "goal"},
        ]
        statuses = ot.derive_plan_statuses(plan, steps)
        self.assertEqual(statuses["current"], "root")
        self.assertEqual(statuses["visited"], ["mid"])
        self.assertEqual(statuses["upcoming"], ["goal"])
        ascii_map = ot.render_plan_ascii(plan, statuses)
        self.assertIn("1 visited, 1 current, 1 upcoming", ascii_map)

        # Single-layer plan shows "Foundations & Goal"
        single = ot.parse_mermaid_plan("graph TD\n  only[Single Concept]")
        s_ascii = ot.render_plan_ascii({"version": 1, **single}, {"current": None, "visited": [], "upcoming": ["only"]})
        self.assertIn("Foundations & Goal", s_ascii)

    def test_arrows_inside_labels_stadium_shapes_and_structural_warnings(self) -> None:
        tricky = """
        graph TD
          cpu["Ring 3 --> Ring 0 switch"] -- enables --> mmu(["Array indexing a[i] & page tables"])
          orphan[Unconnected branch]
        """
        parsed = ot.parse_mermaid_plan(tricky)
        titles = {n["id"]: n["title"] for n in parsed["nodes"]}
        self.assertEqual(titles["cpu"], "Ring 3 --> Ring 0 switch")
        self.assertEqual(titles["mmu"], "Array indexing a[i] & page tables")
        self.assertEqual(len(parsed["edges"]), 1)

        struct = ot.analyze_plan_structure(parsed)
        self.assertEqual(struct["roots"], ["cpu", "orphan"])
        self.assertEqual(struct["sinks"], ["mmu", "orphan"])
        self.assertTrue(any("Isolated node" in w for w in struct["warnings"]))
        self.assertTrue(any("disconnected" in w for w in struct["warnings"]))

        # Single-dash arrow gives actionable hint
        with self.assertRaises(ot.HarnessError) as ctx:
            ot.parse_mermaid_plan("graph TD\n  a -> b")
        self.assertIn("use `-->` instead of `->`", str(ctx.exception))


class TestTeachingSessionMachine(EngineTestBase):
    def test_phase_gates_commitments_and_replanning(self) -> None:
        created = self.run_json("session", "new", "--kind", "teach", "--title", "Chain Rule", "--mechanic", "mc")
        sid = created["sessionId"]
        self.assertEqual(created["phase"], "probe")

        # Cannot plan before probe-done
        code, _, err = self.run_cli("session", "plan", sid, "--mermaid", "graph TD\n  a --> b", expect_ok=False)
        self.assertNotEqual(code, 0)
        self.assertIn("probe-done", err)

        # Cannot attach nodeId during probe
        code, _, err = self.run_cli(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps({"format": "free", "nodeId": "a", "question": "Q", "correctAnswer": "A"}),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("must NOT carry `nodeId`", err)

        # Cannot pass teaching role during probe
        code, _, err = self.run_cli(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps({"format": "free", "role": "check", "question": "Q", "correctAnswer": "A"}),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("Invalid `role`", err)

        # Pose MC probe with shuffle
        posed = self.run_json(
            "session",
            "pose",
            sid,
            "--shuffle",
            "--json",
            json.dumps(
                {
                    "format": "mc",
                    "question": "What is d/dx sin(2x)?",
                    "options": [
                        {"value": "right", "label": "2 cos(2x)"},
                        {"value": "wrong1", "label": "cos(2x)"},
                        {"value": "wrong2", "label": "-2 cos(2x)"},
                    ],
                    "explanation": "Outer derivative times inner rate of change.",
                    "correctAnswer": "right",
                }
            ),
        )
        self.assertEqual(len(posed["options"]), 3)

        # Hidden commitment check: `session show` hides correctAnswer while open
        shown = self.run_json("session", "show", sid)
        self.assertNotIn("correctAnswer", shown["steps"][0])
        self.assertNotIn("explanation", shown["steps"][0])

        # Cannot pose second question while one is open
        code, _, err = self.run_cli(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps({"format": "free", "question": "Q2", "correctAnswer": "A2"}),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("already open", err)

        # Cannot probe-done while question is open
        code, _, err = self.run_cli(
            "session",
            "probe-done",
            sid,
            "--json",
            json.dumps({"strands": [{"strand": "s", "assessment": "a"}]}),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("still open", err)

        # Determine which shuffled letter maps to "2 cos(2x)"
        right_letter = next(o["letter"] for o in posed["options"] if o["label"] == "2 cos(2x)")
        ans = self.run_json(
            "session",
            "answer",
            sid,
            "--json",
            json.dumps({"answer": f"{right_letter})", "confidence": 85, "thinking": "inner rate multiplies outer slope"}),
        )
        self.assertTrue(ans["mechanicalCorrect"])
        self.assertEqual(ans["verdict"], "correct")
        self.assertEqual(ans["committedExplanation"], "Outer derivative times inner rate of change.")

        # Conclude probe
        pd = self.run_json(
            "session",
            "probe-done",
            sid,
            "--json",
            json.dumps(
                {
                    "goal": "Derive chain rule from local linear scaling",
                    "strands": [{"strand": "derivatives", "assessment": "Floor: power/trig; Ceiling: composition"}],
                }
            ),
        )
        self.assertEqual(pd["phase"], "plan")

        # Cannot call probe-done twice
        code, _, _ = self.run_cli(
            "session",
            "probe-done",
            sid,
            "--json",
            json.dumps({"strands": [{"strand": "x", "assessment": "y"}]}),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)

        # Create DAG plan
        plan1 = self.run_json(
            "session",
            "plan",
            sid,
            "--mermaid",
            "graph TD\n  local-linearity[Local linear stretch] --> rate-multiply[Rates multiply in series]",
        )
        self.assertEqual(plan1["version"], 1)
        self.assertEqual(plan1["nodeIds"], ["local-linearity", "rate-multiply"])
        self.assertEqual(plan1["sinks"], ["rate-multiply"])

        # First tagged teaching question flips phase plan -> teach
        p_pred = self.run_json(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps(
                {
                    "role": "predict",
                    "nodeId": "local-linearity",
                    "format": "free",
                    "question": "If step 1 triples a tiny change and step 2 doubles it, what happens overall?",
                    "correctAnswer": "The net change scales by 6x (the product of local factors).",
                }
            ),
        )
        self.assertEqual(p_pred["phase"], "teach")

        # Answer with IDK + mistaken verdict="incorrect" normalizes cleanly to dont_know
        a_idk = self.run_json(
            "session",
            "answer",
            sid,
            "--json",
            json.dumps(
                {
                    "dontKnow": True,
                    "confidence": 90,
                    "verdict": "incorrect",
                    "thinking": "not sure if they add or multiply",
                }
            ),
        )
        self.assertEqual(a_idk["verdict"], "dont_know")
        self.assertTrue(len(a_idk["warnings"]) >= 1)

        # Mid-lesson replan adds an earlier root; existing node stays current
        plan2 = self.run_json(
            "session",
            "plan",
            sid,
            "--mermaid",
            "graph TD\n  tiny-step[Zooming in looks linear] --> local-linearity[Local linear stretch] --> rate-multiply[Rates multiply]",
        )
        self.assertEqual(plan2["version"], 2)
        shown2 = self.run_json("session", "show", sid)
        self.assertEqual(shown2["planStatuses"]["current"], "local-linearity")
        self.assertIn("nodeStats", shown2)

        # Log uncertainty, resolve it, and verify close reports 0 unresolved
        u = self.run_json("session", "note", sid, "--uncertainty", "--text", "Verify historical attribution of Leibniz notation")
        self.run_json("session", "note", sid, "--resolve", u["uncertaintyId"])

        # Test dismissed question flow (does not wedge session)
        self.run_json(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps(
                {
                    "role": "check",
                    "nodeId": "rate-multiply",
                    "format": "mc",
                    "question": "Check?",
                    "options": [{"value": "x", "label": "Alpha"}, {"value": "y", "label": "Beta"}],
                    "explanation": "Alpha holds.",
                    "correctAnswer": "x",
                }
            ),
        )
        d_ans = self.run_json("session", "answer", sid, "--json", json.dumps({"dismissed": True}))
        self.assertEqual(d_ans["verdict"], "dismissed")

        # Label-based MC answer matching + taught provenance
        self.run_json(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps(
                {
                    "role": "check",
                    "nodeId": "rate-multiply",
                    "format": "mc",
                    "taught": "Composition scales local rates multiplicatively.",
                    "question": "Check 2?",
                    "options": [{"value": "x", "label": "Alpha"}, {"value": "y", "label": "Beta"}],
                    "explanation": "Alpha holds.",
                    "correctAnswer": "x",
                }
            ),
        )
        l_ans = self.run_json("session", "answer", sid, "--json", json.dumps({"answer": "alpha"}))
        self.assertTrue(l_ans["mechanicalCorrect"])

        # Pause -> auto-reactivate; complete -> refuse mutation until resume
        paused = self.run_json("session", "close", sid, "--pause")
        self.assertEqual(paused["status"], "paused")

        # extract-context captures `taught` and explanations
        ext = self.run_json("session", "extract-context", sid)
        self.assertTrue(any(s.get("taught") == "Composition scales local rates multiplicatively." for s in ext["verifiedSteps"]))

        closed = self.run_json("session", "close", sid)
        self.assertEqual(len(closed["unresolvedUncertainties"]), 0)
        self.assertEqual(closed["status"], "completed")

        # Completed session rejects new pose until resumed
        code, _, err = self.run_cli(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps({"role": "check", "nodeId": "rate-multiply", "format": "free", "question": "Q", "correctAnswer": "A"}),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("session resume", err)

        resumed = self.run_json("session", "resume", sid)
        self.assertTrue(resumed["reopened"])
        self.assertEqual(resumed["status"], "active")

    def test_mc_shuffled_letter_never_hijacked_by_internal_value(self) -> None:
        # Regression test: options have internal values 'a', 'b', 'c' shuffled to B, A, C.
        options = [
            {"letter": "A", "value": "b", "label": "Right claim"},
            {"letter": "B", "value": "a", "label": "Wrong claim 1"},
            {"letter": "C", "value": "c", "label": "Wrong claim 2"},
        ]
        # Learner picks displayed letter "b" -> MUST match letter B (value='a'), NOT option A (value='b')!
        matched_b = ot._match_mc_option("b", options)
        self.assertIsNotNone(matched_b)
        self.assertEqual(matched_b["letter"], "B")
        self.assertEqual(matched_b["value"], "a")

        matched_a_paren = ot._match_mc_option("(A)", options)
        self.assertEqual(matched_a_paren["letter"], "A")
        self.assertEqual(matched_a_paren["value"], "b")

        matched_opt_c = ot._match_mc_option("option c.", options)
        self.assertEqual(matched_opt_c["letter"], "C")

        matched_label = ot._match_mc_option("Right claim", options)
        self.assertEqual(matched_label["letter"], "A")

    def test_advancement_advisory_and_downward_repair(self) -> None:
        sid = self.run_json("session", "new", "--kind", "teach", "--title", "Adv Test")["sessionId"]
        self.run_json("session", "probe-done", sid, "--json", json.dumps({"strands": [{"strand": "s", "assessment": "a"}]}))
        self.run_json("session", "plan", sid, "--mermaid", "graph TD\n  root[R] --> mid[M] --> goal[G]")

        # Fail a check on mid
        self.run_json(
            "session", "pose", sid, "--json",
            json.dumps({"role": "check", "nodeId": "mid", "format": "free", "question": "Q", "correctAnswer": "A"}),
        )
        self.run_json("session", "answer", sid, "--json", json.dumps({"answer": "wrong", "verdict": "incorrect"}))

        # Advancing FORWARD to goal emits non-blocking advisory
        fwd = self.run_json(
            "session", "pose", sid, "--json",
            json.dumps({"role": "predict", "nodeId": "goal", "format": "free", "question": "Q2", "correctAnswer": "A2"}),
        )
        self.assertIsNotNone(fwd["advisory"])
        self.assertIn("mid", fwd["advisory"])
        self.run_json("session", "answer", sid, "--json", json.dumps({"dismissed": True}))

        # Repairing DOWNWARD to prerequisite ancestor `root` emits NO advisory
        down = self.run_json(
            "session", "pose", sid, "--json",
            json.dumps({"role": "check", "nodeId": "root", "format": "free", "question": "Q3", "correctAnswer": "A3"}),
        )
        self.assertIsNone(down["advisory"])

    def test_invalid_verdict_and_corrupt_inputs_return_clean_error(self) -> None:
        sid = self.run_json("session", "new", "--kind", "teach", "--title", "Err Test")["sessionId"]
        self.run_json("session", "pose", sid, "--json", json.dumps({"format": "free", "question": "Q", "correctAnswer": "A"}))
        code, _, err = self.run_cli(
            "session", "answer", sid, "--json", json.dumps({"answer": "x", "verdict": "banana"}), expect_ok=False
        )
        self.assertEqual(code, 2)
        self.assertIn("Invalid `verdict`", json.loads(err)["error"])

        # Missing payload file -> clean JSON error, no traceback
        code, _, err = self.run_cli("session", "answer", sid, "--file", "/nonexistent/file.json", expect_ok=False)
        self.assertEqual(code, 2)
        self.assertIn("Cannot read payload file", json.loads(err)["error"])

        # Bad timestamp -> clean JSON error
        code, _, err = self.run_cli("review", "due", "--now", "not-a-timestamp", expect_ok=False)
        self.assertEqual(code, 2)
        self.assertIn("Invalid ISO-8601", json.loads(err)["error"])

    def test_multimodal_session_teach_workflow_and_advisories(self) -> None:
        sid = self.run_json(
            "session", "new", "--kind", "teach", "--title", "Virtual Memory", "--discipline", "OS"
        )["sessionId"]

        # Cannot call session teach during probe phase
        code, _, err = self.run_cli(
            "session", "teach", sid, "--node", "mmu", "--method", "exposition", "--summary", "Too early", expect_ok=False
        )
        self.assertEqual(code, 2)
        self.assertIn("probe-done", err)

        # Fast-track calibration (0 probe questions) with learnerProfile
        pd = self.run_json(
            "session",
            "probe-done",
            sid,
            "--json",
            json.dumps(
                {
                    "goal": "Understand page tables, TLB, and process memory isolation",
                    "strands": [{"strand": "Memory addressing", "assessment": "Novice in OS internals; knows C pointers"}],
                    "learnerProfile": "Novice in OS kernels; learns best from exposition + diagrams + worked traces before checks.",
                    "summary": "Start from virtual vs physical addresses using visual layouts and worked translation traces.",
                }
            ),
        )
        self.assertEqual(pd["phase"], "plan")

        self.run_json(
            "session",
            "plan",
            sid,
            "--mermaid",
            "graph TD\n  virt-addr[Virtual vs Physical Addresses] --> page-table[Page Table Translation] --> tlb[TLB Caching]",
        )

        # First `session teach` beat flips phase plan -> teach without needing a quiz!
        t1 = self.run_json(
            "session",
            "teach",
            sid,
            "--node",
            "virt-addr",
            "--method",
            "exposition",
            "--summary",
            "Every process sees its own private virtual address space mapped to physical RAM frames by the MMU.",
        )
        self.assertEqual(t1["phase"], "teach")
        self.assertEqual(t1["method"], "exposition")
        self.assertIsNone(t1["advisory"])

        # Subsequent delivery beats (2nd and 3rd consecutive) emit no pacing advisory yet
        t2 = self.run_json(
            "session",
            "teach",
            sid,
            "--node",
            "virt-addr",
            "--method",
            "visual-model",
            "--summary",
            "ASCII diagram separating per-process virtual pages from shared physical frame slots.",
        )
        self.assertIsNone(t2["advisory"])

        t3 = self.run_json(
            "session",
            "teach",
            sid,
            "--json",
            json.dumps(
                {
                    "nodeId": "page-table",
                    "method": "worked-example",
                    "summary": "Step-by-step translation of 0x2048 into physical frame #7 plus offset 0x048.",
                }
            ),
        )
        self.assertIsNone(t3["advisory"])

        # 4th consecutive delivery-only beat triggers gentle non-blocking pacing advisory
        t4 = self.run_json(
            "session",
            "teach",
            sid,
            "--node",
            "page-table",
            "--method",
            "demonstration",
            "--summary",
            "Contrasting trace: valid page-table entry vs unmapped page triggering a page fault.",
        )
        self.assertIsNotNone(t4["advisory"])
        self.assertIn("Pacing advisory", t4["advisory"])

        # Interactive co-practice beat resets delivery streak and logs qualitative mastery signal
        t5 = self.run_json(
            "session",
            "teach",
            sid,
            "--node",
            "page-table",
            "--method",
            "co-practice",
            "--summary",
            "Jointly translated a 2-level address and diagnosed a permission-bit fault.",
            "--evidence",
            "Learner confused page offset with frame index at step 1.",
            "--mastery",
            "misconception",
        )
        self.assertIsNone(t5["advisory"])

        # Moving forward to `tlb` right after a misconception on `page-table` triggers advancement advisory
        t_premature = self.run_json(
            "session",
            "teach",
            sid,
            "--node",
            "tlb",
            "--method",
            "exposition",
            "--summary",
            "Preview of TLB lookup.",
        )
        self.assertIsNotNone(t_premature["advisory"])
        self.assertIn("Advancement advisory", t_premature["advisory"])

        # Repair on `page-table` with solid signal + cross-node relatedNodes
        t_repair = self.run_json(
            "session",
            "teach",
            sid,
            "--node",
            "page-table",
            "--method",
            "co-practice",
            "--summary",
            "Re-worked offset invariance across virtual and physical frames.",
            "--mastery",
            "solid",
            "--related-nodes",
            "virt-addr",
        )
        self.assertIsNone(t_repair["advisory"])

        # Now moving forward to `tlb` emits NO advancement advisory!
        p_inq = self.run_json(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps(
                {
                    "role": "inquiry",
                    "nodeId": "tlb",
                    "format": "free",
                    "question": "If every memory read requires walking a 4-level page table in RAM, what happens to latency?",
                    "correctAnswer": "Every data access multiplies into 5 RAM accesses unless recent translations are cached on-CPU (TLB).",
                }
            ),
        )
        self.assertIsNone(p_inq["advisory"])
        self.assertEqual(p_inq["role"], "inquiry")

        # Cannot log `session teach` while a posed prompt is still open
        code, _, err = self.run_cli(
            "session", "teach", sid, "--node", "tlb", "--method", "dialogue", "--summary", "Blocked", expect_ok=False
        )
        self.assertEqual(code, 2)
        self.assertIn("currently open", err)

        self.run_json(
            "session", "answer", sid, "--json", json.dumps({"answer": "5x RAM lookups!", "verdict": "correct"})
        )

        # Variety advisory: 4 consecutive passing checks triggers gentle non-blocking advisory
        for idx in range(4):
            posed_c = self.run_json(
                "session",
                "pose",
                sid,
                "--json",
                json.dumps(
                    {
                        "role": "check",
                        "checkType": "application",
                        "nodeId": "tlb",
                        "format": "free",
                        "question": f"Check {idx}",
                        "correctAnswer": f"Ans {idx}",
                    }
                ),
            )
            if idx < 3:
                self.assertIsNone(posed_c["advisory"])
            else:
                self.assertIsNotNone(posed_c["advisory"])
                self.assertIn("Variety advisory", posed_c["advisory"])
            self.run_json("session", "answer", sid, "--json", json.dumps({"answer": "ok", "verdict": "correct"}))

        # Capstone synthesis beat + verify nodeStats, compact resume, and extract-context
        self.run_json(
            "session",
            "teach",
            sid,
            "--node",
            "tlb",
            "--method",
            "synthesis",
            "--summary",
            "Unified address translation pipeline: virtual address -> TLB check -> page table walk -> physical frame.",
            "--related-nodes",
            "virt-addr,page-table",
            "--mastery",
            "solid",
        )
        shown = self.run_json("session", "show", sid, "--compact")
        self.assertEqual(shown["planStatuses"]["current"], "tlb")
        self.assertEqual(sorted(shown["planStatuses"]["visited"]), ["page-table", "virt-addr"])
        self.assertEqual(shown["nodeStats"]["page-table"]["methods"]["worked-example"], 1)
        self.assertEqual(shown["nodeStats"]["page-table"]["methods"]["co-practice"], 2)
        self.assertEqual(shown["nodeStats"]["page-table"]["lastMasterySignal"], "solid")
        self.assertEqual(shown["nodeStats"]["tlb"]["inquiries"], 1)
        self.assertEqual(shown["nodeStats"]["tlb"]["checks"], 4)

        _, res_txt, _ = self.run_cli("--format", "text", "session", "resume", sid)
        self.assertIn("Learner profile:", res_txt)
        self.assertIn("Recent teaching trail:", res_txt)
        self.assertIn("Last beat [", res_txt)

        ext_txt = self.run_cli("--format", "text", "session", "extract-context", sid)[1]
        self.assertIn("teach:worked-example", ext_txt)
        self.assertIn("teach:synthesis (solid)", ext_txt)

        # Validation errors: mixing flags and --json, bad method, bad mastery
        code, _, err = self.run_cli(
            "session", "teach", sid, "--node", "tlb", "--json", "{}", expect_ok=False
        )
        self.assertEqual(code, 2)
        self.assertIn("not both", json.loads(err)["error"])

        code, _, err = self.run_cli(
            "session", "teach", sid, "--json", json.dumps({"nodeId": "tlb", "method": "lecture-loop", "summary": "x"}), expect_ok=False
        )
        self.assertEqual(code, 2)
        self.assertIn("Invalid `method`", json.loads(err)["error"])


class TestPracticeMachine(EngineTestBase):
    def test_practice_gates_hints_interleaving_and_retests(self) -> None:
        merged = self.run_json(
            "graph",
            "merge",
            "--source",
            "sess_seed",
            "--label",
            "Seed Lesson",
            "--json",
            json.dumps(
                {
                    "propositions": [
                        {"id": "p1", "name": "Law A", "statement": "Premise A holds universally."},
                        {"id": "p2", "name": "Law B", "statement": "Premise B follows from A."},
                    ],
                    "chains": [{"premises": ["p1"], "conclusion": "p2"}],
                }
            ),
        )
        n1, n2 = merged["idMap"]["p1"], merged["idMap"]["p2"]

        sess = self.run_json(
            "session", "new", "--kind", "practice", "--title", "Practice Laws", "--targets", f"{n1},Law B"
        )
        sid = sess["sessionId"]
        self.assertEqual(sess["targets"], [n1, n2])

        # Initial stream recommendation picks n1 first (higher out-degree: premise of Law B!)
        st0 = self.run_json("practice", "status", sid)
        self.assertEqual(st0["recommendedNext"]["target"], n1)
        self.assertEqual(st0["recommendedNext"]["mode"], "recall")

        # Pose problem 1 on n1
        p1 = self.run_json(
            "practice",
            "pose",
            sid,
            "--json",
            json.dumps(
                {
                    "mode": "recall",
                    "targets": [n1],
                    "statement": "Situation 1 requiring Law A.",
                    "modelSolution": "Apply Law A directly -> result 1.",
                }
            ),
        )
        self.assertIsNone(p1["interleavingWarning"])

        # Cannot pose while problem 1 is active
        code, _, err = self.run_cli(
            "practice",
            "pose",
            sid,
            "--json",
            json.dumps({"mode": "recall", "statement": "S2", "modelSolution": "M2"}),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("already active", err)

        # Model solution is hidden in `session show` while active
        shown = self.run_json("session", "show", sid)
        self.assertNotIn("modelSolution", shown["practice"]["problems"][0])

        # Log hints R1 then R3
        self.run_json("practice", "hint", sid, "--rung", "R1", "--note", "pattern nudge")
        h2 = self.run_json("practice", "hint", sid, "--rung", "R3", "--note", "named law")
        self.assertEqual(h2["highestRung"], "R3")

        # Conclude with R3 -> auto-queued for retest! Recommended next interleaves to n2!
        c1 = self.run_json(
            "practice",
            "conclude",
            sid,
            "--json",
            json.dumps(
                {
                    "outcome": "solvedWithHints",
                    "verdict": "Retrieved after naming Law A.",
                    "rung": None,
                    "missClass": "cue",
                    "retest": True,
                }
            ),
        )
        self.assertEqual(c1["rung"], "R3")
        self.assertTrue(c1["queuedForRetest"])
        self.assertEqual(c1["revealedSolution"], "Apply Law A directly -> result 1.")
        self.assertEqual(c1["retestQueueCount"], 1)
        self.assertEqual(c1["recommendedNext"]["target"], n2)

        # Repeating same target triggers interleaving warning
        p2 = self.run_json(
            "practice",
            "pose",
            sid,
            "--json",
            json.dumps(
                {
                    "mode": "recall",
                    "targets": [n1],
                    "statement": "Fresh surface situation for Law A.",
                    "modelSolution": "Apply Law A cleanly -> result 2.",
                }
            ),
        )
        self.assertIsNotNone(p2["interleavingWarning"])

        # Solving cleanly clears retest queue and advances nextMode to discrimination
        c2 = self.run_json(
            "practice",
            "conclude",
            sid,
            "--json",
            json.dumps(
                {
                    "outcome": "solved",
                    "verdict": "Clean independent retrieval.",
                    "rung": None,
                    "missClass": None,
                    "retest": False,
                }
            ),
        )
        self.assertEqual(c2["retestQueueCount"], 0)
        st = self.run_json("practice", "status", sid)
        self.assertEqual(st["targetEvidence"][n1]["nextMode"], "discrimination")
        self.assertEqual(st["targetEvidence"][n1]["difficultyGuidance"], "notch-up")

    def test_retest_mode_parity_dismissed_and_single_target_interleaving(self) -> None:
        merged = self.run_json(
            "graph", "merge", "--source", "sess_p", "--label", "Single",
            "--json", json.dumps({"propositions": [{"id": "p1", "name": "Rule X", "statement": "X holds."}], "chains": []}),
        )
        n1 = merged["idMap"]["p1"]
        sid = self.run_json("session", "new", "--kind", "practice", "--title", "Single Target", "--targets", n1)["sessionId"]

        # Fail discrimination on n1 -> queued for discrimination retest
        self.run_json(
            "practice", "pose", sid, "--json",
            json.dumps({"mode": "discrimination", "targets": [n1], "statement": "Discrim 1", "modelSolution": "Sol"}),
        )
        c1 = self.run_json(
            "practice", "conclude", sid, "--json",
            json.dumps({"outcome": "surrendered", "verdict": "Confused with rival.", "missClass": "discrimination", "retest": True}),
        )
        self.assertEqual(c1["retestQueueCount"], 1)

        # Single-target session suppresses spurious interleaving warning
        p2 = self.run_json(
            "practice", "pose", sid, "--json",
            json.dumps({"mode": "recall", "targets": [n1], "statement": "Drop back to recall", "modelSolution": "Sol"}),
        )
        self.assertIsNone(p2["interleavingWarning"])

        # Passing RECALL does NOT clear queued DISCRIMINATION retest!
        c2 = self.run_json(
            "practice", "conclude", sid, "--json",
            json.dumps({"outcome": "solved", "verdict": "Recall OK.", "retest": False}),
        )
        self.assertEqual(c2["retestQueueCount"], 1)

        # Dismissed problem does NOT count as miss or add to retest queue
        self.run_json(
            "practice", "pose", sid, "--json",
            json.dumps({"mode": "discrimination", "targets": [n1], "statement": "Broken prompt", "modelSolution": "Sol"}),
        )
        c_dis = self.run_json(
            "practice", "conclude", sid, "--json",
            json.dumps({"outcome": "dismissed", "verdict": "Prompt had typo.", "retest": False}),
        )
        self.assertEqual(c_dis["retestQueueCount"], 1)
        st_dis = self.run_json("practice", "status", sid)
        self.assertEqual(st_dis["targetEvidence"][n1]["consecutiveMisses"], 0)

        # Passing DISCRIMINATION cleanly DOES clear the queued discrimination retest!
        self.run_json(
            "practice", "pose", sid, "--json",
            json.dumps({"mode": "discrimination", "targets": [n1], "statement": "Fresh discrim", "modelSolution": "Sol"}),
        )
        c3 = self.run_json(
            "practice", "conclude", sid, "--json",
            json.dumps({"outcome": "solved", "verdict": "Clean discrimination.", "retest": False}),
        )
        self.assertEqual(c3["retestQueueCount"], 0)

    def test_untagged_retest_queue_isolation_and_honest_verdict_guards(self) -> None:
        sess = self.run_json("session", "new", "--kind", "practice", "--title", "Free-form Contract Law")
        sid = sess["sessionId"]

        # Problem 1 (untagged) fails / surrendered -> enters retest queue
        p1 = self.run_json(
            "practice",
            "pose",
            sid,
            "--json",
            json.dumps({"mode": "recall", "statement": "Offer vs invitation to treat", "modelSolution": "Display is invitation."}),
        )
        self.run_json("practice", "hint", sid, "--rung", "R2", "--note", "candidate family")
        # Honest-verdict guard rejects outcome="solved" when hints exist
        code, _, err = self.run_cli(
            "practice",
            "conclude",
            sid,
            "--json",
            json.dumps({"outcome": "solved", "verdict": "ok", "rung": None, "missClass": None, "retest": False}),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("solvedWithHints", err)

        self.run_json(
            "practice",
            "conclude",
            sid,
            "--json",
            json.dumps({"outcome": "surrendered", "verdict": "Missed distinction.", "rung": "R2", "missClass": "discrimination", "retest": True}),
        )

        # Reject bogus retestsProblemId
        code, _, err = self.run_cli(
            "practice",
            "pose",
            sid,
            "--json",
            json.dumps({"mode": "recall", "retestsProblemId": "prob_nonexistent", "statement": "X", "modelSolution": "Y"}),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("Unknown `retestsProblemId`", err)

        # Reject solvedWithHints when no hints were logged and rung is null
        self.run_json(
            "practice",
            "pose",
            sid,
            "--json",
            json.dumps({"mode": "recall", "statement": "Unrelated consideration question", "modelSolution": "Past consideration invalid."}),
        )
        code, _, err = self.run_cli(
            "practice",
            "conclude",
            sid,
            "--json",
            json.dumps({"outcome": "solvedWithHints", "verdict": "used hint?", "rung": None}),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("requires logged hints", err)

        # Solving an UNRELATED untagged problem cleanly must NOT wipe p1 from retest queue!
        c_unrel = self.run_json(
            "practice",
            "conclude",
            sid,
            "--json",
            json.dumps({"outcome": "solved", "verdict": "Clean.", "rung": None, "missClass": None, "retest": False}),
        )
        self.assertEqual(c_unrel["retestQueueCount"], 1)

        # Failed retest replaces old p1 entry instead of duplicating queue!
        p_fail_ret = self.run_json(
            "practice",
            "pose",
            sid,
            "--json",
            json.dumps({"mode": "recall", "retestsProblemId": p1["problemId"], "statement": "Retest 1", "modelSolution": "Sol"}),
        )
        c_fail_ret = self.run_json(
            "practice",
            "conclude",
            sid,
            "--json",
            json.dumps({"outcome": "surrendered", "verdict": "Still missed.", "retest": True}),
        )
        self.assertEqual(c_fail_ret["retestQueueCount"], 1)

        # Passing retest of p_fail_ret clears queue completely!
        self.run_json(
            "practice",
            "pose",
            sid,
            "--json",
            json.dumps(
                {
                    "mode": "recall",
                    "retestsProblemId": p_fail_ret["problemId"],
                    "statement": "Fresh surface for offer vs invitation",
                    "modelSolution": "Catalog listing is invitation to treat.",
                }
            ),
        )
        c_ret = self.run_json(
            "practice",
            "conclude",
            sid,
            "--json",
            json.dumps({"outcome": "solved", "verdict": "Retest passed.", "rung": None, "missClass": None, "retest": False}),
        )
        self.assertEqual(c_ret["retestQueueCount"], 0)


class TestKnowledgeGraphAndSimplification(EngineTestBase):
    def test_merge_link_bm25_and_simplify_chains(self) -> None:
        m1 = self.run_json(
            "graph",
            "merge",
            "--source",
            "sess_1",
            "--label",
            "Foundations of Thermodynamics",
            "--json",
            json.dumps(
                {
                    "propositions": [
                        {"id": "pA", "name": "Energy Conservation", "statement": "Total energy in an isolated system is constant."},
                        {"id": "pB", "name": "Heat Transfer", "statement": "Heat is energy transferred due to temperature difference."},
                        {"id": "pC", "name": "Work Done", "statement": "Mechanical work transfers energy across a boundary."},
                        {"id": "pX", "name": "Heat-Energy Balance", "statement": "Heat input changes energy when no work occurs."},
                        {"id": "pY", "name": "First Law", "statement": "Change in internal energy equals heat added minus work done."},
                    ],
                    "chains": [
                        {"premises": ["pA", "pB"], "conclusion": "pX"},
                        {"premises": ["pX", "pC"], "conclusion": "pY"},
                        {"premises": ["pA", "pB", "pC"], "conclusion": "pY"},
                    ],
                }
            ),
        )
        self.assertEqual(m1["nodesCreated"], 5)
        self.assertEqual(m1["chainsAdded"], 3)
        self.assertEqual(m1["chainsSimplified"], 1)

        # Verify BM25 finds Energy Conservation for a paraphrase
        cands = self.run_json(
            "graph",
            "candidates",
            "--json",
            json.dumps(
                {
                    "propositions": [
                        {
                            "id": "q1",
                            "name": "Conservation of Energy",
                            "statement": "Isolated systems never lose or create total energy.",
                        }
                    ]
                }
            ),
        )
        top_id = cands["matches"][0]["candidateIds"][0]
        self.assertEqual(top_id, m1["idMap"]["pA"])

        # Import notes file linking q1 -> pA and adding leaner chain [pA] => pX
        m2 = self.run_json(
            "graph",
            "merge",
            "--file-source",
            "/notes/thermo.md",
            "--label",
            "Thermo Notes",
            "--json",
            json.dumps(
                {
                    "propositions": [
                        {
                            "id": "q1",
                            "name": "Conservation of Energy",
                            "statement": "Isolated systems never lose or create total energy.",
                            "aliases": ["Energy cannot be created or destroyed"],
                        },
                        {
                            "id": "q2",
                            "name": "Entropy Increase",
                            "statement": "Entropy of an isolated system does not decrease.",
                        },
                    ],
                    "chains": [
                        {"premises": ["q1"], "conclusion": m1["idMap"]["pX"]},
                    ],
                    "links": [{"id": "q1", "linkTo": m1["idMap"]["pA"]}],
                }
            ),
        )
        self.assertEqual(m2["nodesLinked"], 1)
        self.assertEqual(m2["nodesCreated"], 1)
        self.assertEqual(m2["chainsSimplified"], 1)

        # Check linked node preserves canonical name, records altNames, unions aliases & provenance
        props_full = self.run_json("graph", "propositions", "--full")
        node_a = next(n for n in props_full["propositions"] if n["id"] == m1["idMap"]["pA"])
        self.assertEqual(node_a["name"], "Energy Conservation")
        self.assertIn("Conservation of Energy", node_a["altNames"])
        self.assertIn("Isolated systems never lose or create total energy.", node_a["aliases"])
        self.assertIn("Energy cannot be created or destroyed", node_a["aliases"])
        self.assertEqual(len(node_a["provenance"]), 2)

        # `graph inspect` returns neighborhood chains cleanly
        insp = self.run_json("graph", "inspect", m1["idMap"]["pX"])
        self.assertEqual(len(insp["incomingChains"]), 1)
        self.assertEqual(len(insp["outgoingChains"]), 1)

        # `graph digest --file-source` resolves normalized path
        dig = self.run_json("graph", "digest", "--file-source", "/notes//thermo.md")
        self.assertEqual(dig["nodeCount"], 2)

        # Birth source stays sess_1 (first provenance point)
        sess_props = self.run_json("graph", "propositions", "--session", "sess_1")
        self.assertEqual(sess_props["count"], 5)

        # Duplicate candidate IDs rejected
        code, _, err = self.run_cli(
            "graph",
            "candidates",
            "--json",
            json.dumps([{"id": "dup", "name": "A", "statement": "B"}, {"id": "dup", "name": "C", "statement": "D"}]),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("Repeated proposition id", err)

        # Duplicate local ID in merge rejected before disk write
        code, _, err = self.run_cli(
            "graph",
            "merge",
            "--source",
            "sess_dup",
            "--json",
            json.dumps(
                {
                    "propositions": [
                        {"id": "p1", "name": "One", "statement": "S1"},
                        {"id": "p1", "name": "Two", "statement": "S2"},
                    ],
                    "chains": [],
                }
            ),
            expect_ok=False,
        )
        self.assertNotEqual(code, 0)
        self.assertIn("duplicate local proposition id", err)

        # Unknown linkTo target emits explicit warning while safely creating a new node
        m_warn = self.run_json(
            "graph",
            "merge",
            "--source",
            "sess_warn",
            "--label",
            "Warn Check",
            "--json",
            json.dumps(
                {
                    "propositions": [{"id": "w1", "name": "Novel", "statement": "Standalone claim."}],
                    "chains": [],
                    "links": [{"id": "w1", "linkTo": "n_nonexistent"}],
                }
            ),
        )
        self.assertEqual(m_warn["nodesCreated"], 1)
        self.assertEqual(len(m_warn["warnings"]), 1)

    def test_order_independent_transitive_reduction_and_cycle_safe_simplify(self) -> None:
        # Earlier direct leap [A] => Y must STILL be simplified away once [A] => X and [X] => Y arrive later!
        lines = [
            {"id": "c1", "premises": ["n_a"], "conclusion": "n_y", "createdAt": "2026-01-01T00:00:00Z"},
            {"id": "c2", "premises": ["n_a"], "conclusion": "n_x", "createdAt": "2026-01-02T00:00:00Z"},
            {"id": "c3", "premises": ["n_x"], "conclusion": "n_y", "createdAt": "2026-01-02T00:00:00Z"},
        ]
        kept = ot.simplify_chains(lines)
        kept_ids = {c["id"] for c in kept}
        self.assertEqual(kept_ids, {"c2", "c3"})

        # Mutual cycle A <=> B with C => A must NOT poison ancestry or drop all chains for Y!
        cyclic_lines = [
            {"id": "k1", "premises": ["n_a"], "conclusion": "n_b", "createdAt": "2026-01-01T00:00:00Z"},
            {"id": "k2", "premises": ["n_b"], "conclusion": "n_a", "createdAt": "2026-01-01T00:00:00Z"},
            {"id": "k3", "premises": ["n_c"], "conclusion": "n_a", "createdAt": "2026-01-01T00:00:00Z"},
            {"id": "k4", "premises": ["n_a"], "conclusion": "n_y", "createdAt": "2026-01-01T00:00:00Z"},
            {"id": "k5", "premises": ["n_b"], "conclusion": "n_y", "createdAt": "2026-01-02T00:00:00Z"},
            {"id": "k6", "premises": ["n_c"], "conclusion": "n_y", "createdAt": "2026-01-01T00:00:00Z"},
        ]
        kept_cyc = ot.simplify_chains(cyclic_lines)
        y_chains = [c for c in kept_cyc if c["conclusion"] == "n_y"]
        # n_c => n_y is strictly dominated by n_a/n_b (which have C in ancestry), and exactly one of k4/k5 survives!
        self.assertEqual(len(y_chains), 1)
        self.assertEqual(y_chains[0]["id"], "k4")

    def test_multilingual_inflectional_russian_and_cjk_bm25(self) -> None:
        nodes = [
            {
                "id": "n_fd",
                "name": "Файловые дескрипторы",
                "statement": "Процесс работает с открытыми файлами через таблицу дескрипторов.",
                "aliases": [],
                "altNames": [],
                "provenance": [{"sourceId": "s1"}],
            },
            {
                "id": "n_cjk",
                "name": "能量守恒定律",
                "statement": "孤立系统的总能量保持不变。",
                "aliases": [],
                "altNames": [],
                "provenance": [{"sourceId": "s2"}],
            },
            {
                "id": "n_en",
                "name": "Conservation Law",
                "statement": "Energy conservation holds across isolated systems.",
                "aliases": [],
                "altNames": [],
                "provenance": [{"sourceId": "s3"}],
            },
        ]
        # Russian query where EVERY single noun/adjective is in a different grammatical case (0 exact word hits!)
        res_ru = ot.bm25_candidate_search(
            nodes,
            [{"id": "q_ru", "name": "Файловый дескриптор", "statement": "Процесса при открытом файле"}],
        )
        self.assertEqual(res_ru["matches"][0]["candidateIds"][0], "n_fd")

        # CJK Chinese substring query matches cleanly via CJK unigrams/bigrams
        res_cjk = ot.bm25_candidate_search(
            nodes,
            [{"id": "q_cjk", "name": "能量守恒", "statement": "总能量不变"}],
        )
        self.assertEqual(res_cjk["matches"][0]["candidateIds"][0], "n_cjk")

        # Suffix-only false positive check: "translation" should NOT match "conservation"
        res_suf = ot.bm25_candidate_search(
            nodes,
            [{"id": "q_suf", "name": "Translation", "statement": "Linear geometric translation."}],
        )
        self.assertEqual(res_suf["matches"][0]["candidateIds"], [])

    def test_corrupt_jsonl_warning_security_and_doctor(self) -> None:
        self.run_json("init")
        (self.data_dir / "graph" / "nodes.jsonl").write_text(
            '{"id":"n_1","name":"Valid","statement":"Valid claim.","aliases":[],"createdAt":"2026-01-01T00:00:00Z","provenance":[]}\n'
            "{BROKEN JSON LINE\n",
            encoding="utf-8",
        )
        (self.data_dir / "graph" / "chains.jsonl").write_text(
            '{"id":"arg_1","premises":["n_1"],"conclusion":"n_missing","createdAt":"2026-01-01T00:00:00Z","provenance":[]}\n',
            encoding="utf-8",
        )
        res = self.run_json("graph", "propositions")
        self.assertEqual(res["count"], 1)
        self.assertEqual(len(res["warnings"]), 1)
        self.assertIn("malformed JSON", res["warnings"][0])

        # Doctor detects corrupt line warning and orphaned chain reference
        doc = self.run_json("doctor")
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["graph"]["orphanedChainRefs"], 1)
        self.assertTrue(any("malformed JSON" in w for w in doc["warnings"]))
        self.assertTrue(any("missing node" in w for w in doc["warnings"]))

        # Path traversal rejection
        code, _, err = self.run_cli("session", "show", "../../etc/passwd", expect_ok=False)
        self.assertNotEqual(code, 0)
        self.assertIn("Invalid session_id", err)

        # Future format version rejection
        (self.data_dir / "graph" / "format.json").write_text('{"version": 99}', encoding="utf-8")
        code, _, err = self.run_cli("graph", "stats", expect_ok=False)
        self.assertNotEqual(code, 0)
        self.assertIn("Unsupported graph format version", err)


class TestSpacedReviewFSRS6(EngineTestBase):
    def test_proposition_level_fsrs6_cue_rotation_leeches_and_maintenance(self) -> None:
        t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
        added = self.run_json(
            "review",
            "add-cue",
            "--json",
            json.dumps(
                [
                    {
                        "propositionId": "n_prop1",
                        "name": "Bayes Rule",
                        "deck": "Probability",
                        "question": "How do you invert P(B|A) to get P(A|B)?",
                        "answer": "P(A|B) = P(B|A) P(A) / P(B)",
                    },
                    {
                        "propositionId": "n_prop1",
                        "deck": "Probability",
                        "question": "Why does a 99% accurate test still yield many false positives on a 0.1% rare disease?",
                        "answer": "Base rate P(A) is tiny, so false positives P(B|~A)P(~A) dominate the denominator P(B).",
                    },
                ]
            ),
        )
        self.assertEqual(added["addedCount"], 2)
        cue1 = added["added"][0]["cueId"]
        cue2 = added["added"][1]["cueId"]

        # Duplicate question emits a warning
        dup = self.run_json(
            "review",
            "add-cue",
            "--json",
            json.dumps(
                {
                    "propositionId": "n_prop1",
                    "deck": "Probability",
                    "question": "How do you invert P(B|A) to get P(A|B)?",
                    "answer": "Dup",
                }
            ),
        )
        self.assertEqual(len(dup["warnings"]), 1)
        # Clean up duplicate cue with remove-cue
        rm = self.run_json("review", "remove-cue", dup["added"][0]["cueId"])
        self.assertFalse(rm["targetPruned"])

        due0 = self.run_json("review", "due", "--now", ot.iso_now(t0))
        self.assertEqual(due0["counts"]["newAdmissible"], 1)
        self.assertEqual(due0["queue"][0]["answer"], "(hidden until recall attempt)")

        # Rate 'good' on new -> enters learning step (10 min) and pins cue1
        r1 = self.run_json("review", "rate", "n_prop1", "--cue", cue1, "--rating", "good", "--now", ot.iso_now(t0))
        self.assertEqual(r1["schedule"]["state"], "learning")

        # 5 minutes later: not yet ready
        due_5m = self.run_json("review", "due", "--now", ot.iso_now(t0 + timedelta(minutes=5)))
        self.assertEqual(len(due_5m["queue"]), 0)

        # 11 minutes later: learning ready, pinned to cue1!
        t1 = t0 + timedelta(minutes=11)
        due_11m = self.run_json("review", "due", "--now", ot.iso_now(t1))
        self.assertEqual(len(due_11m["queue"]), 1)
        self.assertEqual(due_11m["queue"][0]["cueId"], cue1)

        # Rate 'good' again -> graduates to review (multi-day interval)
        r2 = self.run_json("review", "rate", "n_prop1", "--cue", cue1, "--rating", "good", "--now", ot.iso_now(t1))
        self.assertEqual(r2["schedule"]["state"], "review")
        due_dt = ot.parse_iso(r2["schedule"]["due"])
        self.assertGreater(due_dt, t1 + timedelta(hours=20))

        # Review 1: unrated cue2 is selected!
        t2 = due_dt + timedelta(hours=1)
        due_next = self.run_json("review", "due", "--now", ot.iso_now(t2))
        self.assertEqual(due_next["queue"][0]["cueId"], cue2)
        r_rot1 = self.run_json("review", "rate", "n_prop1", "--cue", cue2, "--rating", "good", "--now", ot.iso_now(t2))

        # Review 2: both cues are 'good', so rotation picks older cue1!
        t3 = ot.parse_iso(r_rot1["schedule"]["due"]) + timedelta(hours=1)
        due_rot = self.run_json("review", "due", "--now", ot.iso_now(t3))
        self.assertEqual(due_rot["queue"][0]["cueId"], cue1)

        # Same-day 'good' on high stability NEVER shrinks stability (FSRS-6 invariant!)
        self.assertGreaterEqual(ot.fsrs6_short_term_stability(25.0, 3), 25.0)
        self.assertGreaterEqual(ot.fsrs6_short_term_stability(25.0, 4), 25.0)

        # Repeated lapses trigger leech detection (lapses >= 4)
        cur_t = t3
        last_rate = None
        for _ in range(4):
            r_again = self.run_json("review", "rate", "n_prop1", "--cue", cue1, "--rating", "again", "--now", ot.iso_now(cur_t))
            cur_t += timedelta(minutes=15)
            last_rate = r_again
            # Graduate back out of relearning to review so next again counts as a new lapse
            r_grad = self.run_json("review", "rate", "n_prop1", "--cue", cue1, "--rating", "good", "--now", ot.iso_now(cur_t))
            cur_t = ot.parse_iso(r_grad["schedule"]["due"]) + timedelta(hours=1)
        assert last_rate is not None
        self.assertEqual(last_rate["schedule"]["lapses"], 4)
        self.assertTrue(last_rate["isLeech"])
        self.assertIsNotNone(last_rate["leechNotice"])

        stats = self.run_json("review", "stats", "--deck", "Probability", "--now", ot.iso_now(cur_t))
        self.assertEqual(stats["leechCount"], 1)
        listed = self.run_json("review", "list", "--leeches")
        self.assertEqual(listed["count"], 1)

        # Cram mode lists all cues without schedule filtering
        cram = self.run_json("review", "due", "--cram", "--now", ot.iso_now(cur_t))
        self.assertEqual(cram["mode"], "cram")
        self.assertEqual(len(cram["queue"]), 2)


class TestBackwardCompatibilityV1(EngineTestBase):
    def test_existing_v1_russian_session_schema_loads_and_operates(self) -> None:
        # Exact schema shape of a pre-upgrade v1 teaching session with an open Russian check question
        self.run_json("init")
        v1_session = {
            "version": 1,
            "id": "sess_legacy001",
            "kind": "teach",
            "title": "Фундамент Linux: ядро, процессы, дескрипторы и VFS",
            "discipline": "Linux / Operating Systems",
            "mechanic": "free",
            "phase": "teach",
            "status": "active",
            "createdAt": "2026-12-09T18:26:14Z",
            "updatedAt": "2026-12-10T11:05:45Z",
            "probeAssessment": {
                "goal": "Выводить поведение Linux из модели ядра.",
                "strands": [{"strand": "CPU/syscall", "assessment": "Floor: userspace; Ceiling: Ring 0/3"}],
                "summary": "Стартуем с аппаратных режимов CPU.",
                "concludedAt": "2026-12-09T18:43:04Z",
            },
            "plan": {
                "version": 1,
                "nodes": [
                    {"id": "cpu-rings-syscalls", "title": "Режимы CPU и syscall"},
                    {"id": "virtual-memory-isolation", "title": "Виртуальная память и MMU"},
                ],
                "edges": [{"from": "cpu-rings-syscalls", "to": "virtual-memory-isolation"}],
                "layers": [["cpu-rings-syscalls"], ["virtual-memory-isolation"]],
                "mermaid": "graph TD\n  cpu-rings-syscalls[Режимы CPU и syscall] --> virtual-memory-isolation[Виртуальная память и MMU]",
                "updatedAt": "2026-12-09T18:43:04Z",
            },
            "steps": [
                {
                    "id": "q_old1",
                    "phase": "teach",
                    "role": "check",
                    "format": "free",
                    "node_id": "cpu-rings-syscalls",
                    "question": "Вопрос 1",
                    "options": None,
                    "correctAnswer": "Ответ 1",
                    "displayCorrectLetter": None,
                    "explanation": "Объяснение 1",
                    "status": "answered",
                    "posedAt": "2026-12-10T10:15:15Z",
                    "response": {
                        "answer": "Ответ ученика",
                        "dismissed": False,
                        "dontKnow": False,
                        "confidence": None,
                        "thinking": "",
                        "readingThinking": "",
                        "mechanicalCorrect": None,
                        "verdict": "correct",
                        "diagnosis": "Освоено",
                    },
                    "answeredAt": "2026-12-10T10:50:59Z",
                },
                {
                    "id": "q_open2",
                    "phase": "teach",
                    "role": "check",
                    "format": "free",
                    "node_id": "virtual-memory-isolation",
                    "question": "Может ли процесс A прочитать кадр #305 процесса B?",
                    "options": None,
                    "correctAnswer": "Нет, MMU транслирует только по таблице страниц A.",
                    "displayCorrectLetter": None,
                    "explanation": "Изоляция через MMU и Ring 0.",
                    "status": "open",
                    "posedAt": "2026-12-10T11:05:45Z",
                    "response": None,
                },
            ],
            "teacherNotes": [],
            "uncertainties": [],
            "practice": None,
        }
        (self.data_dir / "sessions" / "sess_legacy001.json").write_text(
            json.dumps(v1_session, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # Doctor passes cleanly
        doc = self.run_json("doctor")
        self.assertTrue(doc["ok"])
        self.assertEqual(len(doc["sessions"]["openItems"]), 1)

        # Compact show & resume hide committed answer of open question
        compact = self.run_json("session", "show", "sess_legacy001", "--compact")
        self.assertEqual(compact["planStatuses"]["current"], "virtual-memory-isolation")
        self.assertEqual(compact["planStatuses"]["visited"], ["cpu-rings-syscalls"])
        self.assertNotIn("correctAnswer", compact["openQuestion"])

        _, txt, _ = self.run_cli("--format", "text", "session", "resume", "sess_legacy001")
        self.assertIn("OPEN QUESTION [q_open2", txt)
        self.assertNotIn("Нет, MMU транслирует", txt)

        # Can answer open question and extract context seamlessly
        ans = self.run_json(
            "session", "answer", "sess_legacy001", "--json",
            json.dumps({"answer": "Нет, у A нет записи на #305 в page table", "confidence": 85, "verdict": "correct"}),
        )
        self.assertEqual(ans["verdict"], "correct")
        self.assertEqual(ans["calibrationSignal"], "well-calibrated-hit")
        ext = self.run_json("session", "extract-context", "sess_legacy001")
        self.assertEqual(len(ext["verifiedSteps"]), 2)


class TestEvidenceBasedPedagogyUpgrades(EngineTestBase):
    def test_metacognitive_calibration_hypercorrection_and_summary(self) -> None:
        sid = self.run_json("session", "new", "--kind", "teach", "--title", "Calibration Test")["sessionId"]

        # 1. High-confidence error -> hypercorrection-window + advisory
        self.run_json(
            "session", "pose", sid, "--json",
            json.dumps({"format": "free", "question": "Q1", "correctAnswer": "A1"}),
        )
        a1 = self.run_json(
            "session", "answer", sid, "--json",
            json.dumps({"answer": "Wrong model", "confidence": 90, "verdict": "incorrect"}),
        )
        self.assertEqual(a1["calibrationSignal"], "hypercorrection-window")
        self.assertIsNotNone(a1["calibrationAdvisory"])
        self.assertIn("hypercorrection", a1["calibrationAdvisory"].lower())

        # 2. Low-confidence correct -> underconfident-hit + advisory
        self.run_json(
            "session", "pose", sid, "--json",
            json.dumps({"format": "free", "question": "Q2", "correctAnswer": "A2"}),
        )
        a2 = self.run_json(
            "session", "answer", sid, "--json",
            json.dumps({"answer": "Right guess", "confidence": 45, "verdict": "correct"}),
        )
        self.assertEqual(a2["calibrationSignal"], "underconfident-hit")
        self.assertIsNotNone(a2["calibrationAdvisory"])

        # 3. MC confidence <= chance (1/3 = 33.3%) -> chance-level-guess
        p3 = self.run_json(
            "session", "pose", sid, "--json",
            json.dumps({
                "format": "mc",
                "question": "Q3",
                "options": [
                    {"value": "a", "label": "Opt A"},
                    {"value": "b", "label": "Opt B"},
                    {"value": "c", "label": "Opt C"},
                ],
                "explanation": "A holds.",
                "correctAnswer": "a",
            }),
        )
        letter_a = next(o["letter"] for o in p3["options"] if o["label"] == "Opt A")
        a3 = self.run_json(
            "session", "answer", sid, "--json",
            json.dumps({"answer": letter_a, "confidence": 30}),
        )
        self.assertEqual(a3["verdict"], "correct")
        self.assertEqual(a3["calibrationSignal"], "chance-level-guess")
        self.assertIsNotNone(a3["calibrationAdvisory"])

        # 4. Well-calibrated high-confidence hit
        self.run_json(
            "session", "pose", sid, "--json",
            json.dumps({"format": "free", "question": "Q4", "correctAnswer": "A4"}),
        )
        a4 = self.run_json(
            "session", "answer", sid, "--json",
            json.dumps({"answer": "Solid", "confidence": 85, "verdict": "correct"}),
        )
        self.assertEqual(a4["calibrationSignal"], "well-calibrated-hit")
        self.assertIsNone(a4["calibrationAdvisory"])

        compact = self.run_json("session", "show", sid, "--compact")
        self.assertEqual(compact["calibration"]["ratedSteps"], 4)
        self.assertEqual(compact["calibration"]["hypercorrectionErrors"], 1)
        self.assertEqual(compact["calibration"]["underconfidentHits"], 1)
        self.assertEqual(compact["calibration"]["chanceGuesses"], 1)
        self.assertEqual(compact["calibration"]["wellCalibratedHits"], 1)

        _, txt, _ = self.run_cli("--format", "text", "session", "show", sid, "--compact")
        self.assertIn("Calibration (4 rated):", txt)

    def test_fluency_illusion_guard_unverified_visited_and_ancestor_advancement(self) -> None:
        sid = self.run_json("session", "new", "--kind", "teach", "--title", "DAG Integrity")["sessionId"]
        self.run_json("session", "probe-done", sid, "--json", json.dumps({"strands": [{"strand": "s", "assessment": "a"}]}))
        self.run_json(
            "session", "plan", sid, "--mermaid",
            "graph TD\n  root-a[Root A] --> child-c[Child C]\n  root-b[Root B] --> child-c",
        )

        # Marking passive delivery beat `solid` without observed learner evidence triggers Fluency-illusion advisory
        t_fluency = self.run_json(
            "session", "teach", sid,
            "--node", "root-a",
            "--method", "exposition",
            "--summary", "Explained Root A cleanly.",
            "--mastery", "solid",
        )
        self.assertIsNotNone(t_fluency["advisory"])
        self.assertIn("Fluency-illusion advisory", t_fluency["advisory"])

        # Pure delivery beat on root-b -> exposure-only
        self.run_json(
            "session", "teach", sid,
            "--node", "root-b",
            "--method", "visual-model",
            "--summary", "Diagram of Root B.",
        )

        # Fail check on root-a
        self.run_json(
            "session", "pose", sid, "--json",
            json.dumps({"role": "check", "nodeId": "root-a", "format": "free", "question": "Check A", "correctAnswer": "Ans A"}),
        )
        self.run_json("session", "answer", sid, "--json", json.dumps({"answer": "wrong", "verdict": "incorrect"}))

        # Sidestep via dialogue on sibling root-b (prev_node becomes root-b, NOT root-a)
        self.run_json(
            "session", "teach", sid,
            "--node", "root-b",
            "--method", "dialogue",
            "--summary", "Answered side question on Root B.",
        )

        # Now jumping to child-c MUST still fire ancestor-aware Advancement advisory for unresolved `root-a`!
        t_child = self.run_json(
            "session", "teach", sid,
            "--node", "child-c",
            "--method", "exposition",
            "--summary", "Start Child C.",
        )
        self.assertIsNotNone(t_child["advisory"])
        self.assertIn("prerequisite `root-a`", t_child["advisory"])

        # Check compact view exposes verification states & needsRepairNodes
        compact = self.run_json("session", "show", sid, "--compact")
        self.assertEqual(compact["nodeStats"]["root-a"]["verificationState"], "needs-repair")
        self.assertEqual(compact["nodeStats"]["root-b"]["verificationState"], "developing")
        self.assertEqual(compact["nodeStats"]["child-c"]["verificationState"], "exposure-only")
        self.assertIn("root-a", compact["needsRepairNodes"])

        # Repair root-a cleanly with a check -> moves to verified; moving to child-c now clears advisory; child-c visited exposure-only!
        self.run_json(
            "session", "pose", sid, "--json",
            json.dumps({"role": "check", "nodeId": "root-a", "format": "free", "question": "Fresh A", "correctAnswer": "Ans A"}),
        )
        self.run_json("session", "answer", sid, "--json", json.dumps({"answer": "right", "verdict": "correct"}))
        compact2 = self.run_json("session", "show", sid, "--compact")
        self.assertEqual(compact2["nodeStats"]["root-a"]["verificationState"], "verified")
        self.assertIn("child-c", compact2["unverifiedVisited"])

        t_child_ok = self.run_json(
            "session", "teach", sid,
            "--node", "child-c",
            "--method", "co-practice",
            "--summary", "Worked through Child C together.",
            "--mastery", "solid",
        )
        self.assertIsNone(t_child_ok["advisory"])

    def test_spaced_return_warm_reactivation_on_resume(self) -> None:
        sid = self.run_json("session", "new", "--kind", "teach", "--title", "Spaced Return")["sessionId"]
        self.run_json("session", "probe-done", sid, "--json", json.dumps({"strands": [{"strand": "s", "assessment": "a"}]}))
        self.run_json("session", "plan", sid, "--mermaid", "graph TD\n  node-1[Core Idea] --> node-2[Next Idea]")
        self.run_json(
            "session", "teach", sid,
            "--node", "node-1",
            "--method", "worked-example",
            "--summary", "Walked through Core Idea.",
        )
        self.run_json("session", "close", sid, "--pause")

        # Immediate resume (< 4h) -> no warm reactivation nudge
        res_fast = self.run_json("session", "resume", sid)
        self.assertIsNone(res_fast["warmReactivation"])

        # Simulate 18 hours passing since last activity
        self.run_json("session", "close", sid, "--pause")
        spath = self.data_dir / "sessions" / f"{sid}.json"
        raw = json.loads(spath.read_text(encoding="utf-8"))
        raw["updatedAt"] = ot.iso_now(ot.utc_now() - timedelta(hours=18))
        spath.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")

        res_spaced = self.run_json("session", "resume", sid)
        self.assertIsNotNone(res_spaced["warmReactivation"])
        self.assertTrue(res_spaced["warmReactivation"]["recommended"])
        self.assertGreaterEqual(res_spaced["elapsedHours"], 17.5)
        self.assertEqual(res_spaced["warmReactivation"]["focusNodeId"], "node-1")

        # Also check text output surfaces warm reactivation cleanly
        raw = json.loads(spath.read_text(encoding="utf-8"))
        raw["updatedAt"] = ot.iso_now(ot.utc_now() - timedelta(hours=24))
        spath.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
        _, res_txt, _ = self.run_cli("--format", "text", "session", "resume", sid)
        self.assertIn("Warm reactivation:", res_txt)

    def test_practice_challenge_zone_structural_repair_and_confusable_siblings(self) -> None:
        m = self.run_json(
            "graph", "merge", "--source", "sess_sib", "--label", "Siblings",
            "--json", json.dumps({
                "propositions": [
                    {"id": "p1", "name": "Hard Link", "statement": "A hard link shares the same inode."},
                    {"id": "p2", "name": "Symlink", "statement": "A symlink stores a path string in its own inode."},
                    {"id": "p3", "name": "Unlink Semantics", "statement": "Unlink removes a dentry; hard links survive while symlinks dangle."},
                ],
                "chains": [{"premises": ["p1", "p2"], "conclusion": "p3"}],
            }),
        )
        n1, n2 = m["idMap"]["p1"], m["idMap"]["p2"]

        # `graph inspect` surfaces co-premise neighbor as relatedSibling
        insp = self.run_json("graph", "inspect", n1)
        sib_ids = [s["id"] for s in insp["relatedSiblings"]]
        self.assertIn(n2, sib_ids)

        sid = self.run_json(
            "session", "new", "--kind", "practice", "--title", "Links", "--targets", f"{n1},{n2}"
        )["sessionId"]

        st0 = self.run_json("practice", "status", sid)
        self.assertEqual(st0["difficultyZone"], "calibrating")
        self.assertTrue(len(st0["recommendedNext"].get("confusableCandidates", [])) >= 1)

        # 4 consecutive clean solves -> difficultyZone == "too-easy" (100% > 85% target)
        for i in range(4):
            tgt = n1 if i % 2 == 0 else n2
            self.run_json(
                "practice", "pose", sid, "--json",
                json.dumps({"mode": "recall", "targets": [tgt], "statement": f"P{i}", "modelSolution": f"S{i}"}),
            )
            c = self.run_json(
                "practice", "conclude", sid, "--json",
                json.dumps({"outcome": "solved", "verdict": "Clean."}),
            )
        self.assertEqual(c["difficultyZone"], "too-easy")
        self.assertIsNotNone(c["zoneGuidance"])

        # Structural miss -> emits repairAdvisory and sets target difficultyGuidance to repair-foundation
        self.run_json(
            "practice", "pose", sid, "--json",
            json.dumps({"mode": "discrimination", "targets": [n1], "statement": "Hard vs Sym", "modelSolution": "Sol"}),
        )
        c_str = self.run_json(
            "practice", "conclude", sid, "--json",
            json.dumps({"outcome": "surrendered", "verdict": "Missing inode model.", "missClass": "structural", "retest": True}),
        )
        self.assertIsNotNone(c_str["repairAdvisory"])
        st_mid = self.run_json("practice", "status", sid)
        self.assertEqual(st_mid["targetEvidence"][n1]["difficultyGuidance"], "repair-foundation")

        # 2 more surrenders -> trailing window has 3 struggles -> difficultyZone == "too-hard"
        for i in range(2):
            self.run_json(
                "practice", "pose", sid, "--json",
                json.dumps({"mode": "recall", "targets": [n2], "statement": f"Hard {i}", "modelSolution": "Sol"}),
            )
            c_hard = self.run_json(
                "practice", "conclude", sid, "--json",
                json.dumps({"outcome": "surrendered", "verdict": "Stuck.", "missClass": "cue", "retest": True}),
            )
        self.assertEqual(c_hard["difficultyZone"], "too-hard")
        self.assertIsNotNone(c_hard["zoneGuidance"])

    def test_review_retrievability_and_doctor_due_count(self) -> None:
        t0 = datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc)
        added = self.run_json(
            "review", "add-cue", "--json",
            json.dumps({"propositionId": "n_r1", "name": "Test Prop", "question": "Q?", "answer": "A."}),
        )
        cid = added["added"][0]["cueId"]
        # Graduate immediately with 'easy' -> review state due in several days
        r1 = self.run_json("review", "rate", "n_r1", "--cue", cid, "--rating", "easy", "--now", ot.iso_now(t0))
        due_dt = ot.parse_iso(r1["schedule"]["due"])

        # Query due slightly past due date -> retrievability is computed (around 0.85-0.91)
        due_res = self.run_json("review", "due", "--now", ot.iso_now(due_dt + timedelta(hours=2)))
        self.assertEqual(len(due_res["queue"]), 1)
        ret = due_res["queue"][0]["retrievability"]
        self.assertIsNotNone(ret)
        self.assertGreater(ret, 0.5)
        self.assertLess(ret, 1.0)

        # Since t0 is in Jan 2026 (past relative to current wall clock), doctor reports dueNow == 1
        doc = self.run_json("doctor")
        self.assertEqual(doc["review"]["dueNow"], 1)
        _, doc_txt, _ = self.run_cli("--format", "text", "doctor")
        self.assertIn("1 due now", doc_txt)


if __name__ == "__main__":
    unittest.main()
