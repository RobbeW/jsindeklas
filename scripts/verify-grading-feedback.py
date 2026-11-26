"""Verify only synthetic exports from run-grading-export-regression.js end to end."""
import argparse
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml
from pypdf import PdfReader
from grading.common import read_json, sha256_file, write_json
from grading.review_store import load_review
from grading.workflow import review_context
from tests.grading.demo import create_demo
from tests.grading.test_workflow import cli


def verify(output):
    results = []
    for level in ('full', 'hint', 'minimal'):
        source = output / f'mixed-{level}.pdf'
        original = sha256_file(source)
        source_text = '\n'.join(page.extract_text() or '' for page in PdfReader(source).pages)
        assert 'Creativiteit' not in source_text, 'Timed rubric must match the four grading criteria'
        with TemporaryDirectory(prefix='jsik-grading-feedback-') as temporary:
            workspace = Path(temporary) / 'synthetic-only'
            submission_pdf = create_demo(workspace)
            shutil.copy2(source, submission_pdf)
            manifest_path = workspace / 'intake/manifest.json'
            manifest = read_json(manifest_path)
            manifest['entries'][0].update(name='Zoë Van den Berg', class_name='2A')
            write_json(manifest_path, manifest)
            rubric = yaml.safe_load((ROOT / 'grading/templates/toets_3-scenarios-v2.yaml').read_text())
            rubric.update(status='synthetic-only', rubric_id='synthetic-feedback-pipeline')
            rubric_path = workspace / 'rubrics/demo.yaml'
            write_json(rubric_path, rubric)
            # This gate belongs solely to the disposable fictional fixture.
            write_json(rubric_path.with_name('demo.yaml.calibration.json'), {
                'gate': 'D02', 'status': 'accepted', 'scope': 'synthetic-only',
                'rubric_sha256': sha256_file(rubric_path),
            })

            def command(*args):
                status, text, error = cli(workspace, *args)
                assert status == 0, (args, error)
                return text

            command('intake')
            row, = read_json(workspace / 'intake/inventory.json')['results']
            assert row['disposition'] == 'accepted', row['reasons']
            submission = row['submission_id']
            command('prepare', submission)
            context = review_context(workspace, submission, 'demo.yaml')
            baseline = context['baseline']
            assert baseline['assessment_context']['syntax_feedback_level'] == level
            evidence = {item['evidence_id']: item for item in baseline['evidence']}
            assert evidence['toets_3-ex01:console']['quote'] == 'Syntaxfout: dit is mijn eigen tekst'
            assert evidence['toets_3-ex01:console']['origin'] == 'learner'
            assert evidence['toets_3-ex02:console']['state'] == 'unavailable'
            assert evidence['toets_3-ex02:platform_feedback']['origin'] == 'platform'
            assert evidence['toets_3-ex03:console']['state'] == 'unavailable'
            assert evidence['toets_3-ex05:code']['state'] == 'proven_blank'
            # Illustrative teacher decisions, not automatic calibration or real marks.
            points = [(0, 1, 0, 0), (0, .5, 2, 1), (1, 1, 2, 1), (1, 1, 2, 1),
                      (0, 0, 0, 0), (0, 1, 1, 1), (0, 0, 0, 0), (0, 0, 0, 0), (0, 0, 0, 0)]
            marks = []
            for number, values in enumerate(points, 1):
                question = f'toets_3-ex{number:02d}'
                for suffix, value in zip(rubric['criteria'], values):
                    marks.append({'criterion_id': f'{question}.{suffix}', 'points': value,
                                  'evidence_ids': [f'{question}:code'],
                                  'rationale': 'Synthetische, afzonderlijke beoordeling van dit criterium.'})
            marks_path = workspace / 'intake/marks.json'
            write_json(marks_path, marks)

            def edit(action, revision, *args):
                return command(action, submission, '--revision', str(revision), '--actor', 'Synthetische leerkracht',
                               '--reason', 'Alleen integratietest met fictieve gegevens', *args)

            edit('attest', 0)
            bad_marks = json.loads(json.dumps(marks))
            bad_marks[4]['evidence_ids'].append('toets_3-ex02:platform_feedback')
            bad_path = workspace / 'intake/bad-marks.json'
            write_json(bad_path, bad_marks)
            status, _, error = cli(workspace, 'marks', submission, '--revision', '1', '--actor', 'Test',
                                   '--reason', 'Negatieve test', '--file', str(bad_path), '--checked', 'all')
            assert status != 0 and 'learner evidence' in error, error
            edit('marks', 1, '--file', str(marks_path), '--checked', 'all')
            feedback = {
                'strength': {'text': 'Je selectie geeft bij elke temperatuur precies één passende melding.',
                             'evidence_id': 'toets_3-ex04:code'},
                'priorities': [
                    {'criterion_id': 'toets_3-ex02.functioneel', 'title': 'Maak je variabele af',
                     'observation': 'Na het gelijkteken bij totaal staat geen waarde. Daardoor start je programma niet.',
                     'correction': 'Schrijf bijvoorbeeld var totaal = 0; of verwijder deze ongebruikte variabele. Je vergelijking met 50 is correct.'},
                    {'criterion_id': 'toets_3-ex06.programmeerconcept', 'title': 'Vergelijk met drie gelijktekens',
                     'observation': 'Met == behandel je de tekst "0" als het getal 0. De opdracht vraagt om ===.',
                     'correction': 'Schrijf snelheid === 0. Probeer daarna het getal 0 en de tekst "0" afzonderlijk.'},
                ],
            }
            feedback_path = workspace / 'intake/feedback.json'
            bad_feedback = json.loads(json.dumps(feedback))
            bad_feedback['strength']['evidence_id'] = 'toets_3-ex02:platform_feedback'
            write_json(feedback_path, bad_feedback)
            status, _, error = cli(workspace, 'feedback', submission, '--revision', '2', '--actor', 'Test',
                                   '--reason', 'Negatieve test', '--file', str(feedback_path))
            assert status != 0 and 'verified evidence' in error, error
            write_json(feedback_path, feedback)
            edit('feedback', 2, '--file', str(feedback_path))
            edit('approve', 3)
            released = Path(command('release', submission, '--revision', '4').strip())
            snapshot = load_review(context['state_path'], baseline, context['rubric'])
            total = snapshot['score']['totals']['earned']
            assert total == 17.5, total
            criterion = {item['criterion_id']: item for item in snapshot['score']['criteria']}
            assert criterion['toets_3-ex02.functioneel']['effective_points'] == 0
            assert criterion['toets_3-ex02.wiskundeconcept']['effective_points'] == 1
            assert criterion['toets_3-ex02.programmeerconcept']['effective_points'] == 2
            text = ' '.join(' '.join(p.extract_text() or '' for p in PdfReader(released / 'feedbackkaart.pdf').pages).split())
            assert 'var totaal = 0;' in text and 'snelheid === 0' in text
            assert 'Toetscontext:' not in text
            labels = {'full': 'volledig', 'hint': 'hint', 'minimal': 'minimaal'}
            points_text = ' '.join(p.extract_text() or '' for p in PdfReader(released / 'puntenoverzicht.pdf').pages)
            assert 'syntaxhulp ' + labels[level] in points_text
            target = output / f'reports-{level}'
            target.mkdir(exist_ok=True)
            for name in ('puntenoverzicht.pdf', 'feedbackkaart.pdf', 'toets-met-feedback.pdf'):
                shutil.copy2(released / name, target / name)
            results.append({'level': level, 'score': total, 'context': baseline['assessment_context'],
                            'detailed_feedback': True, 'platform_credit_rejected': True,
                            'syntax_partial_credit_preserved': True})
        assert sha256_file(source) == original
    assert len({result['score'] for result in results}) == 1
    (output / 'pipeline-checks.json').write_text(json.dumps(results, indent=2))
    print(json.dumps(results))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence_directory', type=Path)
    verify(parser.parse_args().evidence_directory.resolve())
