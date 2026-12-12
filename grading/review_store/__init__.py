"""Revisioned, local teacher review of an immutable scoring baseline."""
import hashlib
import re
import json
from datetime import datetime, timezone
from pathlib import Path

from grading.evidence_policy import is_learner_evidence
from grading.common import file_lock, read_json, write_json
from grading.practice import PRACTICE
from grading.proposals import FORMAT as BASELINE_FORMAT
from grading.scoring import score

FORMAT = 'jsik-review-v1'
# Class convention: pupils declare variables with var only; feedback never suggests let/const.
DEFAULT_MARGIN = 1  # points around the pass mark that count as "at risk" (contract C4)
_LET_CONST = re.compile(r'\b(?:let|const)\s+[A-Za-z_$]')


def uses_let_or_const(text):
    return isinstance(text, str) and bool(_LET_CONST.search(text))


def _copy(value):
    try:
        return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise ValueError('inputs must be JSON-compatible') from exc


def _fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _initial(baseline, rubric):
    if not isinstance(baseline, dict) or baseline.get('format') != BASELINE_FORMAT:
        raise ValueError('invalid baseline')
    binding = baseline['binding']
    if any(binding.get(k) != rubric.get(k) for k in ('assessment_id', 'variant', 'revision', 'rubric_id', 'rubric_sha256')):
        raise ValueError('rubric binding mismatch')
    return {'format': FORMAT, 'baseline_sha256': _fingerprint(baseline), 'rubric_fingerprint': _fingerprint(rubric),
            'binding': binding, 'revision': 0, 'marks': baseline['raw_marks'], 'checked_ids': [],
            'source_attestation': None, 'feedback': {'strength': None, 'priorities': []},
            'approval': None, 'history': []}


def _snapshot(state, baseline, rubric):
    expected = _initial(baseline, rubric)
    if any(state.get(k) != expected[k] for k in ('format', 'baseline_sha256', 'rubric_fingerprint', 'binding')):
        raise ValueError('baseline or rubric conflict')
    result = _copy(state)
    result['score'] = score(rubric, baseline['evidence'], state['marks'], bool(state['source_attestation']))
    threshold = rubric.get('pass_percent', 50)
    if type(threshold) not in (int, float) or not 0 < threshold <= 100:
        raise ValueError('Ongeldige slaaggrens in de sleutel.')
    result['pass_percent'] = threshold
    margin = rubric.get('review_margin', DEFAULT_MARGIN)
    if type(margin) not in (int, float) or not 0 <= margin < float('inf'):
        raise ValueError('Ongeldige reviewmarge in de sleutel.')
    result['review_margin'] = margin
    return result


def below_pass(snapshot):
    totals = snapshot['score']['totals']
    return not totals['pending'] and totals['earned'] * 100 < snapshot['pass_percent'] * totals['maximum']


def at_risk(snapshot):
    """Complete total below the pass mark or within the review margin of it (contract C4)."""
    totals = snapshot['score']['totals']
    if totals['pending']:
        return False
    pass_points = snapshot.get('pass_percent', 50) * totals['maximum'] / 100
    margin = snapshot.get('review_margin', DEFAULT_MARGIN)
    return totals['earned'] < pass_points or abs(totals['earned'] - pass_points) <= margin + 1e-9


def needs_panel(snapshot):
    return not snapshot['approval'] and (snapshot.get('panel_due', False) or
        (at_risk(snapshot) and not (snapshot.get('panel') or {}).get('full')))


def round1_classes(snapshot):
    """Round-1 classes of the current receipt ({question: unanimous|disputed|major}); {} without a receipt."""
    receipt = snapshot.get('panel') or {}
    if receipt.get('round') == 1:
        return receipt.get('classes') or {}
    if receipt.get('round') == 2:
        return receipt.get('first_classes') or {}
    return {}


def round2_applied(snapshot):
    return bool(snapshot.get('round2'))


def round2_waived(snapshot):
    return bool(snapshot.get('round2_waivers'))


def round2_findings(snapshot, sample=None):
    """What makes round 2 due (contract C5, state part): at_risk, major questions, sampled, focus questions.

    `sample` is {'chosen': bool, 'focus': [question ids]} from the class sample file (C6), or None.
    """
    sample = sample or {}
    receipt = snapshot.get('panel') or {}
    classes = round1_classes(snapshot)
    return {'at_risk': receipt.get('round') in (1, 2) and at_risk(snapshot),
            'major': sorted(q for q, label in classes.items() if label == 'major'),
            'sampled': bool(sample.get('chosen')),
            'focus': sorted(sample.get('focus') or [])}


def round2_reasons(snapshot, sample=None):
    """Dutch reasons why round 2 is due for this student (contract C5); empty when it is not due."""
    found = round2_findings(snapshot, sample)
    reasons = []
    if found['at_risk']:
        reasons.append('risicoleerling (totaal onder of vlak bij de slaaggrens)')
    if found['major']:
        reasons.append('ronde 1 had een groot meningsverschil bij ' + ', '.join(found['major']))
    if found['sampled']:
        reasons.append('getrokken in de gelaagde steekproef')
    if found['focus']:
        reasons.append('blinde steekproef van eenduidige gevallen bij ' + ', '.join(found['focus']))
    return reasons


def round2_open(snapshot, due=None):
    """The due reasons that still block: nothing once round 2 is applied or the teacher waived it."""
    reasons = round2_reasons(snapshot)
    reasons += [reason for reason in (due or ()) if reason not in reasons]  # workspace reasons (sample) on top of the state
    return [] if round2_applied(snapshot) or round2_waived(snapshot) else reasons


def round2_blockers(snapshot, due=None):
    """Reasons a due round 2 still blocks approval (contract C5). `due` comes from panel.round2_reasons."""
    reasons = round2_open(snapshot, due)
    if not reasons:
        return []
    return ['Ronde 2 (blinde herlezing en Co-Director) verplicht: ' + '; '.join(reasons)
            + '. Voer panel-second uit of laat de leerkracht vrijstellen met panel-waive.']


def approval_blockers(snapshot, round2_due=None):
    """Every open gate (panel, round 2) that stops an approval, as Dutch messages."""
    blockers = ['Eerst volledige panelbeoordeling vereist.'] if needs_panel(snapshot) else []
    return blockers + round2_blockers(snapshot, round2_due)


def load_review(path, baseline, rubric):
    """Load decisions and recompute the effective score; absent files start at revision zero."""
    baseline, rubric = _copy([baseline, rubric])
    path = Path(path)
    state = read_json(path) if path.exists() else _initial(baseline, rubric)
    return _snapshot(state, baseline, rubric)


def is_waived(approval):
    return bool(approval) and approval.get('human_review') == 'waived'


def current_approval(snapshot):
    approval = snapshot["approval"]
    binding = snapshot["binding"]
    attestation = snapshot["source_attestation"]
    if is_waived(approval):
        return bool(
            approval["revision"] == snapshot["revision"]
            and approval["source_sha256"] == binding["source_sha256"]
            and approval["rubric_sha256"] == binding["rubric_sha256"]
            and not snapshot["score"]["totals"]["pending"]
        )
    return bool(
        approval and attestation
        and approval["revision"] == snapshot["revision"]
        and approval["source_sha256"] == binding["source_sha256"] == attestation["source_sha256"]
        and approval["rubric_sha256"] == binding["rubric_sha256"]
        and not snapshot["score"]["totals"]["pending"]
        and set(snapshot["checked_ids"]) == {item["criterion_id"] for item in snapshot["score"]["criteria"]}
    )


def waived_approval(snapshot):
    """True when the current approval was granted without human review (contract C8)."""
    return is_waived(snapshot['approval']) and current_approval(snapshot)


def _has_deduction(criterion):
    """A confirmed loss, or a teacher-marked blank (0) still waiting for the source attestation."""
    if not criterion['evidence_ids']:
        return False
    if criterion['effective_points'] is None:
        return criterion.get('pending_reason') == 'blank_requires_attestation' and criterion.get('raw_points') == 0
    return criterion['effective_points'] < criterion['effective_max']


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _validate_feedback(feedback, snapshot, baseline):
    if not isinstance(feedback, dict) or set(feedback) != {'strength', 'priorities'}:
        raise ValueError('invalid feedback')
    strength, priorities = feedback['strength'], feedback['priorities']
    evidence = {item['evidence_id']: item for item in baseline['evidence']}
    if strength is not None:
        if (not isinstance(strength, dict) or set(strength) != {'text', 'evidence_id'}
                or not _text(strength['text']) or strength['evidence_id'] not in evidence
                or not is_learner_evidence(evidence[strength['evidence_id']])):
            raise ValueError('strength requires verified evidence')
        if uses_let_or_const(strength['text']):
            raise ValueError('feedback uses var, not let/const')
    criteria = {item['criterion_id']: item for item in snapshot['score']['criteria']}
    if not isinstance(priorities, list) or len(priorities) > 3:
        raise ValueError('invalid priorities')
    seen = set()
    for item in priorities:
        required = {'criterion_id', 'title', 'observation', 'correction'}
        if not isinstance(item, dict) or not required <= set(item) <= required | {'practice_id'}:
            raise ValueError('invalid priority')
        cid = item['criterion_id']
        if cid in seen or cid not in criteria or any(not _text(item[k]) for k in ('title', 'observation', 'correction')):
            raise ValueError('invalid priority')
        if any(uses_let_or_const(item[k]) for k in ('title', 'observation', 'correction')):
            raise ValueError('feedback uses var, not let/const')
        criterion = criteria[cid]
        if not _has_deduction(criterion):
            raise ValueError('priority requires verified deduction')
        if 'practice_id' in item:
            practice_id = item['practice_id']
            if (not isinstance(practice_id, str)
                    or criterion['question_id'] not in PRACTICE.get(practice_id, {}).get('questions', ())):
                raise ValueError('unknown practice reference for the question')
        seen.add(cid)


def mutate(path, baseline, rubric, expected_revision, actor, reason, action, payload, *, receipt=None, round2_due=None):
    """Atomically apply one reviewed decision if the caller has the current revision."""
    if type(expected_revision) is not int or expected_revision < 0 or not _text(actor) or not _text(reason):
        raise ValueError('revision, actor and reason are required')
    baseline, rubric, payload = _copy([baseline, rubric, payload])
    path = Path(path)
    with file_lock(path.with_name(path.name + '.lock')):
        state = read_json(path) if path.exists() else _initial(baseline, rubric)
        current = _snapshot(state, baseline, rubric)
        if state['revision'] != expected_revision:
            raise ValueError('stale revision')
        if not isinstance(payload, dict):
            raise ValueError('invalid payload')
        timestamp = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        invalidated = []
        if action == 'attest':
            if payload: raise ValueError('attestation payload must be empty')
            state['source_attestation'] = {'actor': actor, 'reason': reason, 'source_sha256': state['binding']['source_sha256'], 'revision': expected_revision + 1, 'timestamp': timestamp}
        elif action == 'marks':
            if set(payload) != {'marks', 'checked_ids'} or not isinstance(payload['marks'], list) or not isinstance(payload['checked_ids'], list):
                raise ValueError('invalid marks payload')
            updated = score(rubric, baseline['evidence'], payload['marks'], bool(state['source_attestation']))
            ids = {x['criterion_id'] for x in updated['criteria']}
            checked = payload['checked_ids']
            if any(not isinstance(x, str) or x not in ids for x in checked) or len(set(checked)) != len(checked):
                raise ValueError('invalid checked IDs')
            old = {x['criterion_id']: x for x in state['marks']}
            new = {x['criterion_id']: x for x in payload['marks']}
            changed = {cid for cid in ids if old.get(cid) != new.get(cid)}
            if receipt is not None:
                state['panel'] = _copy(receipt)
                if receipt.get('round') == 2:  # append-only: survives later mark changes (contract C7)
                    state.setdefault('round2', []).append(
                        {'revision': expected_revision + 1, 'timestamp': timestamp,
                         **{k: _copy(receipt[k]) for k in ('case', 'digest', 'first_case', 'first_classes', 'classes') if k in receipt}})
                state['panel_due'] = needs_panel(current) and not receipt['full']
            elif changed:
                state['panel_due'] = needs_panel(current)
                state.pop('panel', None)
            state['marks'] = payload['marks']
            state['checked_ids'] = sorted((set(state['checked_ids']) - changed) | set(checked))
            criteria = {x['criterion_id']: x for x in updated['criteria']}
            kept = []
            for priority in state['feedback']['priorities']:
                criterion = criteria[priority['criterion_id']]
                if not _has_deduction(criterion):
                    invalidated.append(priority['criterion_id'])
                else:
                    kept.append(priority)
            state['feedback']['priorities'] = kept
        elif action == 'round2-waive':
            if set(payload) != {'confirmed_by', 'reason', 'reasons'} or not isinstance(payload['reasons'], list):
                raise ValueError('invalid round 2 waiver payload')
            if not _text(payload['confirmed_by']) or not _text(payload['reason']) or len(payload['reason'].strip()) < 10:
                raise ValueError('Naam en reden (minstens 10 tekens) vereist.')
            state.setdefault('round2_waivers', []).append(
                {**payload, 'revision': expected_revision + 1, 'timestamp': timestamp})
        elif action == 'feedback':
            _validate_feedback(payload, current, baseline)
            state['feedback'] = payload
        elif action == 'approve-unreviewed':
            if set(payload) != {'human_review', 'confirmed_by', 'reason'} or payload['human_review'] != 'waived':
                raise ValueError('invalid waiver payload')
            if not _text(payload['confirmed_by']) or not _text(payload['reason']) or len(payload['reason'].strip()) < 10:
                raise ValueError('Naam en reden (minstens 10 tekens) vereist.')
            blockers = approval_blockers(current, round2_due)
            if blockers:
                raise ValueError(blockers[0])
            if current['score']['totals']['pending'] != 0 or not baseline['verification_safe']:
                raise ValueError('review is not ready for approval')
            _validate_feedback(state['feedback'], current, baseline)
        elif action == 'approve':
            if payload: raise ValueError('approval payload must be empty')
            blockers = approval_blockers(current, round2_due)
            if blockers:
                raise ValueError(blockers[0])
            ids = {x['criterion_id'] for x in current['score']['criteria']}
            attestation = state['source_attestation']
            if (set(state['checked_ids']) != ids or not attestation or attestation['source_sha256'] != state['binding']['source_sha256']
                    or current['score']['totals']['pending'] != 0 or not baseline['verification_safe']):
                raise ValueError('review is not ready for approval')
            _validate_feedback(state['feedback'], current, baseline)
        else:
            raise ValueError('unknown action')
        if needs_panel(current) and action not in ('marks', 'approve', 'approve-unreviewed'):
            state['panel_due'] = True
        state['revision'] += 1
        state['approval'] = ({'actor': actor, 'reason': reason, 'revision': state['revision'],
                              'source_sha256': state['binding']['source_sha256'], 'rubric_sha256': state['binding']['rubric_sha256'], 'timestamp': timestamp,
                              **({'human_review': 'waived'} if action == 'approve-unreviewed' else {})}
                             if action in ('approve', 'approve-unreviewed') else None)
        if receipt is not None:
            payload['panel'] = receipt
        state['history'].append({'revision': state['revision'], 'actor': actor, 'reason': reason, 'action': action, 'payload': payload, 'timestamp': timestamp, 'invalidated_priorities': invalidated})
        result = _snapshot(state, baseline, rubric)
        write_json(path, state)
        return result


def repair_evidence(path, baseline, rubric, expected_revision, actor, reason):
    """Drop citations that the current evidence policy no longer accepts as learner evidence.

    Points, rationale and checks stay unchanged; each repaired mark keeps (or gains) its
    own code evidence. The repair is a new revision and therefore clears any approval.
    Returns the new snapshot, or None when nothing needed repair.
    """
    if type(expected_revision) is not int or not _text(actor) or not _text(reason):
        raise ValueError('revision, actor and reason are required')
    baseline, rubric = _copy([baseline, rubric])
    path = Path(path)
    with file_lock(path.with_name(path.name + '.lock')):
        state = read_json(path)
        expected = _initial(baseline, rubric)
        if any(state.get(k) != expected[k] for k in ('format', 'baseline_sha256', 'rubric_fingerprint', 'binding')):
            raise ValueError('baseline or rubric conflict')
        if state['revision'] != expected_revision:
            raise ValueError('stale revision')
        evidence = {item['evidence_id']: item for item in baseline['evidence']}
        code = {item['question_id']: item['evidence_id'] for item in baseline['evidence'] if item.get('kind') == 'code'}
        removed = {}
        for mark in state['marks']:
            if mark.get('points') is None:
                continue
            ids = mark.get('evidence_ids', [])
            bad = [i for i in ids if i in evidence and not is_learner_evidence(evidence[i])
                   and not (evidence[i].get('kind') == 'code' and evidence[i].get('state') == 'proven_blank')]
            if not bad:
                continue
            qid = mark['criterion_id'].rsplit('.', 1)[0]
            kept = [i for i in ids if i not in bad]
            if code.get(qid) and code[qid] not in kept:
                kept.insert(0, code[qid])
            mark['evidence_ids'] = kept
            removed[mark['criterion_id']] = bad
        if not removed:
            return None
        timestamp = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        state['revision'] += 1
        state['approval'] = None
        state.pop('panel', None)
        state['history'].append({'revision': state['revision'], 'actor': actor, 'reason': reason,
                                 'action': 'repair-evidence', 'payload': {'removed': removed},
                                 'timestamp': timestamp, 'invalidated_priorities': []})
        result = _snapshot(state, baseline, rubric)
        write_json(path, state)
        return result
