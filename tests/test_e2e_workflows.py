"""End-to-end cross-discipline workflow tests (History, Medicine, Linux/Russian full arc)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE_PATH = ROOT / "skills" / "opentutor" / "scripts" / "opentutor.py"


class TestCrossDisciplineWorkflows(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def cli(self, *args: str) -> dict:
        proc = subprocess.run(
            [sys.executable, "-B", str(ENGINE_PATH), "--data-dir", str(self.data_dir), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Failed {args}: {proc.stderr}")
        return json.loads(proc.stdout)

    def cli_text(self, *args: str) -> str:
        proc = subprocess.run(
            [sys.executable, "-B", str(ENGINE_PATH), "--data-dir", str(self.data_dir), "--format", "text", *args],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Failed text {args}: {proc.stderr}")
        return proc.stdout

    def test_humanities_history_full_teaching_and_extraction_arc(self) -> None:
        # 1. Start History session (French Revolution fiscal crisis)
        s = self.cli(
            "session", "new", "--kind", "teach", "--title", "Fiscal Collapse of the Ancien Régime", "--discipline", "history"
        )
        sid = s["sessionId"]

        # 2. Probe baseline
        self.cli(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps(
                {
                    "format": "free",
                    "question": "Why couldn't Louis XVI simply raise land taxes on the nobility to pay war debts?",
                    "correctAnswer": "Nobles held traditional tax exemptions enforced by provincial parlements that had to register royal edicts.",
                }
            ),
        )
        self.cli(
            "session",
            "answer",
            sid,
            "--json",
            json.dumps(
                {
                    "answer": "Because nobles refused to pay taxes.",
                    "thinking": "Not sure what mechanism let them block the king.",
                    "confidence": 55,
                    "verdict": "partial",
                    "diagnosis": "Knows exemption existed; lacks institutional veto mechanism (parlements).",
                }
            ),
        )
        self.cli(
            "session",
            "probe-done",
            sid,
            "--json",
            json.dumps(
                {
                    "goal": "Understand why war debt forced summoning the Estates-General in 1789",
                    "strands": [
                        {
                            "strand": "Fiscal institutions",
                            "assessment": "Floor: nobles were exempt; Ceiling: parlement registration veto & credit collapse.",
                        }
                    ],
                }
            ),
        )

        # 3. Minimal DAG plan
        plan = self.cli(
            "session",
            "plan",
            sid,
            "--mermaid",
            """graph TD
              tax-exemptions[Privileged orders exempt from taille] --> parlement-veto[Parlements block new universal land taxes]
              war-debt[Seven Years & American war borrowing] --> credit-crunch[Debt service consumes half of royal revenue]
              parlement-veto --> estates-general[Crown forced to summon Estates-General]
              credit-crunch --> estates-general
            """,
        )
        self.assertEqual(len(plan["nodeIds"]), 5)
        self.assertIn("★", plan["ascii"])

        # 4. Predict -> Teach -> Check on parlement-veto -> estates-general
        self.cli(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps(
                {
                    "role": "predict",
                    "nodeId": "parlement-veto",
                    "format": "free",
                    "question": "If the Crown proposes a universal land tax, which institution has leverage to block it?",
                    "correctAnswer": "The parlements (sovereign law courts) could refuse to register royal edicts.",
                }
            ),
        )
        self.cli(
            "session",
            "answer",
            sid,
            "--json",
            json.dumps({"dontKnow": True, "thinking": "No idea who had legal leverage."}),
        )
        note1 = self.cli(
            "session",
            "note",
            sid,
            "--text",
            "Parlements were noble-dominated sovereign courts whose registration was required to give royal fiscal edicts legal force.",
        )
        self.cli(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps(
                {
                    "role": "check",
                    "nodeId": "estates-general",
                    "format": "free",
                    "question": "If lenders refuse new loans without a registered tax base, why does the Assembly of Notables fail to solve the impasse?",
                    "correctAnswer": "The Notables refused to approve universal taxation without the consent of the Estates-General.",
                }
            ),
        )
        self.cli(
            "session",
            "answer",
            sid,
            "--json",
            json.dumps(
                {
                    "answer": "They argued only the Estates-General had authority to consent to new universal taxes.",
                    "confidence": 90,
                    "verdict": "correct",
                }
            ),
        )
        self.cli("session", "close", sid)

        # 5. Extract causal chains + bare chronological fact (no false chain!) into knowledge graph
        m = self.cli(
            "graph",
            "merge",
            "--source",
            sid,
            "--label",
            "Fiscal Collapse of the Ancien Régime",
            "--json",
            json.dumps(
                {
                    "propositions": [
                        {
                            "id": "p1",
                            "name": "Parlement Registration Veto",
                            "statement": "French parlements could block new royal taxes by refusing to register fiscal edicts.",
                            "messageId": note1["messageId"],
                        },
                        {
                            "id": "p2",
                            "name": "Royal Credit Crisis",
                            "statement": "Unsustainable war debt service made creditors refuse new loans without broadened tax revenue.",
                        },
                        {
                            "id": "p3",
                            "name": "Summoning the Estates-General",
                            "statement": "Because parlements blocked unilateral tax reform while credit collapsed, the Crown had to summon the Estates-General.",
                        },
                        {
                            "id": "p4",
                            "name": "Storming of the Bastille Date",
                            "statement": "Parisians stormed the Bastille on 14 July 1789.",
                        },
                    ],
                    "chains": [{"premises": ["p1", "p2"], "conclusion": "p3"}],
                }
            ),
        )
        self.assertEqual(m["nodesCreated"], 4)
        self.assertEqual(m["chainsAdded"], 1)

        # Verify digest works for incremental continuation
        dig = self.cli("graph", "digest", sid)
        self.assertIn("Parlement Registration Veto", dig["digest"])
        self.assertIn("⇒ Summoning the Estates-General", dig["digest"])

    def test_unicode_multilingual_medicine_and_languages_graph_and_practice(self) -> None:
        m = self.cli(
            "graph",
            "merge",
            "--file-source",
            "notes/physiology_ru.md",
            "--label",
            "Физиология почек",
            "--json",
            json.dumps(
                {
                    "propositions": [
                        {
                            "id": "p1",
                            "name": "Закон Старлинга в клубочке",
                            "statement": "Скорость клубочковой фильтрации определяется балансом гидростатического и онкотического давлений.",
                            "aliases": ["СКФ зависит от давления фильтрации"],
                        },
                        {
                            "id": "p2",
                            "name": "Спазм приносящей артериолы",
                            "statement": "Сужение приносящей артериолы снижает капиллярное гидростатическое давление в клубочке.",
                        },
                        {
                            "id": "p3",
                            "name": "Падение СКФ при спазме афферента",
                            "statement": "Спазм приносящей артериолы уменьшает скорость клубочковой фильтрации.",
                        },
                    ],
                    "chains": [{"premises": ["p1", "p2"], "conclusion": "p3"}],
                }
            ),
        )
        self.assertEqual(m["nodesCreated"], 3)

        # BM25 candidate search in Russian works cleanly!
        cands = self.cli(
            "graph",
            "candidates",
            "--json",
            json.dumps(
                {
                    "propositions": [
                        {
                            "id": "q1",
                            "name": "Влияние афферентной артериолы",
                            "statement": "Сужение приносящей артериолы понижает давление в капиллярах клубочка.",
                        }
                    ]
                }
            ),
        )
        self.assertEqual(cands["matches"][0]["candidateIds"][0], m["idMap"]["p2"])

        # Wildcard search in Russian
        found = self.cli("graph", "find", "*Старлинг*")
        self.assertEqual(found["count"], 1)

        # Practice session with discrimination + reverse modifier
        ps = self.cli(
            "session",
            "new",
            "--kind",
            "practice",
            "--title",
            "Гемодинамика нефрона",
            "--discipline",
            "medicine",
            "--targets",
            f"{m['idMap']['p2']},{m['idMap']['p3']}",
        )
        self.cli(
            "practice",
            "pose",
            ps["sessionId"],
            "--json",
            json.dumps(
                {
                    "mode": "discrimination",
                    "modifier": "reverse",
                    "targets": [m["idMap"]["p2"], m["idMap"]["p3"]],
                    "statement": "У пациента после приёма НПВС упала СКФ при снижении давления в клубочковых капиллярах. Какая артериола сузилась и почему?",
                    "modelSolution": "Сузилась приносящая (афферентная) артериола из-за блокады простагландинов, что снизило гидростатическое давление и СКФ.",
                }
            ),
        )
        conc = self.cli(
            "practice",
            "conclude",
            ps["sessionId"],
            "--json",
            json.dumps(
                {
                    "outcome": "solved",
                    "verdict": "Верно различена афферентная и эфферентная регуляция.",
                    "rung": None,
                    "missClass": None,
                    "retest": False,
                }
            ),
        )
        self.assertEqual(conc["outcome"], "solved")

    def test_full_russian_teach_pause_resume_extract_practice_review_doctor(self) -> None:
        # 1. Start Russian Linux session -> probe -> plan -> teach -> pause -> resume -> finish
        s = self.cli(
            "session", "new", "--kind", "teach", "--title", "Ядро Linux и VFS", "--discipline", "Linux"
        )
        sid = s["sessionId"]
        self.cli("session", "probe-done", sid, "--json", json.dumps({"goal": "Понять VFS и inode", "strands": [{"strand": "VFS", "assessment": "Ceiling: inode vs dentry"}]}))
        self.cli(
            "session", "plan", sid, "--mermaid",
            'graph TD\n  inode-rule["Имя (dentry) --> inode"] --> open-file[Открытый дескриптор держит inode]',
        )
        self.cli(
            "session", "pose", sid, "--json",
            json.dumps({
                "role": "check",
                "nodeId": "inode-rule",
                "format": "free",
                "taught": "В Linux файл — это структура inode, а имя в каталоге (dentry) — лишь ссылка на inode.",
                "question": "Что удаляет команда rm на уровне VFS?",
                "correctAnswer": "rm вызывает unlink, удаляя dentry и уменьшая link count у inode.",
                "explanation": "Имя файла отделено от самого inode.",
            }),
        )
        # Pause while question is open, then resume in text format
        self.cli("session", "close", sid, "--pause")
        resume_txt = self.cli_text("session", "resume", sid)
        self.assertIn("OPEN QUESTION", resume_txt)
        self.cli(
            "session", "answer", sid, "--json",
            json.dumps({"answer": "Удаляет dentry и снижает счётчик ссылок", "confidence": 85, "verdict": "correct"}),
        )
        self.cli("session", "close", sid)

        # 2. Extract context from disk (as if in a brand-new conversation) & merge into KG
        ext_txt = self.cli_text("session", "extract-context", sid)
        self.assertIn("структура inode", ext_txt)
        m1 = self.cli(
            "graph", "merge", "--source", sid, "--label", "Ядро Linux и VFS", "--json",
            json.dumps({
                "propositions": [
                    {"id": "p1", "name": "Разделение dentry и inode", "statement": "Имя файла в каталоге (dentry) является ссылкой на структуру inode, хранящую метаданные и блоки."},
                    {"id": "p2", "name": "Удержание inode дескриптором", "statement": "Пока открыт файловый дескриптор, ядро удерживает inode и блоки на диске даже после unlink."},
                ],
                "chains": [{"premises": ["p1"], "conclusion": "p2"}],
            }),
        )
        n1, n2 = m1["idMap"]["p1"], m1["idMap"]["p2"]

        # 3. Inspect neighborhood, create review cue, run review, run practice, run doctor
        insp_txt = self.cli_text("graph", "inspect", n1)
        self.assertIn("Разделение dentry и inode", insp_txt)
        self.assertIn("Удержание inode дескриптором", insp_txt)

        t0 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        added = self.cli(
            "review", "add-cue", "--json",
            json.dumps({"propositionId": n2, "question": "Почему df не освобождает место после rm открытого лога?", "answer": "Открытый дескриптор удерживает inode и блоки данных в ядре."}),
        )
        self.cli("review", "rate", n2, "--cue", added["added"][0]["cueId"], "--rating", "easy", "--now", t0.strftime("%Y-%m-%dT%H:%M:%SZ"))
        stats_txt = self.cli_text("review", "stats", "--now", (t0 + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.assertIn("Review Stats: 1 target(s)", stats_txt)

        # Doctor validates entire data store cleanly
        doc_txt = self.cli_text("doctor")
        self.assertIn("HEALTHY", doc_txt)

    def test_multimodal_adaptive_teaching_to_graph_and_practice_arc(self) -> None:
        # Full non-Q-A-E teaching arc: fast-track calibration -> exposition + visual model ->
        # worked example -> demonstration -> co-practice -> inquiry -> capstone synthesis -> KG -> practice
        s = self.cli(
            "session", "new", "--kind", "teach", "--title", "Конкурентность и Deadlock в Go", "--discipline", "CS"
        )
        sid = s["sessionId"]
        self.cli(
            "session",
            "probe-done",
            sid,
            "--json",
            json.dumps(
                {
                    "goal": "Уметь распознавать и предотвращать взаимные блокировки через инвариант порядка захватов",
                    "strands": [{"strand": "Mutex & Goroutines", "assessment": "Знает синтаксис go и sync.Mutex, не знает условий Coffman"}],
                    "learnerProfile": "Средний опыт в Go; предпочитает наглядные трассировки, живые примеры и совместный разбор.",
                    "summary": "Начинаем с живой демонстрации зависания, затем формализуем 4 условия и порядок блокировок.",
                }
            ),
        )
        self.cli(
            "session",
            "plan",
            sid,
            "--mermaid",
            """graph TD
              blocking-wait[Блокирующее ожидание мьютекса] --> coffman-cycle[Цикл ожидания двух ресурсов]
              coffman-cycle --> lock-ordering[Инвариант строгого порядка захвата]
            """,
        )

        # Teach naturally across varied modalities without forcing a quiz on every turn
        self.cli(
            "session", "teach", sid,
            "--node", "blocking-wait",
            "--method", "demonstration",
            "--summary", "Две горутины захватывают A->B и B->A; пошаговая трассировка показывает вечное ожидание.",
        )
        self.cli(
            "session", "teach", sid,
            "--node", "coffman-cycle",
            "--method", "exposition",
            "--summary", "Взаимная блокировка возможна только при одновременном выполнении четырёх условий Коффмана.",
        )
        self.cli(
            "session", "teach", sid,
            "--node", "coffman-cycle",
            "--method", "visual-model",
            "--summary", "Граф ожидания ресурсов (wait-for graph): deadlock эквивалентен ориентированному циклу.",
        )
        self.cli(
            "session", "teach", sid,
            "--node", "lock-ordering",
            "--method", "worked-example",
            "--summary", "Разобран перевод средств между счетами с сортировкой блокировок по accountID.",
        )
        self.cli(
            "session", "teach", sid,
            "--node", "lock-ordering",
            "--method", "co-practice",
            "--summary", "Совместно починили гонку и потенциальный deadlock в кэше с двумя шардами.",
            "--evidence", "Ученик сам предложил фиксированный порядок по индексу шарда.",
            "--mastery", "solid",
        )

        # Strategic capstone synthesis verification
        self.cli(
            "session",
            "pose",
            sid,
            "--json",
            json.dumps(
                {
                    "role": "synthesis",
                    "checkType": "diagnosis",
                    "nodeId": "lock-ordering",
                    "format": "free",
                    "question": "В сервисе 3 сервиса захватывают блокировки в порядке (A,B), (B,C) и (C,A). Какое условие Коффмана выполняется и как устранить риск минимальной правкой?",
                    "correctAnswer": "Выполняется круговое ожидание (цикл A->B->C->A); достаточно поменять третий порядок на (A,C), задав строгий глобальный порядок.",
                    "explanation": "Строгий частичный порядок ресурсов делает невозможным цикл в графе ожидания.",
                }
            ),
        )
        self.cli(
            "session",
            "answer",
            sid,
            "--json",
            json.dumps(
                {
                    "answer": "Цикл A->B->C->A; меняем третий на A, потом C, чтобы разрушить круговое ожидание.",
                    "confidence": 90,
                    "verdict": "correct",
                    "diagnosis": "Уверенно выводит отсутствие цикла из строгого порядка захвата.",
                }
            ),
        )
        self.cli("session", "close", sid)

        # Extract context captures all multi-modal beats + synthesis check
        ext = self.cli("session", "extract-context", sid)
        self.assertEqual(len(ext["verifiedSteps"]), 6)
        methods = [st.get("method") for st in ext["verifiedSteps"] if st["role"] == "teach"]
        self.assertEqual(methods, ["demonstration", "exposition", "visual-model", "worked-example", "co-practice"])

        # Merge into KG and verify healthy store
        m = self.cli(
            "graph", "merge", "--source", sid, "--label", "Конкурентность и Deadlock в Go", "--json",
            json.dumps(
                {
                    "propositions": [
                        {"id": "p1", "name": "Цикл в графе ожидания", "statement": "Взаимная блокировка требует наличия ориентированного цикла в графе ожидания ресурсов."},
                        {"id": "p2", "name": "Строгий порядок захвата блокировок", "statement": "Захват всех ресурсов в едином строгом глобальном порядке исключает образование цикла ожидания."},
                    ],
                    "chains": [{"premises": ["p1"], "conclusion": "p2"}],
                }
            ),
        )
        self.assertEqual(m["nodesCreated"], 2)
        self.assertIn("HEALTHY", self.cli_text("doctor"))


if __name__ == "__main__":
    unittest.main()
