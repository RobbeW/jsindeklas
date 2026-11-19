"""Synthetic checks for the advisory scenario sandbox (no pupil material)."""
import shutil
import unittest

from grading.scenarios import outputs_match, run_jobs, starter_inputs

STRICT = {'case': 'strict', 'punctuation': 'strict', 'whitespace': 'strict', 'numeric_tolerance': 0}
LENIENT = {'case': 'lenient', 'punctuation': 'lenient', 'whitespace': 'lenient', 'numeric_tolerance': 1e-9}
STARTER = "// Laat deze invoervariabelen en hun namen staan.\nvar bedrag = 64;\n\n// Schrijf hieronder je code.\n"


@unittest.skipUnless(shutil.which('node'), 'Node.js ontbreekt')
class SandboxTests(unittest.TestCase):
    def run_one(self, code, value=60):
        inputs = starter_inputs(STARTER, {'bedrag': value})
        return run_jobs([{'id': 'x', 'code': code, 'variables': {'bedrag': value}, 'inputs': inputs}])['x']

    def test_restores_removed_input_and_replaces_value(self):
        result = self.run_one('if (bedrag >= 60) {\n  console.log("Korting toegepast.");\n}')
        self.assertEqual((result['status'], result['stdout']), ('ok', 'Korting toegepast.'))
        self.assertEqual(self.run_one('var bedrag = 64;\nconsole.log(bedrag);', 59)['stdout'], '59')

    def test_block_level_var_is_not_an_input_declaration(self):
        result = self.run_one('if (bedrag >= 60) {\nvar bedrag = bedrag * 0.9;\n}\nconsole.log(bedrag);', 64)
        self.assertEqual(result['status'], 'ok')
        self.assertTrue(outputs_match(result['stdout'], '57.6', LENIENT))

    def test_isolation(self):
        for code in ('var p = console.log.constructor("return process")();',
                     'var p = this.constructor.constructor("return process")();',
                     'require("fs");', 'eval("1")'):
            self.assertEqual(self.run_one(code)['status'], 'runtime', code)
        self.assertEqual(self.run_one('console.log(typeof process, typeof require);')['stdout'], 'undefined undefined')
        self.assertEqual(self.run_one('while (true) {}')['status'], 'timeout')
        self.assertEqual(self.run_one('if (bedrag => 60);\n{ x }\nelse { }')['status'], 'syntax')


class MatchingTests(unittest.TestCase):
    def test_strict_and_lenient(self):
        self.assertTrue(outputs_match('Korting toegepast.\n', 'Korting toegepast.', STRICT))
        self.assertFalse(outputs_match('korting toegepast', 'Korting toegepast.', STRICT))
        self.assertTrue(outputs_match(' korting  toegepast', 'Korting toegepast.', LENIENT))
        self.assertFalse(outputs_match('Korting toegepas.', 'Korting toegepast.', LENIENT))
        self.assertTrue(outputs_match('Nieuw bedrag:61.949999999999996', 'Nieuw bedrag: 61.95', LENIENT))
        self.assertFalse(outputs_match('Nieuw bedrag: 61.9', 'Nieuw bedrag: 61.95', LENIENT))
        self.assertFalse(outputs_match('', 'Stilstand.', LENIENT))
        self.assertTrue(outputs_match('', '', STRICT))


if __name__ == '__main__':
    unittest.main()
