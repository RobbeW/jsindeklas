import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pypdfium2 as pdfium
from pypdf import PdfReader
from grading.common import read_json, sha256_file, write_json
from grading.reports import REPORT_FILES, _feedback_card, render_reports
from grading.review_store import load_review, _fingerprint
from grading.workflow import review_context
from tests.grading.demo import create_demo
from tests.grading.test_workflow import cli, demo_feedback


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.workspace = self.root / 'demo'
        self.source = create_demo(self.workspace); self.digest = sha256_file(self.source)
        self.run_cli('intake')
        self.submission = read_json(self.workspace / 'intake/inventory.json')['results'][0]['submission_id']
        self.run_cli('prepare', self.submission)
        self.context = review_context(self.workspace, self.submission, 'demo.yaml')
        self.learner = {'name': 'Demo Leerling', 'class_name': 'TEST'}

    def run_cli(self, *args):
        status, _, error = cli(self.workspace, *args)
        self.assertEqual(status, 0, error)

    def state(self):
        return load_review(self.context['state_path'], self.context['baseline'], self.context['rubric'])

    def edit(self, action, revision, *args):
        self.run_cli(action, self.submission, '--revision', str(revision), '--actor', 'Leraar', '--reason', 'Demo', *args)

    def output(self, name, state, final=False):
        folder = self.root / name; folder.mkdir()
        return render_reports(folder, self.source, self.learner, self.context['baseline'], state, final)

    def test_draft_final_feedback_and_sanitization(self):
        paths = self.output('draft', self.state())
        self.assertEqual(tuple(p.name for p in paths), REPORT_FILES)
        for path in paths:
            preview_text = ''.join(page.extract_text() for page in PdfReader(path).pages)
            self.assertNotIn('Voorlopig – na te kijken', preview_text)
            self.assertNotRegex(preview_text, r'(?i)nagekeken\s+door')
        text = ''.join(p.extract_text() for p in PdfReader(paths[0]).pages)
        self.assertIn('45', text); self.assertIn('open', text.lower())
        draft = PdfReader(paths[1])
        first_page = draft.pages[0].extract_text()
        for label in ('Functioneel', 'Leesbaar', 'Programmeerconcept', 'Wiskundeconcept'):
            self.assertIn(label, first_page)
            self.assertIn(label, text)
        self.assertIn('0–18 / 18', first_page)
        draft_detail = ''.join(p.extract_text() for p in draft.pages[1:])
        self.assertIn('Nog na te kijken', draft_detail)
        self.assertNotIn('Waar verloor je punten?', draft_detail)
        self.edit('attest', 0)
        self.edit('marks', 1, '--file', str(self.workspace / 'intake/demo-marks.json'), '--checked', 'all')
        feedback = demo_feedback()
        for n in (1, 3):
            f = self.workspace / f'intake/feedback{n}.json'; write_json(f, {**feedback, 'priorities': feedback['priorities'][:n]})
            self.edit('feedback', 2 if n == 1 else 3, '--file', str(f))
            paths = self.output(f'feedback{n}', self.state())
            text = ''.join(p.extract_text() for p in PdfReader(paths[1]).pages)
            self.assertIn(feedback['priorities'][n-1]['title'], text)
        self.edit('approve', 4)
        paths = self.output('final', self.state(), True)
        card = PdfReader(paths[1])
        self.assertEqual(len(card.pages), 2)
        for path in paths:
            text = '\n'.join(page.extract_text() or '' for page in PdfReader(path).pages)
            self.assertNotRegex(text, r'(?i)nagekeken\s+door')
        detail = card.pages[1].extract_text()
        self.assertIn('Je punten per vraag', detail)
        self.assertIn('5. Batterijstatus · Functioneel', detail)
        self.assertIn('45 - 13,5 puntenverlies = 31,5 / 45.', detail)
        self.assertNotIn('Fictief voorbeeld voor de demonstratie', detail)
        copy_pdf = PdfReader(paths[2]); source = PdfReader(self.source)
        self.assertGreater(len(copy_pdf.pages), len(source.pages))
        self.assertTrue(all(set((p.extract_text() or '').strip()) <= set('123\n ') for p in copy_pdf.pages[:len(source.pages)]))
        self.assertNotIn('TECHNISCH-ALLEEN-DEMO', ''.join(p.extract_text() or '' for p in copy_pdf.pages))
        self.assertEqual(sha256_file(self.source), self.digest)

    def test_card_shows_full_correction_without_context(self):
        state = self.state()['score']
        feedback = demo_feedback()
        path = self.root / 'context.pdf'
        _feedback_card(path, self.learner, feedback, state['criteria'], state['totals'])
        text = ' '.join(page.extract_text() for page in PdfReader(path).pages)
        self.assertNotIn('Toetscontext:', text)
        self.assertIn(feedback['priorities'][0]['correction'], text)

    def test_only_points_overview_shows_unknown_legacy_context(self):
        baseline = copy.deepcopy(self.context['baseline'])
        baseline['assessment_context'] = {'export_format': 'legacy', 'syntax_feedback_level': 'unknown',
                                          'provenance': 'browser-recorded'}
        state = self.state()
        state['baseline_sha256'] = _fingerprint(baseline)
        folder = self.root / 'context-reports'; folder.mkdir()
        paths = render_reports(folder, self.source, self.learner, baseline, state)
        points, card = (' '.join(page.extract_text() for page in PdfReader(path).pages)
                        for path in paths[:2])
        self.assertIn('syntaxhulp onbekend (niet geregistreerd)', points)
        self.assertNotIn('Toetscontext:', card)

    def test_clean_card_needs_no_detail_page(self):
        criteria = self.state()['score']['criteria']
        for criterion in criteria:
            criterion['effective_points'] = criterion['effective_max']
        path = self.root / 'clean.pdf'
        _feedback_card(path, self.learner, {'strength': None, 'priorities': []}, criteria,
                       {'earned': 45, 'loss': 0, 'pending': 0, 'maximum': 45})
        card = PdfReader(path)
        self.assertEqual(len(card.pages), 1)
        self.assertIn('Je behaalde alle punten.', card.pages[0].extract_text())

    def test_mixed_card_distinguishes_loss_from_pending(self):
        criteria = self.state()['score']['criteria']
        for criterion in criteria:
            criterion['effective_points'] = criterion['effective_max']
        by_id = {criterion['criterion_id']: criterion for criterion in criteria}
        by_id['toets_3-ex01.functioneel']['effective_points'] = 0
        by_id['toets_3-ex03.functioneel']['effective_points'] = None
        path = self.root / 'mixed.pdf'
        _feedback_card(path, self.learner, {'strength': None, 'priorities': []}, criteria,
                       {'earned': 43, 'loss': 1, 'pending': 1, 'maximum': 45})
        card = PdfReader(path)
        self.assertIn('7–8 / 9', card.pages[0].extract_text())
        detail = card.pages[1].extract_text()
        self.assertIn('Korting vanaf 60 euro · Functioneel', detail)
        self.assertNotIn('Kassa: pas bedrag aan · Functioneel', detail)
        self.assertIn('45 - 1 puntenverlies = 44 maximaal.', detail)
        self.assertIn('43–44 / 45', detail)

    def test_long_work_point_flows_without_losing_text(self):
        state = self.state()['score']
        feedback = demo_feedback()
        feedback['priorities'][0]['observation'] = (
            'Bij deze grens kan je de voorwaarde stap voor stap volgen. '*135 + 'Eindcontrole zichtbaar.'
        )
        path = self.root / 'long.pdf'
        learner = {'name': 'Zoë van den Oever '*24, 'class_name': 'TEST'}
        _feedback_card(path, learner, feedback, state['criteria'], state['totals'])
        card = PdfReader(path)
        text = ' '.join(page.extract_text() for page in card.pages)
        self.assertLess(len(card.pages), 8)
        self.assertIn('Eindcontrole zichtbaar.', text)
        self.assertIn('Je punten per vraag', text)

    def test_work_point_numbers_align_with_first_title_line(self):
        state = self.state()['score']
        feedback = demo_feedback()
        titles = ('Herhaal de grens', 'Herlees de invoer\nVergelijk de waarden', 'Herwerk de uitvoer')
        for item, title in zip(feedback['priorities'], titles, strict=True):
            item['title'] = title
        path = self.root / 'aligned.pdf'
        _feedback_card(path, self.learner, feedback, state['criteria'], state['totals'])
        with pdfium.PdfDocument(path) as document:
            page = document[0]
            text = page.get_textpage()
            for number, title in enumerate(titles, 1):
                with self.subTest(number=number):
                    title_search = text.search(title.splitlines()[0])
                    title_hit = title_search.get_next()
                    title_search.close()
                    self.assertIsNotNone(title_hit)
                    left, bottom, _, top = text.get_charbox(title_hit[0])
                    title_center = (bottom + top) / 2
                    number_search = text.search(str(number))
                    centers = []
                    while hit := number_search.get_next():
                        _, bottom, right, top = text.get_charbox(hit[0])
                        if 4 < left - right < 18:
                            centers.append((bottom + top) / 2)
                    number_search.close()
                    self.assertTrue(centers)
                    self.assertLess(min(abs(y - title_center) for y in centers), 1.5)

    def test_rejects_unsafe_stale_and_changed_source(self):
        with self.assertRaises(ValueError): self.output('unapproved', self.state(), True)
        bad = copy.deepcopy(self.context['baseline']); bad['verification_safe'] = False
        folder = self.root / 'unsafe'; folder.mkdir()
        with self.assertRaises(ValueError): render_reports(folder, self.source, self.learner, bad, self.state())
        self.source.write_bytes(self.source.read_bytes() + b'changed')
        with self.assertRaises(ValueError): self.output('changed', self.state())

if __name__ == '__main__': unittest.main()


class DisplayHelperTests(unittest.TestCase):
    def test_observation_prefix_and_title(self):
        from grading.reports import QUESTION_TITLES, _observation
        self.assertEqual(_observation('Oefening 7: Je gebruikt = in de voorwaarde.'), 'Je gebruikt = in de voorwaarde.')
        self.assertEqual(_observation('Je gebruikt = in de voorwaarde.'), 'Je gebruikt = in de voorwaarde.')
        self.assertNotIn('...', QUESTION_TITLES['toets_3-ex01'])
