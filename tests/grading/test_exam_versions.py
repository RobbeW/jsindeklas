"""Parallel timed exam versions (Kerstexamen 2026 A/B/C) with fictional submissions only."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from grading import classwork
from grading.common import read_json, sha256_file, write_json
from grading.intake.timed import TIMED_BINDINGS, TIMED_CONFIGS, assessment_title
from grading.rubrics import load_rubric
from grading.scenarios import rejoin_soft_wraps, run_jobs, starter_inputs
from grading.workflow import intake, prepare
from tests.grading.demo import create_demo
from tests.grading.test_timed_workflow import write_timed_pdf

REVISIONS = ('kerstexamen-2026-a-v1', 'kerstexamen-2026-b-v1', 'kerstexamen-2026-c-v1')


def exam_rubric(revision, total_max=None):
    config, binding = TIMED_CONFIGS[revision], TIMED_BINDINGS[revision]
    return {
        'schema_version': '1.0', 'rubric_id': f'synthetic-{revision}', 'assessment_id': binding['assessment_id'],
        'variant': binding['variant'], 'revision': revision, 'prompt_source_blob': config['source_blob'],
        'status': 'synthetic', 'teacher_calibration_gate': 'D02',
        'total_max': 5 * len(config['questions']) if total_max is None else total_max,
        'question_max': 5, 'score_step': 0.5, 'caps': [],
        'criteria': {'functioneel': {'max': 1, 'levels': [0, 1]}, 'leesbaar': {'max': 1, 'levels': [0, 0.5, 1]},
                     'programmeerconcept': {'max': 2, 'levels': [0, 1, 2]},
                     'wiskundeconcept': {'max': 1, 'levels': [0, 0.5, 1]}},
        'questions': {q['id']: {'functioneel': 'Fictief.', 'programmeerankers': ['Fictief.', 'Fictief.'],
                                'wiskundeconcept': 'Fictief.', 'probes': []} for q in config['questions']},
    }


class ExamVersionTests(unittest.TestCase):
    def exam_workspace(self, temp, revision, assessment_id='kerstexamen2026'):
        workspace = Path(temp) / revision
        source = create_demo(workspace)
        manifest = read_json(workspace / 'intake/manifest.json')
        manifest['entries'][0]['assessment_id'] = assessment_id
        write_json(workspace / 'intake/manifest.json', manifest)
        config = TIMED_CONFIGS[revision]
        answers = [('console.log("fictief");', 'fictief')] * len(config['questions'])
        write_timed_pdf(source, revision=revision, config=config, answers=answers, use_starters=True)
        return workspace

    def test_each_version_routes_to_its_own_key_with_fifty_points(self):
        for revision in REVISIONS:
            with self.subTest(revision=revision), TemporaryDirectory() as temp:
                workspace = self.exam_workspace(temp, revision)
                registration, = intake(workspace)
                self.assertEqual(registration['disposition'], 'accepted', registration['reasons'])
                self.assertEqual(registration['binding']['assessment_id'], 'kerstexamen2026')
                self.assertEqual(registration['binding']['variant'], revision.split('-')[2])
                key = workspace / 'rubrics/exam.yaml'
                write_json(key, exam_rubric(revision))
                write_json(workspace / 'rubrics/exam.yaml.calibration.json',
                           {'gate': 'D02', 'status': 'accepted', 'rubric_sha256': sha256_file(key), 'scope': 'synthetic-only'})
                baseline = prepare(workspace, registration['submission_id'], None)
                self.assertEqual(len(baseline['score']['criteria']), 40)
                self.assertEqual(baseline['score']['totals']['maximum'], 50)
                write_json(key, exam_rubric(revision, total_max=45))
                with self.assertRaisesRegex(ValueError, 'invalid score budget'):
                    load_rubric(key, registration)

    def test_manifest_assessment_must_match_the_pdf(self):
        with TemporaryDirectory() as temp:
            workspace = self.exam_workspace(temp, REVISIONS[0], assessment_id='toets_3')
            registration, = intake(workspace)
            self.assertEqual((registration['disposition'], registration['reasons']), ('unsupported', ['assessment_mismatch']))

    def test_class_commands_refuse_mixed_assessments(self):
        with TemporaryDirectory() as temp:
            workspace = Path(temp) / 'demo'
            create_demo(workspace)
            rows = [{'class_id': '2X', 'disposition': 'accepted', 'submission_id': f'sub_{i}',
                     'binding': {'assessment_id': assessment}, 'learner': {'name': f'L{i}'}}
                    for i, assessment in enumerate(('toets_3', 'kerstexamen2026'))]
            write_json(workspace / 'intake/inventory.json', {'results': rows})
            with self.assertRaisesRegex(ValueError, 'meerdere evaluaties'):
                classwork.class_rows(workspace, '2X')

    def test_titles_and_input_note(self):
        self.assertEqual(assessment_title('kerstexamen2026'), 'JavaScript: Kerstexamen 2026')
        self.assertEqual(assessment_title('toets_3'), 'Toets Hoofdstuk 3: De Selectie')
        starter = TIMED_CONFIGS[REVISIONS[0]]['questions'][4]['starter']
        names = [item['name'] for item in starter_inputs(starter, {'temperatuur': 1, 'ingesteld': 2})]
        self.assertEqual(names, ['temperatuur', 'ingesteld'])

    def test_soft_wrapped_string_is_rejoined_only_when_cut(self):
        wrapped = ('var totaal = 3;\nconsole.log("De bib kreeg " + totaal + " bezoekers, gemiddeld " + totaal + " per\n'
                   'dag.");')
        code, joins = rejoin_soft_wraps(wrapped)
        self.assertEqual(joins, 1)
        self.assertIn('" per dag.");', code)
        self.assertEqual(rejoin_soft_wraps('console.log("kort);\nvar x = 1;'), ('console.log("kort);\nvar x = 1;', 0))
        comment = '// een "lange" commentaarregel met een los aanhalingsteken " die lang genoeg is\nvar x = 1;'
        self.assertEqual(rejoin_soft_wraps(comment), (comment, 0))

    def test_sandbox_offers_platform_round(self):
        result, = run_jobs([{'id': 'r', 'variables': {'x': 394}, 'inputs': [],
                             'code': 'var x = 394;\nconsole.log(round(x / 3, 1));'}]).values()
        self.assertEqual((result['status'], result['stdout']), ('ok', '131.3'))


if __name__ == '__main__':
    unittest.main()
