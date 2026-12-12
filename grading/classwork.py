"""Whole-class wrappers around the per-submission review steps.

Every step still goes through review_store.mutate with the current revision, so stale
edits, missing attestation and incomplete checks are refused exactly as in the single
commands. These wrappers only remove the bookkeeping of revision numbers.

Draft folder format (private): ``drafts/<KLAS>/<submission_id>/marks.json`` (JSON list as
for ``marks``) and optionally ``feedback.json`` (as for ``feedback``).
"""
from pathlib import Path

from grading import review_store, workflow
from grading.common import file_lock, read_json

DRAFT_ACTOR = 'Claude (conceptvoorstel)'


def class_rows(workspace, class_id):
    inventory = read_json(workflow.private_path(workspace, 'intake/inventory.json'))
    rows = [row for row in inventory['results']
            if row.get('class_id') == class_id and row['disposition'] == 'accepted']
    if not rows:
        raise ValueError(f'Geen aanvaarde inzendingen voor klas {class_id}. Voer eerst intake uit.')
    assessments = sorted({row['binding']['assessment_id'] for row in rows})
    if len(assessments) > 1:
        raise ValueError(f'Klas {class_id} heeft inzendingen van meerdere evaluaties ({", ".join(assessments)}). '
                         'Gebruik een afzonderlijke werkmap per evaluatie met --workspace.')
    return sorted(rows, key=lambda row: (row.get('learner') or {}).get('name', '').lower())


def _state(workspace, submission):
    context = workflow.review_context(workspace, submission, None)
    snapshot = review_store.load_review(context['state_path'], context['baseline'], context['rubric'])
    return context, snapshot


def blockers(workspace, snapshot):
    """Open approval gates of one submission, including a due round 2 from the class sample (contracts C4, C5)."""
    from grading import panel
    return review_store.approval_blockers(snapshot, panel.round2_reasons(workspace, snapshot))


def _mutate(workspace, submission, actor, reason, action, payload):
    with file_lock(workflow.private_path(workspace, 'intake/.lock')):
        context, snapshot = _state(workspace, submission)
        due = None
        if action in ('approve', 'approve-unreviewed'):
            from grading import panel
            due = panel.round2_reasons(workspace, snapshot)
        return review_store.mutate(context['state_path'], context['baseline'], context['rubric'],
                                   snapshot['revision'], actor, reason, action, payload, round2_due=due)


def _ensure_baseline(workspace, submission):
    try:
        workflow.review_context(workspace, submission, None)
    except ValueError as exc:
        if 'prepare' not in str(exc):
            raise
        workflow.prepare(workspace, submission, None)


def blank_only_pending(snapshot):
    """True when every open criterion is a blank answer zone already marked 0."""
    open_criteria = [c for c in snapshot['score']['criteria'] if c['effective_points'] is None]
    return bool(open_criteria) and all(
        c.get('pending_reason') == 'blank_requires_attestation' and c.get('raw_points') == 0
        for c in open_criteria)


def draft_class(workspace, class_id, draft_dir, actor=DRAFT_ACTOR, score_blanks=True):
    """Record draft marks/feedback for every submission that has a draft and no decisions yet.

    With ``score_blanks`` (default, on the teacher's instruction of 2026-11-20) a blank answer
    zone marked 0 is scored 0 straight away under the rubric: the source attestation is
    recorded for the drafting actor, so cards never show points "nog na te kijken" for blanks.
    Any other open criterion stays open and is reported.
    """
    draft_dir = Path(draft_dir)
    report = []
    for row in class_rows(workspace, class_id):
        submission = row['submission_id']
        folder = draft_dir / submission
        if not (folder / 'marks.json').is_file():
            report.append((row, 'geen concept'))
            continue
        _ensure_baseline(workspace, submission)
        _, snapshot = _state(workspace, submission)
        if snapshot['revision'] != 0:
            report.append((row, f'overgeslagen: al beoordeeld (revisie {snapshot["revision"]})'))
            continue
        marks = read_json(folder / 'marks.json')
        _mutate(workspace, submission, actor, 'Conceptvoorstel per criterium; nog niet nagekeken door leerkracht',
                'marks', {'marks': marks, 'checked_ids': []})
        if (folder / 'feedback.json').is_file():
            _mutate(workspace, submission, actor, 'Conceptfeedback; leerkracht kijkt na',
                    'feedback', read_json(folder / 'feedback.json'))
        _, snapshot = _state(workspace, submission)
        status = 'concept en voorvertoning klaar'
        if score_blanks and not snapshot['source_attestation'] and blank_only_pending(snapshot):
            snapshot = _mutate(workspace, submission, actor,
                               'Blanco antwoordzones: 0 volgens de rubriek', 'attest', {})
            status += ' · blanco = 0'
        pending = snapshot['score']['totals']['pending']
        if pending:
            status += f' · {pending:g} punten open'
        if review_store.needs_panel(snapshot):
            from grading.panel import prepare
            folder, _, manual = prepare(workspace, submission)
            status += f' · panel verplicht: {folder or "broncontrole"}'
        from grading import panel
        due = panel.round2_open(workspace, snapshot)
        if due:
            status += ' · ronde 2 verplicht: ' + '; '.join(due)
        workflow.preview(workspace, submission, None)
        report.append((row, status))
    return report


def finalise_class(workspace, class_id, actor, reason, attest_sources):
    """Attest (optional), confirm every scored criterion, approve and release each submission.

    ``attest_sources`` must be True to record a missing source attestation; it represents
    the teacher's statement that the original PDFs and blank answers were checked.
    """
    from grading.release import release_status
    report = []
    reports = workflow.private_path(workspace, 'reports')
    for row in class_rows(workspace, class_id):
        submission = row['submission_id']
        _, snapshot = _state(workspace, submission)
        found = blockers(workspace, snapshot)
        if found and not snapshot['score']['totals']['pending']:
            report.append((row, found[0]))
            continue
        if not snapshot['source_attestation']:
            if not attest_sources:
                report.append((row, 'bronverklaring ontbreekt (gebruik --attest)'))
                continue
            snapshot = _mutate(workspace, submission, actor,
                               f'{reason}: originele pdf en lege antwoordzones gecontroleerd', 'attest', {})
        found = blockers(workspace, snapshot)
        if found:
            report.append((row, found[0]))
            continue
        ids = {c['criterion_id'] for c in snapshot['score']['criteria']}
        if set(snapshot['checked_ids']) != ids:
            scored = [c['criterion_id'] for c in snapshot['score']['criteria'] if c['effective_points'] is not None]
            if len(scored) != len(ids):
                report.append((row, f'{len(ids) - len(scored)} criteria zonder score'))
                continue
            snapshot = _mutate(workspace, submission, actor, f'{reason}: alle criteria nagekeken', 'marks',
                               {'marks': snapshot['marks'], 'checked_ids': sorted(ids)})
        if not review_store.current_approval(snapshot):
            snapshot = _mutate(workspace, submission, actor, f'{reason}: criteria en totaal goedgekeurd', 'approve', {})
        if release_status(reports, submission, snapshot) != 'current':
            workflow.release(workspace, submission, snapshot['revision'], None)
        totals = snapshot['score']['totals']
        report.append((row, f"vrijgegeven · {totals['earned']:g}/{totals['maximum']:g}"))
    return report


def approve_unreviewed(workspace, confirmed_by, reason, class_id=None, submission=None, release=False):
    """Opt-in skip of the human review (contract C8); only on the user's explicit instruction.

    Approves without checked criteria or source attestation, but every other gate stays closed:
    panel/at-risk, round 2, pending points, invalid feedback and unsafe verification.
    """
    from grading.release import release_status
    if bool(class_id) == bool(submission):
        raise ValueError('Geef een inzending of --class op.')
    if not isinstance(reason, str) or len(reason.strip()) < 10 or not (confirmed_by or '').strip():
        raise ValueError('Geef --confirmed-by en een --reason van minstens 10 tekens.')
    rows = class_rows(workspace, class_id) if class_id else [{'submission_id': submission, 'learner': {'name': submission}}]
    reports = workflow.private_path(workspace, 'reports')
    report = []
    for row in rows:
        sid = row['submission_id']
        try:
            _, snapshot = _state(workspace, sid)
            if not review_store.current_approval(snapshot):
                snapshot = _mutate(workspace, sid, confirmed_by.strip(), reason.strip(), 'approve-unreviewed',
                                   {'human_review': 'waived', 'confirmed_by': confirmed_by.strip(), 'reason': reason.strip()})
            if release and release_status(reports, sid, snapshot) != 'current':
                workflow.release(workspace, sid, snapshot['revision'], None)
        except ValueError as exc:
            if submission:
                raise
            report.append((row, f'geweigerd: {exc}'))
            continue
        totals = snapshot['score']['totals']
        label = 'Vrijgegeven zonder menselijke controle' if review_store.waived_approval(snapshot) else 'goedgekeurd'
        report.append((row, f"{label} · {totals['earned']:g}/{totals['maximum']:g}"))
    return report


def export_class(workspace, class_id, out_path=None, duplex=True):
    """Merge every current released feedback card of a class into one bookmarked PDF."""
    from pypdf import PdfReader, PdfWriter
    from grading.release import _paths, release_status

    reports = workflow.private_path(workspace, 'reports')
    writer, missing = PdfWriter(), []
    for row in class_rows(workspace, class_id):
        submission = row['submission_id']
        _, snapshot = _state(workspace, submission)
        if release_status(reports, submission, snapshot) != 'current':
            missing.append(row['learner']['name'])
            continue
        parent, pointer = _paths(reports, submission)
        card = parent / read_json(pointer)['version'] / 'feedbackkaart.pdf'
        start = len(writer.pages)
        for page in PdfReader(str(card)).pages:
            writer.add_page(page)
        writer.add_outline_item(row['learner']['name'], start)
        if duplex and len(writer.pages) % 2:
            writer.add_blank_page()
    if missing:
        raise ValueError('Nog niet (opnieuw) vrijgegeven: ' + ', '.join(missing))
    out = Path(out_path) if out_path else reports / 'teacher' / f'feedbackkaarten-{class_id}.pdf'
    out.parent.mkdir(parents=True, exist_ok=True)
    writer.add_metadata({'/Title': f'Feedbackkaarten {class_id}'})
    with open(out, 'wb') as handle:
        writer.write(handle)
    return out


def class_report(workspace, class_id):
    """Teacher-only Markdown summary: averages, common werkpunten/errors and scenario pass rates."""
    from collections import Counter, defaultdict
    from grading.reports import QUESTION_TITLES, CRITERION_LABELS
    from grading.scenarios import load_for_submission

    totals, per_question, per_criterion = [], defaultdict(list), defaultdict(list)
    question_maxima = set()
    maxima = set()
    titles, errors, blanks = Counter(), Counter(), Counter()
    scenario = defaultdict(lambda: [0, 0])
    rows = class_rows(workspace, class_id)
    open_count = waived = 0
    for row in rows:
        context, snapshot = _state(workspace, row['submission_id'])
        waived += review_store.waived_approval(snapshot)
        score = snapshot['score']
        if score['totals']['pending']:
            open_count += 1
            continue
        totals.append(score['totals']['earned'])
        maxima.add(score['totals']['maximum'])
        by_q = defaultdict(float)
        for criterion in score['criteria']:
            by_q[criterion['question_id']] += criterion['effective_points']
            per_criterion[criterion['criterion_id'].split('.', 1)[1]].append(criterion['effective_points'] / criterion['effective_max'])
        question_maxima.add(score['totals']['maximum'] / len(by_q))
        for qid, points in by_q.items():
            per_question[qid].append(points)
        for evidence in context['baseline']['evidence']:
            if evidence.get('kind') == 'code' and evidence.get('state') == 'proven_blank':
                blanks[evidence['question_id']] += 1
        for priority in snapshot['feedback']['priorities']:
            titles[priority['title']] += 1
        for mark in snapshot['marks']:
            errors.update(mark.get('error_ids', []))
        advisory = load_for_submission(workspace, row['submission_id'])
        for qid, item in (advisory or {}).get('questions', {}).items():
            if item.get('status') == 'gecontroleerd':
                scenario[qid][0] += item['lenient_passed'] == item['total']
                scenario[qid][1] += 1
    if not totals:
        raise ValueError('Nog geen volledig beoordeelde inzendingen in deze klas.')
    num = lambda v: f'{v:.1f}'.replace('.', ',')
    ordered = sorted(totals)
    median = (ordered[len(ordered) // 2] + ordered[(len(ordered) - 1) // 2]) / 2
    from grading.intake.timed import assessment_title
    if len(question_maxima) != 1:
        raise ValueError('Verschillende punten per oefening in deze klas.')
    maximum = max(maxima)
    title = assessment_title(rows[0]['binding']['assessment_id'])
    lines = [f'# Klasrapport {class_id} · {title}', '',
             f'Alleen voor de leerkracht. {len(totals)} volledig beoordeeld'
             + (f', {open_count} nog open' if open_count else '') + '.', '',
             *([f'- **Vrijgegeven zonder menselijke controle: {waived} van {len(rows)}** (op uitdrukkelijke instructie van de leerkracht)'] if waived else []),
             f'- Gemiddelde: **{num(sum(totals) / len(totals))}/{maximum:g}** · mediaan {num(median)} · '
             f'laagste {num(ordered[0])} · hoogste {num(ordered[-1])}',
             f'- Minstens de helft ({num(maximum / 2)}): **{sum(t >= maximum / 2 for t in totals)} van {len(totals)}**', '',
             '## Per oefening', '', f'| Oefening | Gemiddeld /{question_maxima.pop():g} | Blanco | Werkt (scenario’s, soepel) |', '|---|---|---|---|']
    for qid in sorted(per_question):
        passed, checked = scenario.get(qid, [0, 0])
        label = QUESTION_TITLES.get(qid, qid)
        if qid.startswith('kerstexamen2026_'):
            variant = qid.split('-')[0].split('_')[-1].upper()
            label = f'Versie {variant} · {label} (n={len(per_question[qid])})'
        lines.append(f'| {label} | {num(sum(per_question[qid]) / len(per_question[qid]))} | '
                     f'{blanks[qid]} | {f"{passed} van {checked}" if checked else "—"} |')
    lines += ['', '## Per criterium (percentage van het maximum)', '']
    for suffix, label in CRITERION_LABELS.items():
        values = per_criterion.get(suffix, [])
        if values:
            lines.append(f'- {label}: {round(100 * sum(values) / len(values))}%')
    if titles:
        lines += ['', '## Meest gekozen werkpunten', '']
        lines += [f'- {title}: {count} leerlingen' for title, count in titles.most_common(8)]
    if errors:
        lines += ['', '## Fouten uit de foutenlijst', '']
        lines += [f'- {error}: {count}×' for error, count in errors.most_common()]
    out = workflow.private_path(workspace, f'reports/teacher/klasrapport-{class_id}.md')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return out
