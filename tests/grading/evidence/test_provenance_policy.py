import unittest

from grading.evidence_policy import is_learner_evidence
from grading.proposals import validate_assessment_context


class ProvenancePolicyTests(unittest.TestCase):
    def test_legacy_guidance_is_not_reused_as_strength_or_mark_evidence(self):
        for quote in ('Syntaxfout: ontbrekende waarde', 'Fout: onbekende variabele',
                      'Controleer je code.\nJe code is nog niet uitgevoerd; de testcases zijn nog niet gestart.'):
            item = {'kind': 'console', 'state': 'present', 'quote': quote}
            self.assertFalse(is_learner_evidence(item))
            self.assertTrue(is_learner_evidence({**item, 'origin': 'learner'}))
        self.assertTrue(is_learner_evidence({'kind': 'console', 'state': 'present', 'quote': 'Warm.'}))

    def test_context_cannot_claim_a_known_help_level_without_its_export_metadata(self):
        for format_, level in [('legacy', 'full'), ('legacy', 'minimal')]:
            with self.assertRaisesRegex(ValueError, 'inconsistent'):
                validate_assessment_context({'export_format': format_, 'syntax_feedback_level': level,
                                             'provenance': 'browser-recorded'})
        validate_assessment_context({'export_format': 'timed-jspdf-v2', 'syntax_feedback_level': 'unknown',
                                     'provenance': 'browser-recorded'})
