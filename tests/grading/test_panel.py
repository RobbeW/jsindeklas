"""Panel opinions cannot approve grades or replace unrelated marks."""
import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from grading import agreement, panel, review_store, workflow
from grading.common import read_json, sha256_file, write_json
from tests.grading import demo
from tests.grading.demo import create_demo, demo_marks
from tests.grading.test_classwork import cli


def at_risk_snapshot(earned, pending=0, maximum=50, pass_percent=50, **extra):
    return {'score': {'criteria': [], 'totals': {'maximum': maximum, 'earned': earned, 'pending': pending}},
            'pass_percent': pass_percent, 'approval': None, **extra}


def set_margin(workspace, margin):
    path = workspace / 'rubrics' / 'demo.yaml'
    rubric = read_json(path)
    rubric['review_margin'] = margin
    write_json(path, rubric)
    write_json(workspace / 'rubrics' / 'demo.yaml.calibration.json', {
        'gate': 'D02', 'status': 'accepted', 'rubric_sha256': sha256_file(path), 'scope': 'synthetic-only'})


def answer(folder, packet, role, actor, changes=()):
    context_path = folder / 'codirector-context.json'
    context = read_json(context_path if context_path.exists() else folder / 'director-context.json')
    reply = read_json(folder / 'template.json')
    reply['actor'] = actor
    for key, decision in reply['questions'].items():
        decision.update(points=dict(context['draft'][key]), reason='Fictieve controle.')
    for (key, name), value in dict(changes).items():
        reply['questions'][key]['points'][name] = value
    write_json(folder / f'{role}.json', reply)
    return reply


class AgreementTests(unittest.TestCase):
    levels = {'a': [0, 0.5, 1], 'b': [0, 1, 2]}

    def classify(self, laag, midden, hoog, director):
        return agreement.classify(self.levels, {'laag': laag, 'midden': midden, 'hoog': hoog}, director)

    def test_classes(self):
        same = {'a': 0.5, 'b': 1}
        self.assertEqual(self.classify(same, same, same, same), 'unanimous')
        self.assertEqual(self.classify(same, same, {'a': 1, 'b': 1}, same), 'disputed')
        self.assertEqual(self.classify(same, same, {'a': 1, 'b': 1}, {'a': 1, 'b': 1}), 'disputed')
        self.assertEqual(self.classify(same, same, {'a': 0.5, 'b': 2}, same), 'disputed')
        self.assertEqual(self.classify(same, {'a': 0, 'b': 1}, {'a': 1, 'b': 1}, same), 'major')
        self.assertEqual(self.classify(same, same, same, {'a': 1, 'b': 1}), 'major')
        self.assertEqual(self.classify(same, same, {'a': 0.5, 'b': 2}, {'a': 0.5, 'b': 0}), 'major')
        self.assertEqual(self.classify(same, same, None, same), 'major')
        self.assertEqual(self.classify(same, same, {'a': 0.7, 'b': 1}, same), 'major')

    def test_spread_counts_allowed_levels_not_points(self):
        levels = {'a': [0, 1, 5]}
        classify = lambda x, y, z, d: agreement.classify(levels, {'laag': {'a': x}, 'midden': {'a': y}, 'hoog': {'a': z}}, {'a': d})
        self.assertEqual(classify(1, 1, 5, 5), 'disputed')
        self.assertEqual(classify(0, 1, 5, 1), 'major')


class AtRiskTests(unittest.TestCase):
    def test_boundaries(self):
        risk = lambda earned, **kw: review_store.at_risk(at_risk_snapshot(earned, **kw))
        self.assertTrue(risk(20))        # below the pass mark
        self.assertTrue(risk(24))        # pass - margin
        self.assertTrue(risk(25))
        self.assertTrue(risk(26))        # exactly pass + margin
        self.assertFalse(risk(26.5))     # pass + margin + 0.5
        self.assertFalse(risk(10, pending=1))
        self.assertTrue(risk(27, review_margin=2))
        self.assertFalse(risk(27.5, review_margin=2))
        self.assertFalse(risk(26.5, review_margin=0.5, pass_percent=50))
        self.assertTrue(risk(25, review_margin=0))
        self.assertFalse(risk(25.5, review_margin=0))
        self.assertTrue(review_store.below_pass(at_risk_snapshot(24)))

    def test_needs_panel_follows_at_risk(self):
        self.assertTrue(review_store.needs_panel(at_risk_snapshot(26)))
        self.assertFalse(review_store.needs_panel(at_risk_snapshot(26, panel={'full': True})))
        self.assertFalse(review_store.needs_panel(at_risk_snapshot(30)))
        self.assertEqual(review_store.round2_blockers(at_risk_snapshot(30)), [])

    def test_threshold(self):
        snapshot = at_risk_snapshot(25, criteria=None)
        self.assertTrue(panel.select_questions(snapshot, 50, [])[1])  # within the margin
        snapshot['score']['totals'].update(earned=40)
        self.assertFalse(panel.select_questions(snapshot, 50, [])[1])
        self.assertTrue(panel.select_questions(snapshot, 90, [])[1])
        snapshot['score']['totals'].update(earned=24.5, pending=1)
        self.assertFalse(panel.select_questions(snapshot, 50, [])[1])

    def test_margin_from_rubric(self):
        with TemporaryDirectory() as tmp:
            w = Path(tmp) / 'test'
            create_demo(w)
            row, = workflow.intake(w)
            context = workflow.prepare(w, row['submission_id'], None) and workflow.review_context(w, row['submission_id'], None)
            load = lambda rubric: review_store.load_review(Path(tmp) / 'state.json', context['baseline'], rubric)
            self.assertEqual(load(context['rubric'])['review_margin'], 1)
            self.assertEqual(load(dict(context['rubric'], review_margin=2.5))['review_margin'], 2.5)
            for bad in (-1, 'x', None, True):
                with self.assertRaisesRegex(ValueError, 'reviewmarge'):
                    load(dict(context['rubric'], review_margin=bad))


class ScrubberTests(unittest.TestCase):
    def test_names_emails_usernames(self):
        with TemporaryDirectory() as tmp:
            w = Path(tmp) / 'test'
            create_demo(w)
            manifest = read_json(w / 'intake' / 'manifest.json')
            manifest['entries'][0].update(username='dlee2024', display_name='Demo Leerling')
            write_json(w / 'intake' / 'manifest.json', manifest)
            scrub = panel.submission_scrubber(w)
            code = ('// Demo Leerling 2A\nvar mail = "demo.leerling@school.be";\n'
                    'var gebruiker = "dlee2024"; var x = Math.max(1, 2); var naam = "leerling";\nvar demoleerling = 1;')
            cleaned, hits = scrub(code)
            for secret in ('Demo', 'Leerling', 'leerling', 'school.be', 'dlee2024', 'demoleerling'):
                self.assertNotIn(secret, cleaned)
            self.assertIn('Math.max(1, 2)', cleaned)
            self.assertIn('[naam]', cleaned)
            self.assertGreaterEqual(hits, 6)
            self.assertEqual(scrub('var punten = 3;'), ('var punten = 3;', 0))

    def test_name_that_is_also_an_identifier(self):
        with TemporaryDirectory() as tmp:
            w = Path(tmp) / 'test'
            create_demo(w)
            manifest = read_json(w / 'intake' / 'manifest.json')
            manifest['entries'][0].update(display_name='Max Peeters')
            write_json(w / 'intake' / 'manifest.json', manifest)
            scrub = panel.submission_scrubber(w)
            cleaned, _ = scrub('// door max peeters\nlet max = grootste(max, 3); console.log("Max was hier", `max ${max}`);')
            self.assertIn('let max = grootste(max, 3);', cleaned)
            self.assertIn('${max}', cleaned)
            self.assertNotIn('peeters', cleaned.lower())
            self.assertNotIn('Max was', cleaned)
            self.assertIn('// door [naam] [naam]', cleaned)

    def test_packet_code_is_scrubbed(self):
        with TemporaryDirectory() as tmp:
            w = Path(tmp) / 'test'
            original = list(demo.ANSWERS)
            demo.ANSWERS[0] = ('// Demo Leerling demo.leerling@school.be\n' + original[0][0], original[0][1])
            try:
                create_demo(w)
            finally:
                demo.ANSWERS[:] = original
            row, = workflow.intake(w)
            sid = row['submission_id']
            write_json(w / 'drafts' / sid / 'marks.json', demo_marks())
            self.assertEqual(cli(w, 'draft-class', '--class', 'demo-class', '--drafts', str(w / 'drafts'))[0], 0)
            folder, _, _ = panel.prepare(w, sid, flags=['toets_3-ex01'])
            text = (folder / 'packet.json').read_text(encoding='utf-8') + (folder / 'director-context.json').read_text(encoding='utf-8')
            for secret in ('Demo', 'Leerling', 'school.be'):
                self.assertNotIn(secret, text)


class PanelTests(unittest.TestCase):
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

    def test_blind_packet_and_director_context(self):
        self.draft()
        folder, below, manual = panel.prepare(self.w, self.sid, flags=['toets_3-ex02'])
        self.assertFalse(below)
        packet = read_json(folder / 'packet.json')
        self.assertEqual(set(packet), {'case', 'questions', 'criteria'})
        self.assertIn('toets_3-ex01', packet['questions'])
        self.assertIn('toets_3-ex02', packet['questions'])
        self.assertNotIn('toets_3-ex08', packet['questions'])
        self.assertNotIn('Demo Leerling', str(packet))
        for item in packet['questions'].values():
            self.assertNotIn('draft', item)
        self.assertNotIn('draft', (folder / 'packet.json').read_text(encoding='utf-8'))
        context = read_json(folder / 'director-context.json')
        self.assertEqual(context['case'], packet['case'])
        self.assertEqual(context['draft']['toets_3-ex01']['wiskundeconcept'], 0.5)
        self.assertEqual(set(context['draft']), set(packet['questions']))
        template = read_json(folder / 'template.json')
        self.assertEqual(template['questions']['toets_3-ex01']['dissent'], '')

    def test_case_id_covers_director_context(self):
        self.draft()
        ctx, snapshot = panel.classwork._state(self.w, self.sid)
        first = panel.packet(self.w, self.sid, ctx, snapshot, 50.0, ['toets_3-ex02'])
        changed = copy.deepcopy(snapshot)
        for criterion in changed['score']['criteria']:
            if criterion['criterion_id'] == 'toets_3-ex02.leesbaar':
                criterion['effective_points'] = 0
        second = panel.packet(self.w, self.sid, ctx, changed, 50.0, ['toets_3-ex02'])
        self.assertEqual({k: v for k, v in first[0].items() if k != 'case'}, {k: v for k, v in second[0].items() if k != 'case'})
        self.assertNotEqual(first[1], second[1])
        self.assertNotEqual(first[0]['case'], second[0]['case'])

    def test_apply_refuses_changed_director_context(self):
        self.draft()
        folder, _, _ = panel.prepare(self.w, self.sid, flags=['toets_3-ex02'])
        for role, actor in (('laag', 'a'), ('midden', 'b'), ('hoog', 'c'), ('director', 'd')):
            answer(folder, None, role, actor)
        context = read_json(folder / 'director-context.json')
        context['draft']['toets_3-ex02']['leesbaar'] = 0
        write_json(folder / 'director-context.json', context)
        with self.assertRaisesRegex(ValueError, 'Verouderd'):
            panel.apply(self.w, folder.name)

    def test_director_ladder_and_dissent(self):
        self.draft()
        folder, below, manual = panel.prepare(self.w, self.sid, flags=['toets_3-ex02'])
        case = folder.name
        self.assertEqual(cli(self.w, 'panel', '--class', 'demo-class')[0], 0)
        marks = demo_marks()
        answer(folder, None, 'laag', 'reviewer-laag')
        answer(folder, None, 'midden', 'reviewer-midden')
        answer(folder, None, 'director', 'director', {('toets_3-ex01', 'wiskundeconcept'): 1})
        with self.assertRaises(FileNotFoundError):
            panel.apply(self.w, case)
        reply = answer(folder, None, 'hoog', 'reviewer-laag')
        with self.assertRaisesRegex(ValueError, 'verschillende'):
            panel.apply(self.w, case)
        reply = answer(folder, None, 'hoog', 'reviewer-hoog', {('toets_3-ex01', 'functioneel'): 0.5})
        with self.assertRaisesRegex(ValueError, 'buiten'):
            panel.apply(self.w, case)
        answer(folder, None, 'hoog', 'reviewer-hoog')
        ladder = [('laag', 'low'), ('midden', 'medium'), ('hoog', 'high')]
        for role, effort in ladder:
            path = folder / f'{role}.json'
            reply = read_json(path)
            reply.update(model='claude-haiku-5-5', effort=effort)
            write_json(path, reply)
        with self.assertRaisesRegex(ValueError, 'dissent'):
            panel.apply(self.w, case)       # Director left the graders' range
        director = read_json(folder / 'director.json')
        director['questions']['toets_3-ex01']['dissent'] = 'kort'
        write_json(folder / 'director.json', director)
        with self.assertRaisesRegex(ValueError, 'dissent'):
            panel.apply(self.w, case)
        director['questions']['toets_3-ex01']['dissent'] = 'De drie adviezen missen de grens bij exact zestig.'
        write_json(folder / 'director.json', director)
        result = panel.apply(self.w, case)
        self.assertIsNone(result['approval'])
        self.assertFalse(result['checked_ids'])
        self.assertEqual(result['marks'][3]['points'], 1)
        self.assertEqual(result['marks'][4:], marks[4:])
        self.assertEqual(result['panel']['round'], 1)
        self.assertEqual(result['panel']['classes']['toets_3-ex01'], 'major')
        self.assertEqual(result['panel']['classes']['toets_3-ex02'], 'unanimous')
        audit, = folder.glob('audit-*.json')
        stored = read_json(audit)
        self.assertEqual([r['role'] for r in stored['replies']], ['laag', 'midden', 'hoog', 'director'])
        self.assertEqual([(r['role'], r['model'], r['effort']) for r in stored['replies'][:3]],
                         [(role, 'claude-haiku-5-5', effort) for role, effort in ladder])
        self.assertEqual(stored['counts'], {'unanimous': len(result['panel']['classes']) - 1, 'disputed': 0, 'major': 1})
        with self.assertRaisesRegex(ValueError, 'Verouderd'):
            panel.apply(self.w, case)

        self.assertIn('Ronde 2', review_store.approval_blockers(result)[0])   # round 1 had a major case
        second = Path(cli(self.w, 'panel-second', self.sid)[1].splitlines()[0].strip())
        second_packet = read_json(second / 'packet.json')
        self.assertEqual(set(second_packet), {'case', 'questions', 'criteria'})
        self.assertEqual(set(second_packet['questions']), {'toets_3-ex01'})   # only the major question
        self.assertNotIn(case, str(second_packet))
        round1 = read_json(second / 'codirector-context.json')['round1']
        self.assertEqual(round1['case'], case)
        self.assertEqual(round1['decision']['toets_3-ex01']['points']['wiskundeconcept'], 1)
        self.assertFalse((second / 'director-context.json').exists())
        for role, actor in (('laag', 'new-laag'), ('midden', 'new-midden'), ('hoog', 'new-hoog'), ('codirector', 'director')):
            answer(second, None, role, actor, ({('toets_3-ex01', 'wiskundeconcept'): 0.5} if role == 'codirector' else {}))
        with self.assertRaisesRegex(ValueError, 'nieuwe beoordelaars'):
            panel.apply(self.w, second.name)
        reply = read_json(second / 'codirector.json')
        reply['actor'] = 'new-codirector'
        write_json(second / 'codirector.json', reply)
        with self.assertRaisesRegex(ValueError, 'dissent'):
            panel.apply(self.w, second.name)
        reply['questions']['toets_3-ex01']['dissent'] = 'De eerste beslissing negeerde de randwaarde.'
        write_json(second / 'codirector.json', reply)
        updated = panel.apply(self.w, second.name)
        self.assertEqual(updated['marks'][3]['points'], 0.5)
        self.assertEqual(updated['panel']['round'], 2)
        self.assertEqual(updated['panel']['first_case'], case)
        self.assertIsNone(updated['approval'])
        self.assertEqual(review_store.approval_blockers(updated), [])
        self.assertEqual(updated['round2'][0]['first_case'], case)
        with self.assertRaisesRegex(ValueError, 'tweede ronde'):
            panel.prepare(self.w, self.sid, second=True)

    def test_disputed_requires_dissent_and_cli_counts(self):
        self.draft()
        folder, _, _ = panel.prepare(self.w, self.sid, flags=['toets_3-ex02'])
        answer(folder, None, 'laag', 'a')
        answer(folder, None, 'midden', 'b')
        answer(folder, None, 'hoog', 'c', {('toets_3-ex02', 'leesbaar'): 0.5})  # draft 1 -> spread one level
        answer(folder, None, 'director', 'd')
        status, out, err = cli(self.w, 'panel-apply', folder.name)
        self.assertEqual(status, 1)
        self.assertIn('dissent', err)
        director = read_json(folder / 'director.json')
        director['questions']['toets_3-ex02']['dissent'] = 'Het hoge advies telt een tikfout te zwaar.'
        write_json(folder / 'director.json', director)
        status, out, err = cli(self.w, 'panel-apply', folder.name)
        self.assertEqual(status, 0, err)
        self.assertRegex(out, r'\d+ unanimous . 1 disputed . 0 major')

    def test_at_risk_gate_and_waiver(self):
        set_margin(self.w, 15)           # 31.5 of 45 sits within 15 points of the 22.5 pass mark
        status, out, err = cli(self.w, 'draft-class', '--class', 'demo-class', '--drafts', str(self.w / 'drafts'))
        self.assertEqual(status, 0, err)
        self.assertIn('panel verplicht', out)
        context, snapshot = panel.classwork._state(self.w, self.sid)
        self.assertTrue(review_store.at_risk(snapshot))
        self.assertTrue(review_store.needs_panel(snapshot))
        self.assertEqual(snapshot['review_margin'], 15)
        with self.assertRaisesRegex(ValueError, 'panelbeoordeling'):
            review_store.mutate(context['state_path'], context['baseline'], context['rubric'], snapshot['revision'],
                                'Leerkracht', 'Proef', 'approve', {})
        status, _, err = cli(self.w, 'approve-unreviewed', '--submission', self.sid, '--confirmed-by', 'Demo Leerkracht',
                             '--reason', 'Op uitdrukkelijke instructie')
        self.assertEqual(status, 1)
        self.assertIn('panelbeoordeling', err)
        status, out, _ = cli(self.w, 'finalise-class', '--class', 'demo-class', '--actor', 'Leerkracht', '--reason', 'Proef')
        self.assertIn('Eerst volledige panelbeoordeling vereist.', out)
        _, snapshot = panel.classwork._state(self.w, self.sid)
        self.assertFalse(review_store.current_approval(snapshot))
        # A full panel opens the panel gate; the at-risk student then owes a round 2 (waived below).
        folder, below, _ = panel.prepare(self.w, self.sid)
        self.assertTrue(below)
        for role, actor in (('laag', 'a'), ('midden', 'b'), ('hoog', 'c'), ('director', 'd')):
            answer(folder, None, role, actor)
        panel.apply(self.w, folder.name)
        _, snapshot = panel.classwork._state(self.w, self.sid)
        self.assertFalse(review_store.needs_panel(snapshot))
        status, _, err = cli(self.w, 'approve-unreviewed', '--submission', self.sid, '--confirmed-by', 'Demo Leerkracht',
                             '--reason', 'Op uitdrukkelijke instructie')
        self.assertEqual(status, 1)
        self.assertIn('Ronde 2', err)
        status, _, err = cli(self.w, 'panel-waive', '--submission', self.sid, '--confirmed-by', 'Demo Leerkracht',
                             '--reason', 'Op uitdrukkelijke instructie van de leerkracht')
        self.assertEqual(status, 0, err)
        status, out, err = cli(self.w, 'approve-unreviewed', '--submission', self.sid, '--confirmed-by', 'Demo Leerkracht',
                               '--reason', 'Op uitdrukkelijke instructie')
        self.assertEqual(status, 0, err)

    def test_approve_unreviewed(self):
        self.draft()
        args = ('approve-unreviewed', '--submission', self.sid, '--confirmed-by', 'Demo Leerkracht')
        status, _, err = cli(self.w, *args, '--reason', 'kort')
        self.assertEqual(status, 1)
        self.assertIn('10 tekens', err)
        status, out, err = cli(self.w, *args, '--reason', 'Op uitdrukkelijke instructie van de leerkracht')
        self.assertEqual(status, 0, err)
        self.assertIn('Vrijgegeven zonder menselijke controle', out)
        context, snapshot = panel.classwork._state(self.w, self.sid)
        self.assertTrue(review_store.current_approval(snapshot))
        self.assertTrue(review_store.waived_approval(snapshot))
        self.assertEqual(snapshot['approval']['human_review'], 'waived')
        entry = snapshot['history'][-1]
        self.assertEqual((entry['action'], entry['actor']), ('approve-unreviewed', 'Demo Leerkracht'))
        self.assertEqual(entry['payload']['human_review'], 'waived')
        self.assertEqual(entry['payload']['confirmed_by'], 'Demo Leerkracht')
        self.assertIn('instructie', entry['reason'])
        page = Path(cli(self.w, 'review-page', '--class', 'demo-class')[1]).read_text(encoding='utf-8')
        self.assertIn('Vrijgegeven zonder menselijke controle', page)
        report = Path(cli(self.w, 'class-report', '--class', 'demo-class')[1]).read_text(encoding='utf-8')
        self.assertIn('Vrijgegeven zonder menselijke controle: 1 van 1', report)
        self.assertEqual(cli(self.w, 'release', self.sid, '--revision', str(snapshot['revision']))[0], 0)
        # Any later change invalidates the waiver.
        review_store.mutate(context['state_path'], context['baseline'], context['rubric'], snapshot['revision'],
                            'Leerkracht', 'Wijziging', 'marks', {'marks': snapshot['marks'], 'checked_ids': ['toets_3-ex01.functioneel']})
        _, later = panel.classwork._state(self.w, self.sid)
        self.assertFalse(review_store.current_approval(later))
        self.assertFalse(review_store.waived_approval(later))

    def test_approve_unreviewed_refuses_pending_and_unsafe(self):
        context = workflow.prepare(self.w, self.sid, None) and workflow.review_context(self.w, self.sid, None)
        _, snapshot = panel.classwork._state(self.w, self.sid)
        self.assertTrue(snapshot['score']['totals']['pending'])
        status, _, err = cli(self.w, 'approve-unreviewed', '--submission', self.sid, '--confirmed-by', 'Demo Leerkracht',
                             '--reason', 'Op uitdrukkelijke instructie')
        self.assertEqual(status, 1)
        self.assertIn('not ready', err)
        payload = {'human_review': 'waived', 'confirmed_by': 'Demo Leerkracht', 'reason': 'Op uitdrukkelijke instructie'}
        unsafe = dict(context['baseline'], verification_safe=False)
        path = self.w / 'unsafe-state.json'
        state = review_store.mutate(path, unsafe, context['rubric'], 0, 'Leerkracht', 'Bron gecontroleerd', 'attest', {})
        review_store.mutate(path, unsafe, context['rubric'], state['revision'], 'Leerkracht', 'Punten', 'marks',
                            {'marks': demo_marks(), 'checked_ids': []})
        with self.assertRaisesRegex(ValueError, 'not ready'):
            review_store.mutate(path, unsafe, context['rubric'], 2, 'Demo Leerkracht', 'Op uitdrukkelijke instructie',
                                'approve-unreviewed', payload)
        safe = review_store.mutate(path.with_name('safe-state.json'), context['baseline'], context['rubric'], 0,
                                   'Leerkracht', 'Bron gecontroleerd', 'attest', {})
        self.assertEqual(safe['revision'], 1)


if __name__ == '__main__':
    unittest.main()
