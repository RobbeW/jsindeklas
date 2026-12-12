"""Contract rules C5 (round 2 due), C6 (stratified and blind sampling) and C7 (one round 2)."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from grading import panel, review_store, sampling, workflow
from grading.common import read_json, write_json
from tests.grading.demo import create_demo, demo_marks
from tests.grading.test_classwork import cli
from tests.grading.test_panel import answer, set_margin

FIXTURES = Path(__file__).parent / 'fixtures'
DISSENT = 'De drie adviezen missen de grens bij exact zestig.'


class VectorTests(unittest.TestCase):
    def test_shared_vectors(self):
        vectors = read_json(FIXTURES / 'stratified_vectors.json')
        self.assertEqual(list(sampling.CUTS), vectors['cuts'])
        self.assertEqual(list(sampling.BANDS), vectors['bands'])
        for case in vectors['cases']:
            with self.subTest(case['name']):
                size = case['sample_size'] or sampling.default_sample_size(len(case['totals']))
                self.assertEqual(size, case['effective_sample_size'])
                chosen, details = sampling.score_bands(case['totals'], size, case['seed'])
                expected = case['expected']
                self.assertEqual(sorted(chosen), expected['chosen'])
                self.assertEqual(details['membership'], expected['membership'])
                self.assertEqual(details['bands'], expected['bands'])
                self.assertEqual(details['mean'], expected['mean'])
                self.assertEqual(details['population_sd'], expected['population_sd'])

    def test_focus_questions_and_blind_focus(self):
        classes = {f's{i}': {'q1': 'unanimous', 'q2': 'major' if i < 3 else 'unanimous', 'q3': 'disputed' if i < 2 else 'unanimous'}
                   for i in range(10)}
        self.assertEqual(sampling.focus_questions(classes), ['q2', 'q3'])
        self.assertEqual(sampling.focus_questions({'a': {'q2': 'unanimous', 'q1': 'unanimous'}}), ['q1', 'q2'])  # ties by id
        full = {(sid, 'q2'): int(sid[1:]) % 2 == 0 for sid in classes}
        picks = sampling.blind_focus(classes, full, {'s9'}, ['q2'], 4, 'v1')
        chosen = sorted(picks)
        self.assertEqual(len(chosen), 4)
        self.assertTrue(all(picks[sid] == ['q2'] for sid in chosen))
        self.assertTrue(set(chosen).isdisjoint({'s0', 's1', 's2', 's9'}))        # major cases and excluded students stay out
        self.assertEqual(sum(full[sid, 'q2'] for sid in chosen), 2)               # alternates full and not-full
        self.assertEqual(picks, sampling.blind_focus(classes, full, {'s9'}, ['q2'], 4, 'v1'))
        self.assertEqual(sampling.blind_focus(classes, full, set(), ['q2'], 0, 'v1'), {})


class Round2Base(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.w = Path(temp.name) / 'test'
        create_demo(self.w)
        row, = workflow.intake(self.w)
        self.sid = row['submission_id']
        write_json(self.w / 'drafts' / self.sid / 'marks.json', demo_marks())

    def draft(self):
        self.assertEqual(cli(self.w, 'draft-class', '--class', 'demo-class', '--drafts', str(self.w / 'drafts'))[0], 0)

    def state(self):
        return panel.classwork._state(self.w, self.sid)

    def round1(self, flags=(), director_changes=()):
        folder, _, _ = panel.prepare(self.w, self.sid, flags=list(flags))
        for role, actor in (('laag', 'a1'), ('midden', 'b1'), ('hoog', 'c1')):
            answer(folder, None, role, actor)
        answer(folder, None, 'director', 'd1', director_changes)
        director = read_json(folder / 'director.json')
        for decision in director['questions'].values():
            decision['dissent'] = DISSENT
        write_json(folder / 'director.json', director)
        return panel.apply(self.w, folder.name)

    def round2(self, flags=(), changes=()):
        folder, _, _ = panel.prepare(self.w, self.sid, flags=list(flags), second=True)
        for role, actor in (('laag', 'a2'), ('midden', 'b2'), ('hoog', 'c2'), ('codirector', 'd2')):
            answer(folder, None, role, actor, changes if role == 'codirector' else ())
        reply = read_json(folder / 'codirector.json')
        for decision in reply['questions'].values():
            decision['dissent'] = DISSENT
        write_json(folder / 'codirector.json', reply)
        return folder, panel.apply(self.w, folder.name)

    def major_round1(self):
        """Round 1 whose Director leaves the graders' range on ex01 (a major case)."""
        return self.round1(['toets_3-ex02'], {('toets_3-ex01', 'wiskundeconcept'): 1})

    def write_sample(self, chosen=(), focus=None):
        write_json(self.w / 'panel' / 'sample-demo-class.json', {
            'format': sampling.FORMAT, 'class_id': 'demo-class', 'chosen': list(chosen), 'focus': focus or {}})


class SampleTests(Round2Base):
    def test_pending_totals_refuse(self):
        workflow.prepare(self.w, self.sid, None)
        status, _, err = cli(self.w, 'panel-sample', '--class', 'demo-class')
        self.assertEqual(status, 1)
        self.assertIn('open punten', err)
        self.assertFalse((self.w / 'panel' / 'sample-demo-class.json').exists())

    def test_draw_refuse_redraw_and_replace(self):
        self.draft()
        status, out, err = cli(self.w, 'panel-sample', '--class', 'demo-class')
        self.assertEqual(status, 0, err)
        path = self.w / 'panel' / 'sample-demo-class.json'
        record = read_json(path)
        self.assertEqual(record['chosen'], [self.sid])
        self.assertEqual((record['seed'], record['sample_size']), ('v1', 1))
        self.assertEqual(set(record), {'format', 'class_id', 'seed', 'sample_size', 'mean', 'population_sd', 'bands', 'membership',
                                       'chosen', 'revisions', 'per_question', 'focus_questions', 'focus'})
        self.assertEqual(record['revisions'], {self.sid: self.state()[1]['revision']})
        before = path.read_bytes()
        status, _, err = cli(self.w, 'panel-sample', '--class', 'demo-class')
        self.assertEqual((status, path.read_bytes()), (1, before))
        self.assertIn('--replace', err)
        status, _, err = cli(self.w, 'panel-sample', '--class', 'demo-class', '--replace', '--reason', 'kort')
        self.assertEqual(status, 1)
        self.assertEqual(path.read_bytes(), before)
        status, _, err = cli(self.w, 'panel-sample', '--class', 'demo-class', '--seed', 'v2', '--replace',
                             '--reason', 'Nieuwe zaad na correctie van de punten')
        self.assertEqual(status, 0, err)
        archives = [p for p in path.parent.glob('sample-demo-class-*.json')]
        self.assertEqual(len(archives), 1)
        self.assertEqual(archives[0].read_bytes(), before)
        self.assertEqual(read_json(path)['seed'], 'v2')
        self.assertIn('Nieuwe zaad', read_json(path)['replaced']['reason'])
        self.assertEqual(sampling.load(self.w, self.sid), {'chosen': True, 'focus': []})   # the archive is ignored
        self.assertEqual(cli(self.w, 'panel-sample', '--class', 'demo-class', '--sample-size', '3', '--replace',
                             '--reason', 'Te grote steekproef proberen')[0], 1)


class DueTests(Round2Base):
    def reasons(self):
        return panel.round2_reasons(self.w, self.state()[1])

    def test_none(self):
        self.draft()
        self.assertEqual(self.reasons(), [])
        self.assertEqual(self.round1(['toets_3-ex02'])['panel']['classes']['toets_3-ex01'], 'unanimous')
        self.assertEqual(self.reasons(), [])
        self.assertEqual(review_store.approval_blockers(self.state()[1]), [])

    def test_at_risk_after_round_one(self):
        set_margin(self.w, 15)
        self.draft()
        self.assertEqual(self.reasons(), [])                      # no round-1 receipt yet
        self.round1()
        self.assertEqual(len(self.reasons()), 1)
        self.assertIn('risico', self.reasons()[0])

    def test_major(self):
        self.draft()
        self.major_round1()
        self.assertEqual(self.reasons(), ['ronde 1 had een groot meningsverschil bij toets_3-ex01'])

    def test_sampled_and_focus(self):
        self.draft()
        self.write_sample(chosen=[self.sid])
        self.assertEqual(self.reasons(), ['getrokken in de gelaagde steekproef'])
        self.write_sample(focus={self.sid: ['toets_3-ex02']})
        self.assertEqual(self.reasons(), ['blinde steekproef van eenduidige gevallen bij toets_3-ex02'])
        self.write_sample(chosen=['someone-else'], focus={'someone-else': ['toets_3-ex02']})
        self.assertEqual(self.reasons(), [])

    def test_sampled_student_gets_full_round_one_then_round_two(self):
        self.draft()
        self.write_sample(chosen=[self.sid])
        status, out, _ = cli(self.w, 'panel', '--submission', self.sid)
        self.assertIn('ronde 2 verplicht', out)
        first, _, _ = panel.prepare(self.w, self.sid)
        everything = set(read_json(first / 'packet.json')['questions'])
        self.assertGreater(len(everything), 5)
        self.round1()
        self.assertTrue(self.state()[1]['panel']['full'])
        folder, _, _ = panel.prepare(self.w, self.sid, second=True)
        self.assertEqual(set(read_json(folder / 'packet.json')['questions']), everything)

    def test_focus_scope_is_the_focus_question(self):
        self.draft()
        self.round1(['toets_3-ex02'])
        self.write_sample(focus={self.sid: ['toets_3-ex02']})
        folder, _, _ = panel.prepare(self.w, self.sid, second=True)
        self.assertEqual(set(read_json(folder / 'packet.json')['questions']), {'toets_3-ex02'})
        folder, _, _ = panel.prepare(self.w, self.sid, flags=['toets_3-ex03'], second=True)
        self.assertEqual(set(read_json(folder / 'packet.json')['questions']), {'toets_3-ex02', 'toets_3-ex03'})


class BlindRound2Tests(Round2Base):
    def test_packet_is_blind_and_context_holds_decision_and_draft(self):
        self.draft()
        self.major_round1()
        folder, _, _ = panel.prepare(self.w, self.sid, second=True)
        text = (folder / 'packet.json').read_text(encoding='utf-8')
        packet = read_json(folder / 'packet.json')
        self.assertEqual(set(packet), {'case', 'questions', 'criteria'})
        for forbidden in ('draft', 'director', 'round1', 'decision', 'Fictieve controle', 'dissent', 'first_case', DISSENT):
            self.assertNotIn(forbidden, text)
        self.assertFalse((folder / 'director-context.json').exists())
        context = read_json(folder / 'codirector-context.json')
        self.assertEqual(context['case'], packet['case'])
        self.assertEqual(context['draft']['toets_3-ex01']['wiskundeconcept'], 1)   # the round-1 result
        self.assertEqual(context['round1']['decision']['toets_3-ex01']['points']['wiskundeconcept'], 1)
        self.assertEqual(context['round1']['decision']['toets_3-ex01']['dissent'], DISSENT)
        self.assertEqual(context['round1']['classes']['toets_3-ex01'], 'major')
        self.assertEqual(read_json(folder / 'template.json')['questions'].keys(), packet['questions'].keys())

    def test_case_id_covers_codirector_context(self):
        self.draft()
        self.major_round1()
        context, snapshot = self.state()
        first = panel.packet(self.w, self.sid, context, snapshot, 50.0, [], True)
        # Another round-1 decision (same files for the graders) gives another case.
        audit_path = next((self.w / 'panel' / snapshot['panel']['case']).glob('audit-*.json'))
        audit = original = read_json(audit_path)
        audit = read_json(audit_path)
        audit['replies'][-1]['questions']['toets_3-ex01']['reason'] = 'Een andere motivering.'
        write_json(audit_path, audit)
        with self.assertRaisesRegex(ValueError, 'Gewijzigd advies'):
            panel.packet(self.w, self.sid, context, snapshot, 50.0, [], True)
        write_json(audit_path, original)
        folder, _, _ = panel.prepare(self.w, self.sid, second=True)
        self.assertEqual(folder.name, first[0]['case'])
        for role, actor in (('laag', 'a2'), ('midden', 'b2'), ('hoog', 'c2'), ('codirector', 'd2')):
            answer(folder, None, role, actor)
        changed = read_json(folder / 'codirector-context.json')
        changed['round1']['decision']['toets_3-ex01']['reason'] = 'Verzonnen.'
        write_json(folder / 'codirector-context.json', changed)
        with self.assertRaisesRegex(ValueError, 'Verouderd'):
            panel.apply(self.w, folder.name)


class CapAndBlockerTests(Round2Base):
    def test_blockers_then_apply_clears_and_cap(self):
        self.draft()
        self.major_round1()
        _, snapshot = self.state()
        context, _ = self.state()
        for action, payload in (('approve', {}),):
            with self.assertRaisesRegex(ValueError, 'Ronde 2'):
                review_store.mutate(context['state_path'], context['baseline'], context['rubric'], snapshot['revision'],
                                    'Leerkracht', 'Proef', action, payload)
        status, out, _ = cli(self.w, 'finalise-class', '--class', 'demo-class', '--actor', 'Leerkracht', '--reason', 'Proef')
        self.assertIn('Ronde 2', out)
        status, _, err = cli(self.w, 'approve-unreviewed', '--submission', self.sid, '--confirmed-by', 'Demo Leerkracht',
                             '--reason', 'Op uitdrukkelijke instructie')
        self.assertEqual(status, 1)
        self.assertIn('Ronde 2', err)
        page = Path(cli(self.w, 'review-page', '--class', 'demo-class')[1]).read_text(encoding='utf-8')
        self.assertIn('ronde 2 verplicht', page)
        self.assertIn('ronde 2 verplicht', Path(cli(self.w, 'overview')[1]).read_text(encoding='utf-8-sig'))
        folder, applied = self.round2()
        self.assertEqual(applied['panel']['round'], 2)
        self.assertEqual(applied['history'][-1]['actor'], 'd2')
        self.assertIsNone(applied['approval'])
        self.assertEqual(len(applied['round2']), 1)
        self.assertEqual(review_store.approval_blockers(applied), [])
        # C7: no second round 2, also not after the marks changed and round 1 ran again.
        status, _, err = cli(self.w, 'panel-second', self.sid)
        self.assertEqual(status, 1)
        self.assertIn('tweede ronde', err)
        context, snapshot = self.state()
        marks = [dict(m, points=0) if m['criterion_id'] == 'toets_3-ex02.functioneel' else m for m in snapshot['marks']]
        review_store.mutate(context['state_path'], context['baseline'], context['rubric'], snapshot['revision'],
                            'Leerkracht', 'Aangepast', 'marks', {'marks': marks, 'checked_ids': []})
        _, changed = self.state()
        self.assertNotIn('panel', changed)
        self.assertEqual(len(changed['round2']), 1)
        self.assertEqual(review_store.approval_blockers(changed), [])
        with self.assertRaisesRegex(ValueError, 'tweede ronde'):
            panel.prepare(self.w, self.sid, second=True)
        status, _, err = cli(self.w, 'approve-unreviewed', '--submission', self.sid, '--confirmed-by', 'Demo Leerkracht',
                             '--reason', 'Op uitdrukkelijke instructie')
        self.assertEqual(status, 0, err)

    def test_waiver(self):
        self.draft()
        self.assertEqual(cli(self.w, 'panel-waive', '--submission', self.sid, '--confirmed-by', 'Demo Leerkracht',
                             '--reason', 'Niets verplicht hier')[0], 1)        # nothing due
        self.major_round1()
        waive = ('panel-waive', '--submission', self.sid, '--confirmed-by', 'Demo Leerkracht')
        self.assertEqual(cli(self.w, *waive, '--reason', 'kort')[0], 1)
        self.assertTrue(review_store.approval_blockers(self.state()[1]))
        status, out, err = cli(self.w, *waive, '--reason', 'Leerkracht las de code zelf na')
        self.assertEqual(status, 0, err)
        _, snapshot = self.state()
        entry = snapshot['round2_waivers'][0]
        self.assertEqual((entry['confirmed_by'], entry['reasons']),
                         ('Demo Leerkracht', ['ronde 1 had een groot meningsverschil bij toets_3-ex01']))
        self.assertEqual(snapshot['history'][-1]['action'], 'round2-waive')
        self.assertEqual(review_store.approval_blockers(snapshot), [])
        self.assertEqual(cli(self.w, *waive, '--reason', 'Nog een keer vrijstellen')[0], 1)   # never rewritten
        self.assertEqual(len(self.state()[1]['round2_waivers']), 1)
        status, out, err = cli(self.w, 'finalise-class', '--class', 'demo-class', '--actor', 'Leerkracht', '--reason', 'Proef',
                               '--attest')
        self.assertNotIn('Ronde 2', out)

    def test_sample_blocks_approval(self):
        self.draft()
        self.write_sample(chosen=[self.sid])
        _, snapshot = self.state()
        self.assertEqual(review_store.approval_blockers(snapshot), [])     # the state alone does not know the sample
        self.assertIn('steekproef', panel.round2_open(self.w, snapshot)[0])
        for command in (('approve-unreviewed', '--submission', self.sid, '--confirmed-by', 'Demo Leerkracht',
                         '--reason', 'Op uitdrukkelijke instructie'),):
            status, _, err = cli(self.w, *command)
            self.assertEqual(status, 1)
            self.assertIn('Ronde 2', err)
        status, out, _ = cli(self.w, 'finalise-class', '--class', 'demo-class', '--actor', 'Leerkracht', '--reason', 'Proef')
        self.assertIn('Ronde 2', out)
        self.assertIn('ronde 2 verplicht', Path(cli(self.w, 'overview')[1]).read_text(encoding='utf-8-sig'))


if __name__ == '__main__':
    unittest.main()
