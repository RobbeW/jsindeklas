"""Pure measure of disagreement between the three graders and the Director (review contract, rule C3)."""

GRADERS = ('laag', 'midden', 'hoog')
CLASSES = ('unanimous', 'disputed', 'major')
MIN_DISSENT = 10


def _index(points, allowed):
    if type(points) not in (int, float) or points not in allowed:
        return None
    return allowed.index(points)


def classify(levels, graders, director):
    """Return 'unanimous', 'disputed' or 'major' for one student's question.

    levels: {criterion: [allowed points]}; graders: {laag|midden|hoog: {criterion: points} | None};
    director: {criterion: points}. A missing or invalid grader score, a spread of two or more allowed
    levels, or a Director score outside the graders' range makes the question major.
    """
    result = 'unanimous'
    for criterion, allowed in levels.items():
        allowed = sorted(allowed)
        positions = []
        for level in GRADERS:
            row = (graders or {}).get(level)
            position = _index(row.get(criterion) if isinstance(row, dict) else None, allowed)
            if position is None:
                return 'major'
            positions.append(position)
        low, high = min(positions), max(positions)
        if high - low >= 2:
            return 'major'
        if high - low == 1:
            result = 'disputed'
        chosen = _index((director or {}).get(criterion), allowed)
        if chosen is None or not low <= chosen <= high:
            return 'major'
    return result


def needs_dissent(label):
    return label != 'unanimous'


def counts(classes):
    return {label: sum(value == label for value in classes.values()) for label in CLASSES}
