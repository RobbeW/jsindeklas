"""Synthetic checks for LMS zip import and roster display names (fictional names only)."""
import io
import json
import os
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from reportlab.pdfgen import canvas

from grading.roster import add_display_names, display_name, import_lms, name_match


def _pdf(name, klass):
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer)
    page.drawString(72, 760, f'Naam: {name}')
    page.drawString(72, 740, f'Klas: {klass}')
    page.save()
    return buffer.getvalue()


class RosterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.workspace = self.root / 'ws'
        (self.workspace / 'intake').mkdir(parents=True)
        (self.workspace / 'submissions').mkdir()
        self.zip = self.root / 'lms.zip'
        with zipfile.ZipFile(self.zip, 'w') as archive:
            archive.writestr('Toets/TEST1/Peeters Fien/Fien_Toets.pdf', _pdf('fien peeters', '1tst'))
            archive.writestr('Toets/TEST1/Van Acker Jo/Jo_Toets.pdf', _pdf('Jo Van Acker', 'TEST1'))
            archive.writestr('Toets/TEST1/Maes Lien/Lien_Toets.pdf', _pdf('Lotte Maes', 'TEST1'))
            archive.writestr('Toets/TEST1/Smet Bo/a.pdf', _pdf('Bo Smet', 'TEST1'))
            archive.writestr('Toets/TEST1/Smet Bo/b.pdf', _pdf('Bo Smet', 'TEST1'))
            archive.writestr('Toets/ANDERE/Claes Kim/Kim.pdf', _pdf('Kim Claes', 'ANDERE'))

    def tearDown(self):
        for path in self.workspace.rglob('*.pdf'):
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        self.tmp.cleanup()

    def test_display_name_keeps_accents_and_fixes_lowercase(self):
        self.assertEqual(display_name('fien peeters', 'Peeters Fien'), 'Fien Peeters')
        self.assertEqual(display_name('Amélie Démo', 'Demo Amelie'), 'Amélie Démo')
        self.assertEqual(display_name('jo van acker', 'Van Acker Jo'), 'Jo Van Acker')
        self.assertIsNone(display_name('Lotte Maes', 'Maes Lien'))
        self.assertEqual(name_match('Lotte Maes', 'Maes Lien'), 'partial')

    def test_import_extracts_one_class_read_only_and_reports_problems(self):
        rows = import_lms(self.workspace, self.zip, 'TEST1', 'batch-1')
        status = {row['folder']: row['status'] for row in rows}
        self.assertEqual(status, {'Peeters Fien': 'match', 'Van Acker Jo': 'match',
                                  'Maes Lien': 'partial', 'Smet Bo': 'meerdere-pdfs'})
        manifest = json.loads((self.workspace / 'intake/manifest.json').read_text())
        entries = {e['roster_id']: e for e in manifest['entries']}
        self.assertEqual(set(entries), {'test1-peeters-fien', 'test1-van-acker-jo'})
        fien = entries['test1-peeters-fien']
        self.assertEqual((fien['name'], fien['class_name']), ('fien peeters', '1tst'))
        self.assertEqual((fien['display_name'], fien['display_class']), ('Fien Peeters', 'TEST1'))
        source = self.workspace / 'submissions' / fien['source']
        self.assertFalse(os.access(source, os.W_OK))
        self.assertFalse(any('ANDERE' in e['source'] for e in manifest['entries']))
        with self.assertRaises(ValueError):
            import_lms(self.workspace, self.zip, 'TEST1', 'batch-2')

    def test_add_display_names_fills_existing_entries(self):
        (self.workspace / 'intake/manifest.json').write_text(json.dumps({'entries': [
            {'roster_id': 'x', 'class_id': 'TEST1', 'name': 'fien peeters', 'class_name': '1tst',
             'assessment_id': 'toets_3', 'attempt_slot': 'eerste', 'source': 'b/TEST1/Peeters Fien/f.pdf'}]}))
        self.assertEqual(add_display_names(self.workspace), 1)
        entry = json.loads((self.workspace / 'intake/manifest.json').read_text())['entries'][0]
        self.assertEqual((entry['display_name'], entry['display_class']), ('Fien Peeters', 'TEST1'))
        self.assertEqual(add_display_names(self.workspace), 0)


if __name__ == '__main__':
    unittest.main()
