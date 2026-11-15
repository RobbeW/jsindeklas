"""Run every synthetic grading test, including namespace subdirectories."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if __name__ == '__main__':
    modules = ['.'.join(path.relative_to(ROOT).with_suffix('').parts)
               for path in sorted((ROOT / 'tests/grading').rglob('test_*.py'))]
    suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(not result.wasSuccessful())
