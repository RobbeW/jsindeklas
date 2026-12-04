"""Parallel timed exam versions (Kerstexamen 2026 A/B/C) with fictional submissions only."""
import copy
import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from grading import classwork
from grading.common import read_json, sha256_file, write_json
from grading import scenarios
from grading.intake import TIMED_FINGERPRINTS
from grading.intake.timed import TIMED_BINDINGS, TIMED_CONFIGS, assessment_title
from grading.rubrics import load_rubric
from grading.scenarios import outputs_match, rejoin_comment_wraps, rejoin_soft_wraps, run_jobs, starter_inputs
from grading.workflow import intake, prepare, review_context
from tests.grading.demo import create_demo
from tests.grading.test_timed_workflow import write_timed_pdf

REVISIONS = ('kerstexamen-2026-a-v4', 'kerstexamen-2026-b-v4', 'kerstexamen-2026-c-v4')
STRICT = {'case': 'strict', 'punctuation': 'strict', 'whitespace': 'strict', 'numeric_tolerance': 0}
LENIENT = {'case': 'lenient', 'punctuation': 'lenient', 'whitespace': 'lenient', 'numeric_tolerance': 1e-9}
# Fictional probes for the sentence exercise of version A (question 1: voornaam + postcode).
SENTENCE_PROBES = [
    {'variables': {'voornaam': 'Noah', 'postcode': '9080'}, 'stdout': 'Noah woont in de gemeente Lochristi, postcode 9080.'},
    {'variables': {'voornaam': 'Yusuf', 'postcode': '9000'}, 'stdout': 'Yusuf woont in de gemeente Gent, postcode 9000.'},
    {'variables': {'voornaam': 'Fien', 'postcode': '8000'}, 'stdout': 'Fien woont in een andere gemeente.'},
]
SENTENCE = ('if (postcode === "9000") {\n  console.log(voornaam, "woont in de gemeente Gent, postcode", postcode + ".");\n'
            '} else if (postcode === "9080") {\n  console.log(voornaam + " woont in de gemeente Lochristi, postcode " + postcode +\n'
            '".");\n} else {\n  console.log(voornaam + " woont in een andere gemeente.");\n}')


def sentence_check(quote, revision=REVISIONS[0], index=0, probes=SENTENCE_PROBES):
    """Run the advisory scenario check on one code quote, as the review page would."""
    qid = TIMED_CONFIGS[revision]['questions'][index]['id']
    baseline = {'evidence': [{'question_id': qid, 'kind': 'code', 'state': 'present', 'quote': quote}]}
    rubric = {'questions': {qid: {'probes': probes}},
              'output_matching': {'case': 'lenient', 'punctuation': 'lenient', 'whitespace': 'lenient'}}
    registration = {'binding': TIMED_BINDINGS[revision], 'route_fingerprint': TIMED_FINGERPRINTS[revision]}
    return scenarios.check(baseline, rubric, registration)['questions'][qid]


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


@unittest.skipUnless(shutil.which('node'), 'Node.js ontbreekt')
class SentenceExerciseTests(unittest.TestCase):
    """v4 type T4: a sentence built from voornaam (text) and postcode (text)."""

    def test_comma_and_plus_styles_give_the_browser_text(self):
        # The platform joins console.log arguments with one space (args.map(String).join(" ")).
        result = sentence_check(SENTENCE)
        self.assertEqual((result['strict_passed'], result['total']), (3, 3), result['scenarios'])
        self.assertNotIn('samengevoegde_regels', result)  # the wrap after + is outside a string

    def test_wrap_inside_the_sentence_is_rejoined(self):
        wrapped = SENTENCE.replace('"woont in de gemeente Gent, postcode"', '"woont in de gemeente Gent,\npostcode"')
        result = sentence_check(wrapped)
        self.assertEqual((result['strict_passed'], result.get('samengevoegde_regels')), (3, 1), result['scenarios'])

    def test_deleted_input_lines_are_restored(self):
        starter = TIMED_CONFIGS[REVISIONS[0]]['questions'][0]['starter']
        self.assertEqual(starter_inputs(starter, SENTENCE_PROBES[0]['variables']),
                         [{'name': 'voornaam', 'line': 'var voornaam = "Lina";'}, {'name': 'postcode', 'line': 'var postcode = "9000";'}])
        self.assertEqual(sentence_check(SENTENCE)['passed'], 3)
        only_name = sentence_check('var voornaam = "Lina";\n' + SENTENCE)
        self.assertEqual(only_name['strict_passed'], 3, only_name['scenarios'])

    def test_deleted_inputs_in_a_pdf_still_route_and_run(self):
        revision = REVISIONS[1]  # version B: the sentence exercise is question 2
        config = TIMED_CONFIGS[revision]
        qid = config['questions'][1]['id']
        self.assertIn('var postcode = "9200";', config['questions'][1]['starter'])
        printed = copy.deepcopy(config)
        printed['questions'][1]['starter'] = '\n'.join(
            line for line in config['questions'][1]['starter'].splitlines() if not line.startswith('var '))
        code = SENTENCE.replace('9000', '9200').replace('Gent', 'Dendermonde').replace('9080', '9300').replace('Lochristi', 'Aalst')
        probes = [{'variables': {'voornaam': 'Milan', 'postcode': '9200'}, 'stdout': 'Milan woont in de gemeente Dendermonde, postcode 9200.'},
                  {'variables': {'voornaam': 'Ines', 'postcode': '2000'}, 'stdout': 'Ines woont in een andere gemeente.'}]
        with TemporaryDirectory() as temp:
            workspace = Path(temp) / 'b'
            source = create_demo(workspace)
            manifest = read_json(workspace / 'intake/manifest.json')
            manifest['entries'][0]['assessment_id'] = 'kerstexamen2026'
            write_json(workspace / 'intake/manifest.json', manifest)
            answers = [('console.log("fictief");', 'fictief')] * len(config['questions'])
            answers[1] = (code, 'Amira woont in de gemeente Dendermonde, postcode 9200.')
            write_timed_pdf(source, revision=revision, config=printed, answers=answers, use_starters=True)
            registration, = intake(workspace)
            self.assertEqual(registration['disposition'], 'accepted', registration['reasons'])
            key = workspace / 'rubrics/exam.yaml'
            rubric = exam_rubric(revision)
            rubric['questions'][qid]['probes'] = probes
            write_json(key, rubric)
            write_json(workspace / 'rubrics/exam.yaml.calibration.json',
                       {'gate': 'D02', 'status': 'accepted', 'rubric_sha256': sha256_file(key), 'scope': 'synthetic-only'})
            prepare(workspace, registration['submission_id'], 'exam.yaml')
            context = review_context(workspace, registration['submission_id'], 'exam.yaml')
            result = scenarios.check(context['baseline'], context['rubric'], context['row'])['questions'][qid]
            self.assertNotIn('var ', next(e['quote'] for e in context['baseline']['evidence']
                                          if e['question_id'] == qid and e['kind'] == 'code'))
            self.assertEqual((result['strict_passed'], result['total']), (2, 2), result['scenarios'])

    def test_lenient_matching_of_the_sentence(self):
        want = 'Lina woont in de gemeente Gent, postcode 9000.'
        for got in ('Lina woont in de gemeente Gent postcode 9000', 'lina woont in de gemeente gent , postcode 9000 .',
                    'Lina  woont in de gemeente Gent,postcode 9000.'):
            self.assertTrue(outputs_match(got, want, LENIENT), got)
            self.assertFalse(outputs_match(got, want, STRICT), got)
        for got in ('Linawoont in de gemeente Gent, postcode 9000.', 'Lina woont in de gemeente Gent, postcode 9001.',
                    'Lina woont in de gemeente Gent, postcode9000.', 'Noah woont in de gemeente Gent, postcode 9000.',
                    'Lina woont in een andere gemeente.'):
            self.assertFalse(outputs_match(got, want, LENIENT), got)

    def test_wrapped_comment_is_rejoined_only_when_the_code_does_not_parse(self):
        comment = ('// Bij postcode 9080 (Lochristi) en 9940 (Evergem) print je dezelfde zin met die\n'
                   'gemeente en postcode.\n')
        self.assertEqual(rejoin_comment_wraps(comment)[1], 1)
        result = sentence_check(comment + SENTENCE)
        self.assertEqual((result['strict_passed'], result.get('samengevoegde_regels')), (3, 1), result['scenarios'])
        # A long comment followed by real code on the next line is valid as printed: never joined.
        hard = '// ' + 'x' * 76 + '\nconsole.log(voornaam + " woont in een andere gemeente.");'
        self.assertEqual(rejoin_comment_wraps(hard)[1], 1)
        result = sentence_check(hard, probes=SENTENCE_PROBES[2:])
        self.assertEqual((result['strict_passed'], result.get('samengevoegde_regels')), (1, None), result['scenarios'])
        self.assertEqual(rejoin_comment_wraps('// kort\ngemeente;')[1], 0)

if __name__ == '__main__':
    unittest.main()
