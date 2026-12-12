"""Advisory offline scenario checks (teacher decision 2026-11-19).

The key's probes are run against the final learner code in a sandboxed Node process:
permission model on (no network, file writes, child processes or workers), fresh realm per
scenario without string code generation, 500 ms per scenario and a hard process timeout.
Results are suggestions for the functioneel criterion only. They are saved next to the
review as ``scenarios.json``, never change marks, and never appear in learner reports.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

from grading.common import read_json, write_json
from grading.intake import route_config
from grading.rubrics import output_matching

REPO = Path(__file__).resolve().parents[1]
RUNNER = REPO / 'grading' / 'sandbox' / 'runner.js'
READABLE = [RUNNER, REPO / 'scenario-code.js', REPO / 'student-code.js', REPO / 'vendor' / 'acorn' / 'acorn.js']
FORMAT = 'jsik-scenarios-v1'
PROCESS_TIMEOUT = 60
_INPUT_LINE = re.compile(r'^\s*var\s+([A-Za-z_$][\w$]*)\s*=.*;\s*$')
# Toets 3: 'Laat deze invoervariabelen ... staan'; Kerstexamen 2026: 'Laat deze variabelen staan.'
_INPUT_NOTE = re.compile(r'Laat deze (?:invoer)?variabelen')
_SOFT_WRAP_MIN = 50
# Courier 10 pt on the 520 pt content width holds about 86 characters; stay a little below.
_PDF_CODE_CHARS = 80


def _line_end(line):
    """Where a code line ends: 'string' inside a '...' or "..." literal, 'comment' inside a // comment."""
    quote, i = None, 0
    while i < len(line):
        char = line[i]
        if quote:
            if char == '\\':
                i += 2
                continue
            if char == quote:
                quote = None
        elif char in '"\'':
            quote = char
        elif char == '`':
            return None
        elif line.startswith('//', i):
            return 'comment'
        i += 1
    return 'string' if quote else None


def _open_string(line):
    """True when a code line ends inside a '...' or "..." literal (outside a // comment)."""
    return _line_end(line) == 'string'


def rejoin_soft_wraps(code):
    """The PDF exporter wraps long code lines at a space. Rejoin a long line whose string literal
    was cut off with the next line; return the code and the number of joins for the teacher."""
    lines, out, joins, i = code.split('\n'), [], 0, 0
    while i < len(lines):
        line = lines[i]
        while len(line) >= _SOFT_WRAP_MIN and _open_string(line) and i + 1 < len(lines):
            i += 1
            line = line + ' ' + lines[i].lstrip()
            joins += 1
        out.append(line)
        i += 1
    return '\n'.join(out), joins


def rejoin_comment_wraps(code):
    """A wrapped // comment leaves its last words on a line of their own, which then reads as code.
    Join such a continuation when the line plus its next word would not have fit the PDF width.
    Only a fallback: the runner uses it when the code as printed is not valid JavaScript."""
    lines, out, joins, i = code.split('\n'), [], 0, 0
    while i < len(lines):
        line = piece = lines[i]
        # The width test applies to the printed piece: a short last piece ends the comment.
        while (i + 1 < len(lines) and lines[i + 1].strip() and _line_end(line) == 'comment'
               and len(piece) + 1 + len(lines[i + 1].split()[0]) > _PDF_CODE_CHARS):
            i += 1
            piece = lines[i]
            line = line + ' ' + piece.lstrip()
            joins += 1
        out.append(line)
        i += 1
    return '\n'.join(out), joins


def _starter_inputs(starter):
    """Input declarations from the pinned starter (the lines after the 'invoervariabelen' note)."""
    lines, take = [], False
    for line in starter.splitlines():
        if _INPUT_NOTE.search(line):
            take = True
            continue
        if take and _INPUT_LINE.match(line):
            lines.append(line.strip())
    return lines


def starter_inputs(starter, variables):
    """Pinned input declarations (name and line) for the runner to restore when removed."""
    return [{'name': _INPUT_LINE.match(line).group(1), 'line': line}
            for line in _starter_inputs(starter) if _INPUT_LINE.match(line).group(1) in variables]


def _normalise(text, rules):
    text = unicodedata.normalize('NFC', text or '').replace('\r\n', '\n').strip()
    lines = []
    for line in text.split('\n'):
        if rules['case'] == 'lenient':
            line = line.lower()
        if rules['punctuation'] == 'lenient':
            # Keep decimal points and commas inside numbers (61.95), drop other punctuation.
            line = re.sub(r'(?<!\d)[.,]|[.,](?!\d)|[:;!?\'"()]', ' ', line)
        if rules['whitespace'] == 'lenient':
            line = ' '.join(line.split())
        if line or rules['whitespace'] != 'lenient':
            lines.append(line)
    return lines


def _number_equal(a, b, tolerance):
    try:
        x, y = float(a), float(b)
    except ValueError:
        return False
    return abs(x - y) <= tolerance * max(1.0, abs(x), abs(y))


def outputs_match(actual, expected, rules):
    got, want = _normalise(actual, rules), _normalise(expected, rules)
    if got == want:
        return True
    if not rules['numeric_tolerance'] or len(got) != len(want):
        return False
    token = re.compile(r'-?\d+(?:\.\d+)?(?:e-?\d+)?')
    for a, b in zip(got, want):
        if token.sub('#', a) != token.sub('#', b):
            return False
        if not all(_number_equal(x, y, rules['numeric_tolerance']) for x, y in zip(token.findall(a), token.findall(b))):
            return False
    return True


def run_jobs(jobs):
    node = shutil.which('node')
    if not node:
        raise ValueError('Node.js ontbreekt; installeer Node 22 of nieuwer voor de scenariocontrole.')
    command = [node, '--permission', *[f'--allow-fs-read={path}' for path in READABLE], str(RUNNER)]
    completed = subprocess.run(command, input=json.dumps({'jobs': jobs}), capture_output=True, text=True,
                               timeout=PROCESS_TIMEOUT, encoding='utf-8',
                               env={k: os.environ[k] for k in ('PATH', 'SystemRoot') if k in os.environ},
                               cwd=str(RUNNER.parent), check=False)
    if completed.returncode != 0:
        raise ValueError('Scenariocontrole mislukt: ' + completed.stderr.strip()[-300:])
    return {item['id']: item for item in json.loads(completed.stdout)['results']}


def check(baseline, rubric, registration):
    """Return advisory per-question scenario results for one baseline."""
    config = route_config(registration['binding'], registration.get('route_fingerprint'))
    if config is None:
        raise ValueError('Onbekende toetsversie voor scenario’s.')
    starters = {q['id']: q.get('starter') for q in config['questions']}
    rules = output_matching(rubric)
    strict = {'case': 'strict', 'punctuation': 'strict', 'whitespace': 'strict', 'numeric_tolerance': 0}
    lenient = {'case': 'lenient', 'punctuation': 'lenient', 'whitespace': 'lenient', 'numeric_tolerance': 1e-9}
    code = {e['question_id']: e for e in baseline['evidence'] if e.get('kind') == 'code'}
    jobs, plan, questions, joins, comment_joins = [], {}, {}, {}, {}
    for qid, spec in rubric['questions'].items():
        probes = spec.get('probes')
        evidence = code.get(qid)
        if not starters.get(qid) or not isinstance(probes, list) or not all(isinstance(p, dict) and 'variables' in p and 'stdout' in p for p in probes):
            questions[qid] = {'status': 'niet-ondersteund'}
            continue
        if not evidence or evidence.get('state') != 'present' or not evidence.get('quote', '').strip():
            questions[qid] = {'status': 'geen-code', 'code_state': evidence.get('state') if evidence else None}
            continue
        plan[qid] = []
        source, joins[qid] = rejoin_soft_wraps(evidence['quote'])
        fallback, comment_joins[qid] = rejoin_comment_wraps(source)
        for index, probe in enumerate(probes):
            job_id = f'{qid}#{index}'
            jobs.append({'id': job_id, 'variables': probe['variables'], 'code': source,
                         'inputs': starter_inputs(starters[qid], probe['variables']),
                         **({'fallback': fallback} if comment_joins[qid] else {})})
            plan[qid].append((job_id, probe))
    results = run_jobs(jobs) if jobs else {}
    for qid, items in plan.items():
        rows = []
        for job_id, probe in items:
            result = results[job_id]
            rows.append({'variables': probe['variables'], 'expected': probe['stdout'], 'status': result['status'],
                         'stdout': result.get('stdout', ''), 'error': result.get('error'),
                         'strict_pass': result['status'] == 'ok' and outputs_match(result.get('stdout', ''), probe['stdout'], strict),
                         'lenient_pass': result['status'] == 'ok' and outputs_match(result.get('stdout', ''), probe['stdout'], lenient),
                         'pass': result['status'] == 'ok' and outputs_match(result.get('stdout', ''), probe['stdout'], rules)})
        if any(results[job_id].get('fallback') for job_id, _ in items):
            joins[qid] += comment_joins[qid]
        passed = sum(row['pass'] for row in rows)
        questions[qid] = {'status': 'gecontroleerd', 'passed': passed, 'strict_passed': sum(r['strict_pass'] for r in rows),
                          'lenient_passed': sum(r['lenient_pass'] for r in rows),
                          'total': len(rows), 'suggested_functioneel': 1 if passed == len(rows) else 0, 'scenarios': rows}
        if joins[qid]:
            questions[qid]['samengevoegde_regels'] = joins[qid]
    return {'format': FORMAT, 'advisory': True, 'output_matching': rules, 'questions': questions}


def run_for_submission(workspace, submission_id):
    from grading import workflow
    context = workflow.review_context(workspace, submission_id, None)
    result = check(context['baseline'], context['rubric'], context['row'])
    result['baseline_sha256'] = hashlib.sha256(json.dumps(context['baseline'], sort_keys=True, ensure_ascii=False,
                                                          separators=(',', ':')).encode()).hexdigest()
    result['rubric_sha256'] = context['rubric']['rubric_sha256']
    path = context['state_path'].with_name('scenarios.json')
    write_json(path, result)
    return path, result


def load_for_submission(workspace, submission_id):
    from grading import workflow
    context = workflow.review_context(workspace, submission_id, None)
    path = context['state_path'].with_name('scenarios.json')
    if not path.is_file():
        return None
    data = read_json(path)
    return data if data.get('rubric_sha256') == context['rubric']['rubric_sha256'] else None
