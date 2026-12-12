"""Offline learner feedback dashboard. Synthetic data only."""
import base64
import contextlib
import hashlib
import json
import shutil
import subprocess
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from grading import dashboard as fd
from grading.__main__ import main
from grading.common import read_json, write_json
from tests.grading.demo import create_demo
from tests.grading.test_workflow import demo_feedback

ROSTER = "Klas;Voornaam;Naam;Geboortedatum\nTEST;Demo;Leerling;03/04/2012\nTEST;Andere;Leerling;04/05/2012\nOVER;X;Y;01/01/2012\n"


def decrypt(data, first, last, birth):
    key = fd._derive(first, last, birth, base64.b64decode(data["salt"]), data["iterations"])
    record = data["records"].get(base64.b64encode(hashlib.sha256(key).digest()).decode())
    if record is None:
        return None
    plain = AESGCM(key).decrypt(base64.b64decode(record["iv"]), base64.b64decode(record["data"]), None)
    return json.loads(plain)


def page_data(html):
    script = html.split("const offlineData = ", 1)[1]
    return json.loads(script.split(";\n", 1)[0].replace("<\\/", "</"))


class RosterTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def roster(self, text, encoding="utf-8-sig"):
        path = self.root / "klaslijst.csv"
        path.write_bytes(text.encode(encoding))
        return fd.load_roster(path)

    def test_csv_headers_dates_and_errors(self):
        rows = self.roster("Klas;Voornaam;Naam;Geboortedatum\n2STEaM2;Émile;De Smet;03/04/2012\n")
        self.assertEqual((rows[0]["last"], rows[0]["birth"]), ("De Smet", "2012-04-03"))
        rows = self.roster("klas,voornaam,achternaam,geboortedatum\nSYNTH,Zoë,Test,1.2.2012\n", "cp1252")
        self.assertEqual((rows[0]["first"], rows[0]["birth"]), ("Zoë", "2012-02-01"))
        with self.assertRaisesRegex(ValueError, "Geboortedatum"):
            self.roster("Klas;Voornaam;Achternaam\nA;B;C\n")
        with self.assertRaisesRegex(ValueError, "rij 2"):
            self.roster("Klas;Voornaam;Achternaam;Geboortedatum\nA;B;C;31/02/2012\n")

    def test_identity_normalisation(self):
        self.assertEqual(fd.normalize_identity("  ÉMILE’s  Straße "), "emile's strasse")

    def test_matching_uses_folder_name_and_flags_double_attempts(self):
        roster = [{"class": "2STEaM2", "first": "Zoë", "last": "De Test", "birth": "2012-01-01", "row": "r2"},
                  {"class": "2STEaM2", "first": "Lou", "last": "Peeters", "birth": "2012-01-01", "row": "r3"},
                  {"class": "2STEaM4", "first": "Lou", "last": "Peeters", "birth": "2012-01-02", "row": "r4"}]
        learners = [{"classes": ["2STEAM2"], "names": ["De Test Zoë", "Zoe Detest"]},
                    {"classes": ["2STEAM4"], "names": ["Peeters Lou"]},
                    {"classes": ["2STEAM4"], "names": ["Lou Peeters"]},
                    {"classes": ["2STEAM2"], "names": ["Onbekend Kind"]}]
        pairs, unmatched, conflicts, without = fd.match_roster(learners, roster)
        self.assertEqual([e["row"] for _, e in pairs], ["r2"])
        self.assertEqual(len(unmatched), 1)
        self.assertEqual([e["row"] for _, e in conflicts], ["r4", "r4"])
        self.assertEqual([e["row"] for e in without], ["r3", "r4"])

    def test_encryption_round_trip_and_compound_first_name(self):
        salt = b"0" * 16
        entry = {"first": "Anna Marie", "last": "Test", "birth": "2012-05-06", "row": "r2"}
        data = {"salt": base64.b64encode(salt).decode(), "iterations": 1000,
                "records": fd.encrypt_records([(entry, {"ok": 1})], salt, 1000)}
        self.assertEqual(decrypt(data, "anna  marie", "TEST", "2012-05-06"), {"ok": 1})
        self.assertEqual(decrypt(data, "Anna", "Test", "2012-05-06"), {"ok": 1})
        self.assertIsNone(decrypt(data, "Anna", "Test", "2012-05-07"))


class MixedExamAggregationTests(unittest.TestCase):
    def test_variant_question_ids_remain_distinct_in_cards_and_overviews(self):
        def card(q, label, earned):
            return {"percent": 50.0, "pending": False,
                    "questions": [{"q": fd._short_q(q), "label": fd._label(q, {q: f"1. {label}"}),
                                   "earned": earned, "max": 5}], "aspects": []}

        cards = [card("kerstexamen2026_a-ex01", "Nieuwe leerling", 2.5),
                 card("kerstexamen2026_b-ex01", "Vierkant terras", 4),
                 card("kerstexamen2026_c-ex01", "Sportclub", 1)]
        overview = fd.overviews({"2A": cards}, {"2A": 3})
        rows = overview["views"]["2A"]["questions"]
        self.assertEqual([row["q"] for row in rows], ["A1", "B1", "C1"])
        self.assertEqual([row["label"] for row in rows], [
            "Versie A · Nieuwe leerling", "Versie B · Vierkant terras", "Versie C · Sportclub"])
        comparison = fd._class_comparison(cards)
        self.assertEqual(comparison["questions"], {"A1": 50.0, "B1": 80.0, "C1": 20.0})


def cli(workspace, *args):
    out, err = StringIO(), StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = main(["--workspace", str(workspace), *args])
    return status, out.getvalue().strip(), err.getvalue().strip()


class BuildTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = self.root / "demo"
        create_demo(self.workspace)
        status, out, err = cli(self.workspace, "intake")
        self.assertEqual(status, 0, err)
        self.submission = out.split("\t")[1]
        folder = self.root / "drafts" / self.submission
        folder.mkdir(parents=True)
        write_json(folder / "marks.json", read_json(self.workspace / "intake/demo-marks.json"))
        write_json(folder / "feedback.json", demo_feedback())
        self.ok("draft-class", "--class", "demo-class", "--drafts", str(self.root / "drafts"))
        self.roster = self.root / "klaslijst.csv"
        self.roster.write_text(ROSTER, encoding="utf-8")

    def ok(self, *args):
        status, out, err = cli(self.workspace, *args)
        self.assertEqual(status, 0, err)
        return out

    def test_draft_only_is_refused_unless_pending_is_included(self):
        status, _, err = cli(self.workspace, "dashboard", "--roster", str(self.roster))
        self.assertEqual(status, 1)
        self.assertIn("--include-pending", err)
        out = self.ok("dashboard", "--roster", str(self.roster), "--include-pending")
        self.assertIn("1 voorlopig", out)
        html = (self.workspace / "reports/dashboard/feedback-dashboard.html").read_text(encoding="utf-8")
        data = page_data(html)
        self.assertTrue(data["provisional"])
        self.assertTrue(decrypt(data, "Demo", "Leerling", "2012-04-03")["card"]["provisional"])

    def test_approved_dashboard_content_and_privacy(self):
        self.ok("finalise-class", "--class", "demo-class", "--actor", "Demo Leerkracht", "--reason", "Proef")
        out = self.ok("dashboard", "--roster", str(self.roster))
        self.assertIn("1 feedbackkaarten · 1 leerlingen zonder kaart", out)
        page = self.workspace / "reports/dashboard/feedback-dashboard.html"
        html = page.read_text(encoding="utf-8")
        for secret in ("Demo Leerling", "2012-04-03", self.submission, "demo.pdf", "rationale", "demo-pupil"):
            self.assertFalse(secret in html, secret)
        self.assertIn("data:image/png;base64,", html)
        self.assertNotIn("__DASHBOARD", html)
        data = page_data(html)
        self.assertFalse(data["provisional"])
        overview = data["overview"]
        self.assertEqual([c["name"] for c in overview["classes"]], ["demo-class"])
        self.assertEqual(overview["views"][""]["summary"]["registered"], 2)
        self.assertEqual([a["key"] for a in overview["views"][""]["aspects"]],
                         ["functioneel", "leesbaar", "programmeerconcept", "wiskundeconcept"])
        self.assertEqual(sum(q["max"] for q in overview["views"][""]["questions"]), 45)
        record = decrypt(data, "DEMO", "leerling", "2012-04-03")
        card = record["card"]
        self.assertEqual((record["first"], record["group"]), ("Demo", "demo-class"))
        self.assertFalse(card["provisional"] or card["pending"])
        self.assertEqual(card["max"], 45)
        self.assertEqual([w["title"] for w in card["werkpunten"]], ["Drempel van 60", "Vijf procent", "Strikte gelijkheid"])
        self.assertEqual(card["werkpunten"][0]["exercise"], "Oefening 1. Korting vanaf 60 euro")
        self.assertIn("Stemrecht", card["werkpunten"][0]["practice"])
        self.assertTrue(card["strength"])
        self.assertEqual(sum(q["earned"] for q in card["questions"]), card["score"])
        self.assertEqual(sum(a["max"] for a in card["aspects"]), 45)
        self.assertEqual(record["classStats"]["mean"], card["percent"])
        self.assertIsNone(decrypt(data, "Andere", "Leerling", "2012-04-03"))
        self.assertIsNone(decrypt(data, "Andere", "Leerling", "2012-05-04")["card"])
        report = read_json(self.workspace / "reports/teacher/feedback-dashboard-koppeling.json")
        self.assertEqual(report["ignoredRosterClasses"], ["OVER"])
        self.assertEqual(report["learnerCards"], 1)
        self.assertFalse(list(page.parent.glob("*koppeling*")))

    @unittest.skipUnless(shutil.which("node"), "Node.js ontbreekt")
    def test_page_decrypts_with_webcrypto(self):
        """The page's own findStudent() (Node WebCrypto) opens the card that Python encrypted."""
        self.ok("finalise-class", "--class", "demo-class", "--actor", "Demo Leerkracht", "--reason", "Proef")
        self.ok("dashboard", "--roster", str(self.roster))
        html = (self.workspace / "reports/dashboard/feedback-dashboard.html").read_text(encoding="utf-8")
        script = html.split("<script>", 1)[1].split("const $ = ", 1)[0]
        probe = script + """
findStudent({first: " démo ", last: "LEERLING", birth: "2012-04-03"}).then(r => console.log(JSON.stringify(
  {first: r.first, score: r.card.score})));"""
        result = subprocess.run(["node", "-e", probe], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["first"], "Demo")


if __name__ == "__main__":
    unittest.main()
