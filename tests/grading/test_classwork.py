"""Synthetic whole-class flow: automatic key, draft, finalise, overview and export."""
import contextlib
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import unittest

from pypdf import PdfReader

from grading.__main__ import main
from grading.common import read_json, write_json
from grading.review_store import current_approval, load_review
from grading.workflow import review_context, select_rubric
from tests.grading.demo import create_demo
from tests.grading.test_workflow import demo_feedback


def cli(workspace, *args):
    out, err = StringIO(), StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = main(["--workspace", str(workspace), *args])
    return status, out.getvalue().strip(), err.getvalue().strip()


class ClassworkTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name) / "demo"
        create_demo(self.workspace)
        status, out, err = cli(self.workspace, "intake")
        self.assertEqual(status, 0, err)
        self.submission = out.split("\t")[1]
        self.drafts = Path(temp.name) / "drafts"
        folder = self.drafts / self.submission
        folder.mkdir(parents=True)
        write_json(folder / "marks.json", read_json(self.workspace / "intake/demo-marks.json"))
        write_json(folder / "feedback.json", demo_feedback())

    def ok(self, *args):
        status, out, err = cli(self.workspace, *args)
        self.assertEqual(status, 0, err)
        return out

    def test_automatic_key_and_class_flow(self):
        row = read_json(self.workspace / "intake/inventory.json")["results"][0]
        self.assertEqual(select_rubric(self.workspace, row), "demo.yaml")
        drafted = self.ok("draft-class", "--class", "demo-class", "--drafts", str(self.drafts))
        self.assertIn("concept en voorvertoning klaar · blanco = 0", drafted)
        self.assertNotIn("punten open", drafted)
        self.assertIn("overgeslagen", self.ok("draft-class", "--class", "demo-class", "--drafts", str(self.drafts)))
        self.assertIn("vrijgegeven", self.ok("finalise-class", "--class", "demo-class", "--actor", "Demo Leerkracht",
                                             "--reason", "Proef"))
        context = review_context(self.workspace, self.submission, None)
        snapshot = load_review(context["state_path"], context["baseline"], context["rubric"])
        self.assertTrue(current_approval(snapshot))
        overview = Path(self.ok("overview"))
        with overview.open(encoding="utf-8-sig") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual((rows[0]["status"], rows[0]["release_status"]), ("goedgekeurd", "current"))
        merged = Path(self.ok("export-class", "--class", "demo-class"))
        reader = PdfReader(str(merged))
        self.assertEqual(len(reader.outline), 1)
        self.assertIn("Demo Leerling", reader.pages[0].extract_text())

    def test_blanks_open_keeps_attestation_gate(self):
        drafted = self.ok("draft-class", "--class", "demo-class", "--drafts", str(self.drafts), "--blanks-open")
        self.assertIn("punten open", drafted)
        self.assertNotIn("blanco = 0", drafted)
        status, out, _ = cli(self.workspace, "finalise-class", "--class", "demo-class", "--actor", "Demo Leerkracht", "--reason", "Proef")
        self.assertIn("bronverklaring ontbreekt", out)
        self.assertIn("vrijgegeven", self.ok("finalise-class", "--class", "demo-class", "--actor", "Demo Leerkracht",
                                             "--reason", "Proef", "--attest"))

    def test_blank_only_pending_detection(self):
        from grading.classwork import blank_only_pending

        def snap(*criteria):
            return {"score": {"criteria": list(criteria)}}
        blank = {"effective_points": None, "pending_reason": "blank_requires_attestation", "raw_points": 0}
        scored = {"effective_points": 1, "pending_reason": None, "raw_points": 1}
        unmarked = {"effective_points": None, "pending_reason": "unmarked", "raw_points": None}
        self.assertTrue(blank_only_pending(snap(blank, scored)))
        self.assertFalse(blank_only_pending(snap(scored)))
        self.assertFalse(blank_only_pending(snap(blank, unmarked)))
        self.assertFalse(blank_only_pending(snap(dict(blank, raw_points=None))))

    def test_ambiguous_keys_require_explicit_choice(self):
        rubric = self.workspace / "rubrics" / "demo.yaml"
        copy = rubric.with_name("demo-kopie.yaml")
        copy.write_bytes(rubric.read_bytes() + b"\n")
        calibration = read_json(rubric.with_name("demo.yaml.calibration.json"))
        from grading.common import sha256_file
        write_json(copy.with_name("demo-kopie.yaml.calibration.json"), {**calibration, "rubric_sha256": sha256_file(copy)})
        status, _, err = cli(self.workspace, "prepare", self.submission)
        self.assertEqual(status, 1)
        self.assertIn("Geen eenduidige", err)
        write_json(copy.with_name("demo-kopie.yaml.calibration.json"),
                   {**calibration, "rubric_sha256": sha256_file(copy), "supersedes": "demo.yaml"})
        self.ok("prepare", self.submission)


if __name__ == "__main__":
    unittest.main()


class ReviewPageTests(ClassworkTests):
    def test_page_and_decisions(self):
        import json
        self.ok("draft-class", "--class", "demo-class", "--drafts", str(self.drafts))
        page = Path(self.ok("review-page", "--class", "demo-class")).read_text(encoding="utf-8")
        self.assertIn("Demo Leerling", page)
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("http://", page.replace("http-equiv", ""))
        revision = int(page.split("data-rev='")[1].split("'")[0])
        decisions = self.drafts / "beslissingen.json"
        decisions.write_text(json.dumps({"format": "jsik-decisions-v1", "class_id": "demo-class", "created": "t",
                                         "submissions": {self.submission: {"revision": revision, "source_checked": True,
                                                                           "approve": True, "marks": {"toets_3-ex01.functioneel": 1}}}}))
        self.assertIn("goedgekeurd en vrijgegeven", self.ok("apply-decisions", str(decisions), "--actor", "Demo Leerkracht"))
        context = review_context(self.workspace, self.submission, None)
        snapshot = load_review(context["state_path"], context["baseline"], context["rubric"])
        self.assertTrue(current_approval(snapshot))
        mark = next(m for m in snapshot["marks"] if m["criterion_id"] == "toets_3-ex01.functioneel")
        self.assertEqual(mark["points"], 1)
        self.assertIn("nakijkpagina", mark["rationale"])
        self.assertIn("overgeslagen", self.ok("apply-decisions", str(decisions), "--actor", "Demo Leerkracht"))


class VarConventionTests(unittest.TestCase):
    def test_let_const_rejected_in_feedback_and_catalog(self):
        from grading.review_store import uses_let_or_const
        from grading.rubrics import error_catalog
        self.assertTrue(uses_let_or_const("Schrijf let percentage = punten;"))
        self.assertTrue(uses_let_or_const("const x = 1"))
        self.assertFalse(uses_let_or_const("Schrijf var percentage = (punten * 100) / max;"))
        self.assertFalse(uses_let_or_const("Ik laat je code staan."))
        item = {"criterion": "leesbaar", "description": "d", "title": "t", "observation": "o",
                "correction": "Schrijf const x = 1;"}
        with self.assertRaises(ValueError):
            error_catalog({"criteria": {"leesbaar": {}}, "error_catalog": {"x": item}})


class OutputMatchingTests(unittest.TestCase):
    def test_tolerance_written_by_json(self):
        import yaml
        from grading.rubrics import output_matching
        rubric = yaml.safe_load('output_matching: {"numeric_tolerance": 1e-09}')
        self.assertEqual(output_matching(rubric)['numeric_tolerance'], 1e-09)
        with self.assertRaises(ValueError):
            output_matching({'output_matching': {'numeric_tolerance': 'veel'}})
