"""Panel opinions cannot approve grades or replace unrelated marks."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from grading import panel, workflow
from grading.common import read_json, write_json
from tests.grading.demo import create_demo, demo_marks
from tests.grading.test_classwork import cli


class PanelTests(unittest.TestCase):
    def test_threshold(self):
        snapshot = {'score': {'criteria': [], 'totals': {'maximum': 50, 'earned': 25, 'pending': 0}}}
        self.assertFalse(panel.select_questions(snapshot, 50, [])[1])
        self.assertTrue(panel.select_questions(snapshot, 51, [])[1])
        snapshot['score']['totals'].update(earned=24.5)
        self.assertTrue(panel.select_questions(snapshot, 50, [])[1])
        snapshot['score']['totals'].update(pending=1)
        self.assertFalse(panel.select_questions(snapshot, 50, [])[1])

    def test_director(self):
        with TemporaryDirectory() as tmp:
            w = Path(tmp) / 'test'
            create_demo(w)
            row, = workflow.intake(w)
            sid = row['submission_id']
            marks = demo_marks()
            write_json(w / 'drafts' / sid / 'marks.json', marks)
            self.assertEqual(cli(w, 'draft-class', '--class', 'demo-class', '--drafts', str(w / 'drafts'))[0], 0)
            folder, below, manual = panel.prepare(w, sid, flags=['toets_3-ex02'])
            self.assertFalse(below)
            packet = read_json(folder / 'packet.json')
            self.assertEqual(set(packet), {'case', 'questions', 'criteria'})
            self.assertIn('toets_3-ex01', packet['questions'])
            self.assertIn('toets_3-ex02', packet['questions'])
            self.assertNotIn('toets_3-ex08', packet['questions'])
            self.assertNotIn('Demo Leerling', str(packet))
            case = packet['case']
            self.assertEqual(cli(w, 'panel', '--class', 'demo-class')[0], 0)
            for actor in ['reviewer1', 'reviewer2', 'director', 'reviewer3']:
                reply = read_json(folder / 'template.json')
                reply['actor'] = actor
                for key, decision in reply['questions'].items():
                    decision.update(points=packet['questions'][key]['draft'], reason='Fictieve controle.')
                if actor == 'director':
                    reply['questions']['toets_3-ex01']['points']['wiskundeconcept'] = 1
                write_json(folder / f'{actor}.json', reply)
                if actor == 'director':
                    with self.assertRaises(FileNotFoundError):
                        panel.apply(w, case)
            reply['actor'] = 'reviewer1'
            write_json(folder / 'reviewer3.json', reply)
            with self.assertRaisesRegex(ValueError, 'verschillende'):
                panel.apply(w, case)
            reply['actor'] = 'reviewer3'
            reply['questions']['toets_3-ex01']['points']['functioneel'] = 0.5
            write_json(folder / 'reviewer3.json', reply)
            with self.assertRaisesRegex(ValueError, 'buiten'):
                panel.apply(w, case)
            reply['questions']['toets_3-ex01']['points']['functioneel'] = 0
            write_json(folder / 'reviewer3.json', reply)
            result = panel.apply(w, case)
            self.assertIsNone(result['approval'])
            self.assertFalse(result['checked_ids'])
            self.assertEqual(result['marks'][3]['points'], 1)
            self.assertEqual(result['marks'][4:], marks[4:])
            self.assertEqual(len(list(folder.glob('audit-*.json'))), 1)
            with self.assertRaisesRegex(ValueError, 'Verouderd'):
                panel.apply(w, case)

            self.assertEqual(result['panel']['round'], 1)
            second = Path(cli(w, 'panel-second', sid)[1])
            second_packet = read_json(second / 'packet.json')
            self.assertEqual(second_packet['first_case'], case)
            self.assertEqual(second_packet['director_decision']['toets_3-ex01']['points']['wiskundeconcept'], 1)
            for actor in ('reviewer1', 'reviewer2', 'reviewer3', 'codirector'):
                reply = read_json(second / 'template.json')
                reply['actor'] = 'new-' + actor if actor != 'codirector' else 'director'
                for key, answer in reply['questions'].items():
                    answer.update(points=second_packet['questions'][key]['draft'], reason='Onafhankelijke controle.')
                if actor == 'codirector':
                    reply['questions']['toets_3-ex01']['points']['wiskundeconcept'] = 0.5
                write_json(second / f'{actor}.json', reply)
            with self.assertRaisesRegex(ValueError, 'nieuwe beoordelaars'):
                panel.apply(w, second.name)
            reply['actor'] = 'new-codirector'
            write_json(second / 'codirector.json', reply)
            updated = panel.apply(w, second.name)
            self.assertEqual(updated['marks'][3]['points'], 0.5)
            self.assertEqual(updated['panel']['round'], 2)
            self.assertEqual(updated['panel']['first_case'], case)
            self.assertIsNone(updated['approval'])
            with self.assertRaisesRegex(ValueError, 'actuele beslissing'):
                panel.prepare(w, sid, second=True)
