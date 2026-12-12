"""Fictional 2026 A/B/C assessment batch, including local release."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from grading.common import read_json, sha256_file, write_json
from grading.intake.timed import TIMED_CONFIGS
from grading.scenarios import load_for_submission
from grading.workflow import review_context
from tests.grading.test_classwork import cli
from tests.grading.test_timed_workflow import write_timed_pdf


class KerstBatchTests(unittest.TestCase):
    def test_local_pdf_and_variant_b_order(self):
        from grading.kerstexamen import draft
        from grading.workflow import intake

        with TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            self.assertEqual(cli(workspace, 'init-kerst2026')[0], 0)
            rubric = draft('b')
            self.assertIn('straal² > 10', rubric['questions']['kerstexamen2026_b-ex08']['wiskundeconcept'])
            self.assertIn('juist / vragen', rubric['questions']['kerstexamen2026_b-ex09']['wiskundeconcept'])
            revision = rubric['revision']
            write_timed_pdf(workspace / 'submissions/los.pdf', revision, config=TIMED_CONFIGS[revision],
                            answers=[('console.log("demo");', 'demo')] * 10, use_starters=True)
            write_json(workspace / 'intake/manifest.json', {'entries': [{
                'roster_id': 'demo', 'class_id': 'TEST', 'name': 'Demo Leerling', 'class_name': 'TEST',
                'assessment_id': 'kerstexamen2026', 'attempt_slot': 'eerste', 'source': 'los.pdf'}]})
            row, = intake(workspace)
            self.assertEqual(row['disposition'], 'accepted')
            self.assertEqual(row['binding']['variant'], 'b')

    def test_batch(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / 'private'

            def run(*args):
                status, out, err = cli(workspace, *args)
                self.assertEqual(status, 0, err)
                return out

            run('init-kerst2026')
            keys = sorted((workspace / 'rubrics').glob('*.yaml'))
            self.assertEqual(len(keys), 3)
            with keys[0].open('a') as stream:
                stream.write('# Aanpassing leerkracht\n')
            before = sha256_file(keys[0])
            run('init-kerst2026')
            self.assertEqual(before, sha256_file(keys[0]))
            with ZipFile(root / 'test.zip', 'w') as archive:
                for key, name in zip(keys, ('Demo Alpha', 'Demo Beta', 'Demo Gamma')):
                    pdf = root / 'exam.pdf'
                    write_timed_pdf(pdf, key.stem, config=TIMED_CONFIGS[key.stem], name=name,
                                    answers=[('console.log("demo");', 'demo')] * 10, use_starters=True,
                                    export_metadata=('Exportformaat: timed-jspdf-v2', 'Syntaxhulp: minimal'),
                                    platform_sections=True)
                    archive.write(pdf, f'TEST/{name}/exam.pdf')
            group = ('--class', 'TEST')
            run('import-lms', str(root / 'test.zip'), *group, '--batch', 'test', '--assessment', 'kerstexamen2026')
            self.assertEqual(run('intake').count('accepted'), 3)
            self.assertNotEqual(cli(workspace, 'scenarios', *group)[0], 0)
            for key in keys:
                write_json(key.with_suffix('.yaml.calibration.json'), {
                    'gate': 'D02', 'status': 'accepted', 'scope': 'synthetic-only', 'rubric_sha256': sha256_file(key)})
            run('scenarios', *group)
            rows = read_json(workspace / 'intake/inventory.json')['results']
            self.assertEqual({row['binding']['variant'] for row in rows}, set('abc'))
            for row in rows:
                sid = row['submission_id']
                ctx = review_context(workspace, sid, None)
                rubric = ctx['rubric']
                self.assertEqual(rubric['variant'], row['binding']['variant'])
                results = load_for_submission(workspace, sid)['questions']
                self.assertEqual(sum(r['total'] for r in results.values()), 56)
                marks = [{'criterion_id': f'{qid}.{criterion}', 'points': int(criterion == 'leesbaar'),
                          'evidence_ids': [f'{qid}:code'], 'rationale': 'Fictieve test met vaste uitvoer.'}
                         for qid in rubric['questions'] for criterion in rubric['criteria']]
                self.assertEqual(len(marks), 40)
                write_json(root / 'drafts' / sid / 'marks.json', marks)
            run('draft-class', *group, '--drafts', str(root / 'drafts'), '--actor', 'Demo')
            self.assertEqual(len(list((workspace / 'panel').glob('*/packet.json'))), 3)
            blocked = run('finalise-class', *group, '--actor', 'Demo', '--reason', 'Proef', '--attest')
            self.assertEqual(blocked.count('panelbeoordeling vereist'), 3)
            from grading.classwork import _state
            sid = rows[0]['submission_id']
            state = _state(workspace, sid)[1]
            write_json(root / 'decisions.json', {'format': 'jsik-decisions-v1', 'class_id': 'TEST',
                       'submissions': {sid: {'revision': state['revision'], 'approve': True}}})
            self.assertIn('panelbeoordeling vereist', run('apply-decisions', str(root / 'decisions.json'),
                                                          '--actor', 'Demo'))
            self.assertEqual(run('panel', *group).count('onder slaaggrens'), 3)
            packets = list((workspace / 'panel').glob('*/packet.json'))
            self.assertEqual(len(packets), 3)
            for path in packets:
                questions = read_json(path)['questions']
                self.assertEqual(len(questions), 10)
                self.assertTrue(all(q['scenario_summary']['total'] for q in questions.values()))
                self.assertTrue(all('draft' not in q for q in questions.values()))  # graders are blind to the draft
                draft = read_json(path.parent / 'director-context.json')['draft']
                for actor in ('laag', 'midden', 'hoog', 'director'):
                    decision = read_json(path.parent / 'template.json')
                    decision['actor'] = actor
                    for key, answer in decision['questions'].items():
                        answer.update(points=draft[key], reason='Fictieve controle.')
                    write_json(path.parent / f'{actor}.json', decision)
                run('panel-apply', path.parent.name)
                # 10/50 stays at risk, so round 2 is due; the teacher waives it in this fictive run.
                run('panel-waive', '--submission', read_json(path.parent / 'private.json')['submission'],
                    '--confirmed-by', 'Demo', '--reason', 'Fictieve proef zonder ronde 2.')
            self.assertTrue(Path(run('review-page', *group)).is_file())
            released = run('finalise-class', *group, '--actor', 'Demo', '--reason', 'Proef', '--attest')
            self.assertEqual(released.count('vrijgegeven · 10/50'), 3, released)
            report = Path(run('class-report', *group)).read_text(encoding='utf-8')
            for variant in 'ABC':
                self.assertEqual(report.count(f'| Versie {variant} · '), 10)
            self.assertTrue(Path(run('export-class', *group)).is_file())
            self.assertTrue(Path(run('overview')).is_file())
