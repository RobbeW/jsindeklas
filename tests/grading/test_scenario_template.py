"""Public draft binding, scenarios and calibration gate with fictional submissions."""
import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from grading.intake.timed import TIMED_CONFIGS
from grading.rubrics import load_rubric
from grading.workflow import intake, prepare
from tests.grading.demo import create_demo
from tests.grading.test_timed_workflow import write_timed_pdf

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / 'grading/templates/toets_3-scenarios-v2.yaml'
REVISION = 'toets-3-2026-01-09-v2'


class ScenarioTemplateTests(unittest.TestCase):
    def test_binding_probes_and_calibration_gate(self):
        with TemporaryDirectory() as temp:
            workspace = Path(temp) / 'demo'
            source = create_demo(workspace)
            write_timed_pdf(source, revision=REVISION, config=TIMED_CONFIGS[REVISION])
            registration, = intake(workspace)
            self.assertEqual(registration['disposition'], 'accepted')
            rubric = load_rubric(TEMPLATE, registration)
            self.assertEqual(rubric['status'], 'draft')
            self.assertEqual(rubric['teacher_calibration_gate'], 'D02')
            self.assertEqual(len(rubric['questions']), 9)
            for number, question in enumerate(rubric['questions'].values(), 1):
                self.assertTrue(question['functioneel'])
                self.assertTrue(question['wiskundeconcept'])
                self.assertEqual(len(question['programmeerankers']), 2)
                for anchor in question['programmeerankers']:
                    self.assertTrue(anchor.strip())
                    self.assertNotIn('invoervariabel', anchor.lower())
                    self.assertNotIn('declar', anchor.lower())
                public = json.loads((ROOT / f'evaluaties/content/toets_3/chapters/toets_3/ex{number:02}/tests.json').read_text())
                self.assertEqual(question['probes'], [{'variables': p['variables'], 'stdout': p['stdout']} for p in public])
            shutil.copyfile(TEMPLATE, workspace / 'rubrics/draft.yaml')
            with self.assertRaisesRegex(ValueError, 'ontbreekt de D02-kalibratie'):
                prepare(workspace, registration['submission_id'], 'draft.yaml')
