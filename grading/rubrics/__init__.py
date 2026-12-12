"""Load and validate revision-bound, teacher-authored private rubrics."""
import hashlib
import math
import re
from pathlib import Path

from grading.intake import route_config


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def load_rubric(path, registration):
    """Return a validated rubric and the SHA-256 of its exact YAML bytes."""
    if not isinstance(registration, dict) or registration.get('disposition') != 'accepted':
        raise ValueError('accepted matching registration required')
    binding = registration.get('binding')
    config = route_config(binding, registration.get('route_fingerprint'))
    if config is None:
        raise ValueError('accepted matching registration required')
    import yaml  # Optional until a rubric is actually loaded.
    data = Path(path).read_bytes()
    try:
        rubric = yaml.safe_load(data)
    except yaml.YAMLError as exc:
        raise ValueError('invalid rubric YAML') from exc
    if not isinstance(rubric, dict):
        raise ValueError('rubric must be a mapping')
    for key in ('schema_version', 'rubric_id', 'assessment_id', 'variant', 'revision',
                'prompt_source_blob', 'status', 'teacher_calibration_gate', 'total_max',
                'question_max', 'score_step', 'caps', 'criteria', 'questions'):
        if key not in rubric:
            raise ValueError('missing rubric field: ' + key)
    if rubric['schema_version'] != '1.0' or any(not isinstance(rubric[k], str) or not rubric[k].strip() for k in ('rubric_id', 'status')):
        raise ValueError('invalid rubric identity')
    if any(rubric[k] != binding[k] for k in ('assessment_id', 'variant', 'revision')) or rubric['prompt_source_blob'] != config['source_blob']:
        raise ValueError('rubric binding mismatch')
    if rubric['caps'] not in ([], {}):
        raise ValueError('caps are out of scope')
    short_exam = binding['assessment_id'] == 'kerstexamen2026' and rubric['question_max'] == 3
    if ((not short_exam and rubric['question_max'] != 5) or rubric['score_step'] != 0.5
            or rubric['total_max'] != rubric['question_max'] * len(config['questions'])):
        raise ValueError('invalid score budget')
    criteria = rubric['criteria']
    if not isinstance(criteria, dict) or len(criteria) != 4:
        raise ValueError('four criteria required')
    for suffix, item in criteria.items():
        if not isinstance(suffix, str) or not suffix or ':' in suffix or not isinstance(item, dict):
            raise ValueError('invalid criterion')
        levels = item.get('levels')
        if not isinstance(levels, list) or any(not _number(x) for x in levels):
            raise ValueError('invalid levels')
    required_levels = {
        'functioneel': (1, (0, 1)),
        'leesbaar': (1, (0, .5, 1)),
        'programmeerconcept': (2, (0, 1, 2)),
        'wiskundeconcept': (1, (0, .5, 1)),
    }
    if short_exam:
        required_levels.update(leesbaar=(.5, (0, .5)), programmeerconcept=(1, (0, .5, 1)),
                               wiskundeconcept=(.5, (0, .5)))
    if {k: (v.get('max'), tuple(v['levels'])) for k, v in criteria.items()} != required_levels:
        raise ValueError('invalid criterion maxima or levels')
    questions = rubric['questions']
    if not isinstance(questions, dict) or set(questions) != {q['id'] for q in config['questions']}:
        raise ValueError('question IDs mismatch')
    for question in questions.values():
        if not isinstance(question, dict) or any(k not in question for k in ('functioneel', 'programmeerankers', 'wiskundeconcept', 'probes')) or not isinstance(question['programmeerankers'], list) or len(question['programmeerankers']) != 2:
            raise ValueError('invalid question specification')
    # Validate optional sections without adding derived keys: the loaded mapping is fingerprinted.
    output_matching(rubric)
    error_catalog(rubric)
    rubric['rubric_sha256'] = hashlib.sha256(data).hexdigest()
    return rubric


MATCHING_DEFAULT = {'case': 'strict', 'punctuation': 'strict', 'whitespace': 'strict', 'numeric_tolerance': 0}


def output_matching(rubric):
    """Optional teacher decision on how exactly printed output must match a scenario."""
    value = rubric.get('output_matching')
    if value is None:
        return dict(MATCHING_DEFAULT)
    if not isinstance(value, dict) or set(value) - set(MATCHING_DEFAULT):
        raise ValueError('invalid output_matching')
    result = {**MATCHING_DEFAULT, **value}
    if isinstance(result['numeric_tolerance'], str):
        # PyYAML reads exponent notation without a dot (1e-09, as JSON writes it) as text.
        try:
            result['numeric_tolerance'] = float(result['numeric_tolerance'])
        except ValueError:
            raise ValueError('invalid numeric_tolerance') from None
    if any(result[k] not in ('strict', 'lenient') for k in ('case', 'punctuation', 'whitespace')):
        raise ValueError('output_matching uses strict or lenient')
    if not _number(result['numeric_tolerance']) or not 0 <= result['numeric_tolerance'] < 1:
        raise ValueError('invalid numeric_tolerance')
    return result


def error_catalog(rubric):
    """Optional list of common errors; each error affects exactly one criterion (no double deduction)."""
    value, criteria = rubric.get('error_catalog'), rubric['criteria']
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError('invalid error_catalog')
    for key, item in value.items():
        if (not isinstance(key, str) or not key or not isinstance(item, dict)
                or item.get('criterion') not in criteria
                or any(not isinstance(item.get(k), str) or not item[k].strip()
                       for k in ('description', 'title', 'observation', 'correction'))):
            raise ValueError(f'invalid error_catalog entry: {key}')
        if any(re.search(r'\b(?:let|const)\s+[A-Za-z_$]', item[k]) for k in ('observation', 'correction')):
            raise ValueError(f'error_catalog uses var, not let/const: {key}')
        if 'max_deduction' in item and (not _number(item['max_deduction']) or item['max_deduction'] <= 0):
            raise ValueError(f'invalid max_deduction: {key}')
    return value
