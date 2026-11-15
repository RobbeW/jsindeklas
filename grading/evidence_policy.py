"""Shared policy for evidence that can support learner assessment."""


def is_learner_evidence(item):
    """Accept verified learner evidence, including compatible historical records."""
    accepted = (isinstance(item, dict) and item.get('kind') in ('code', 'console', 'canvas')
            and item.get('origin') not in ('platform', 'unknown')
            and item.get('state') == 'present')
    if not accepted:
        return False
    if item.get('kind') == 'console' and item.get('origin') is None:
        # Old baselines predate the explicit provenance field. Recognised
        # guidance stays in the original but cannot establish pupil skill.
        quote = str(item.get('quote') or '')
        first = quote.strip().splitlines()[0] if quote.strip() else ''
        if (first.startswith(('Syntaxfout:', 'Fout:')) or
                'Je code is nog niet uitgevoerd; de testcases zijn nog niet gestart.' in ' '.join(quote.split())):
            return False
    return True
