"""Local, teacher-only review page per class and import of the decisions it exports.

``review-page`` writes one self-contained HTML file (no network, no external resources) into
the private teacher reports. The teacher opens it locally, compares each pupil with the
original PDF, adjusts marks, ticks the source check and approval, and downloads a decisions
file. ``apply-decisions`` records exactly those decisions through the normal review store,
refusing pupils whose review changed after the page was made.
"""
import html
import json
from datetime import datetime, timezone

from grading import review_store, workflow
from grading.classwork import _mutate, _state, class_rows, blockers as classwork_blockers
from grading.common import read_json
from grading.panel import round2_open
from grading.reports import CRITERION_LABELS, QUESTION_TITLES
from grading.scenarios import load_for_submission

FORMAT = 'jsik-decisions-v1'
_CSS = """
:root{--brand:#5200FF;--ink:#160033;--muted:#625B70;--panel:#F5F1FF;--rule:#E2DDEA;--bg:#fff;--ok:#0a7d38;--bad:#b3261e}
@media (prefers-color-scheme:dark){:root{--ink:#EDE8F7;--muted:#B6AEC7;--panel:#221a35;--rule:#3a3150;--bg:#140f20;--ok:#5fd18b;--bad:#ff8a80}}
*{box-sizing:border-box}body{margin:0;font:15px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;color:var(--ink);background:var(--bg)}
header{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--rule);padding:12px 16px;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
header h1{font-size:18px;margin:0;color:var(--brand)}header .grow{flex:1}button{font:inherit;border:0;border-radius:8px;padding:8px 14px;background:var(--brand);color:#fff;cursor:pointer}
button:focus-visible,select:focus-visible,input:focus-visible,a:focus-visible{outline:3px solid var(--brand);outline-offset:2px}
nav{padding:8px 16px;display:flex;flex-wrap:wrap;gap:6px}nav a{font-size:13px;color:var(--ink);background:var(--panel);border-radius:999px;padding:3px 10px;text-decoration:none}
nav a.done{background:var(--brand);color:#fff}
section.pupil{margin:16px;border:1px solid var(--rule);border-radius:12px;padding:12px 16px}
.pupil h2{margin:0 0 4px;font-size:17px}.meta{color:var(--muted);font-size:13px}.total{font-weight:700;color:var(--brand)}
details{border-top:1px solid var(--rule);padding:6px 0}summary{cursor:pointer;font-weight:600}
pre{background:var(--panel);padding:8px;border-radius:8px;overflow:auto;font-size:13px;white-space:pre-wrap}
table{border-collapse:collapse;width:100%;font-size:13px}td,th{border-bottom:1px solid var(--rule);padding:4px 6px;text-align:left;vertical-align:top}
.adv-ok{color:var(--ok)}.adv-bad{color:var(--bad)}.checks{display:flex;gap:18px;flex-wrap:wrap;margin-top:8px}
a{color:var(--brand)}@media (prefers-color-scheme:dark){a{color:#B9A3FF}}select{font:inherit}.changed{outline:2px solid var(--brand);border-radius:4px}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
"""
_JS = """
const meta = JSON.parse(document.getElementById('meta').textContent);
const decisions = {};
function collect() {
  document.querySelectorAll('section.pupil').forEach(sec => {
    const sid = sec.dataset.sid, marks = {};
    sec.querySelectorAll('select[data-cid]').forEach(sel => {
      const changed = sel.value !== sel.dataset.orig;
      sel.classList.toggle('changed', changed);
      if (changed) marks[sel.dataset.cid] = Number(sel.value);
    });
    let total = 0; sec.querySelectorAll('select[data-cid]').forEach(sel => total += Number(sel.value));
    sec.querySelector('.total').textContent = String(total).replace('.', ',') + ' / ' + sec.dataset.max;
    const checked = sec.querySelector('.src').checked, approve = sec.querySelector('.ok').checked;
    decisions[sid] = { revision: Number(sec.dataset.rev), source_checked: checked, approve, marks };
    document.querySelector(`nav a[href="#${sid}"]`).classList.toggle('done', checked && approve);
  });
}
document.addEventListener('change', collect); collect();
document.getElementById('download').addEventListener('click', () => {
  collect();
  const data = { format: meta.format, class_id: meta.class_id, created: meta.created, submissions: decisions };
  const blob = new Blob([JSON.stringify(data, null, 1)], { type: 'application/json' });
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
  a.download = `beslissingen-${meta.class_id}.json`; a.click(); URL.revokeObjectURL(a.href);
});
"""


def _e(value):
    return html.escape(str(value if value is not None else ''))


def _points(value):
    return f'{value:g}'.replace('.', ',')


def build_review_page(workspace, class_id):
    rows = class_rows(workspace, class_id)
    sections, nav = [], []
    for row in rows:
        sid = row['submission_id']
        context, snapshot = _state(workspace, sid)
        advisory = (load_for_submission(workspace, sid) or {}).get('questions', {})
        evidence = {(e['question_id'], e['kind']): e for e in context['baseline']['evidence']}
        name = row['learner']['name']
        nav.append(f'<a href="#{_e(sid)}">{_e(name)}</a>')
        body = []
        for qid in sorted({c['question_id'] for c in snapshot['score']['criteria']}):
            code = evidence.get((qid, 'code'), {})
            console = evidence.get((qid, 'console'), {})
            advice = advisory.get(qid, {})
            if advice.get('status') == 'gecontroleerd':
                ok = advice['lenient_passed'] == advice['total']
                failed = [s for s in advice['scenarios'] if not s['lenient_pass']][:3]
                lines = ''.join(f"<li>{_e(json.dumps(s['variables'], ensure_ascii=False))}: verwacht “{_e(s['expected'])}”, "
                                f"kreeg “{_e(s['stdout'] or s.get('error') or s['status'])}”</li>" for s in failed)
                advice_html = (f"<p class='{'adv-ok' if ok else 'adv-bad'}'>Scenario-advies: {advice['lenient_passed']}/{advice['total']} "
                               f"(soepel), {advice['strict_passed']}/{advice['total']} (strikt) · voorstel functioneel {1 if ok else 0}"
                               f"{f' · {n} afgebroken pdf-regel(s) samengevoegd' if (n := advice.get('samengevoegde_regels')) else ''}</p>"
                               + (f'<ul>{lines}</ul>' if lines else ''))
            else:
                advice_html = f"<p class='meta'>Scenario-advies: {_e(advice.get('status', 'niet uitgevoerd'))}</p>"
            table = ['<table><tr><th>Criterium</th><th>Punten</th><th>Reden</th></tr>']
            q_points = q_max = 0
            for criterion in [c for c in snapshot['score']['criteria'] if c['question_id'] == qid]:
                cid = criterion['criterion_id']
                current = criterion['raw_points']
                q_points += current or 0
                q_max += criterion['effective_max']
                options = ''.join(f"<option value='{lvl:g}'{' selected' if current == lvl else ''}>{_points(lvl)}</option>"
                                  for lvl in criterion['levels'])
                if current is None:
                    options = "<option value='' selected>—</option>" + options
                label = CRITERION_LABELS.get(cid.split('.', 1)[1], cid)
                table.append(f"<tr><td>{_e(label)}</td><td><select aria-label='{_e(label)} {_e(QUESTION_TITLES.get(qid, qid))}' "
                             f"data-cid='{_e(cid)}' data-orig='{'' if current is None else f'{current:g}'}'>{options}</select> / {_points(criterion['effective_max'])}</td>"
                             f"<td>{_e(criterion['rationale'])}</td></tr>")
            table.append('</table>')
            state = code.get('state', '—')
            body.append(f"<details{' open' if state == 'present' else ''}><summary>{_e(QUESTION_TITLES.get(qid, qid))} · "
                        f"{_points(q_points)}/{_points(q_max)}{' · blanco' if state == 'proven_blank' else ''}</summary>"
                        f"<pre>{_e(code.get('quote') or '(geen code)')}</pre>"
                        f"<p class='meta'>Console-uitvoer: {_e(console.get('quote') or '(niet beschikbaar)')}</p>"
                        f"{advice_html}{''.join(table)}</details>")
        attested = bool(snapshot['source_attestation'])
        approved = review_store.current_approval(snapshot)
        waived = review_store.waived_approval(snapshot)
        panel = snapshot.get('panel')
        status = (' · volledige panelbeoordeling vereist' if review_store.needs_panel(snapshot)
                  else ' · Co-Director beoordeeld' if panel and panel['round'] == 2
                  else ' · Director beoordeeld' if panel else '')
        due = round2_open(workspace, snapshot)
        if due:
            status += ' · ronde 2 verplicht: ' + '; '.join(due)
        source = context['source'].resolve().as_uri()
        sections.append(
            f"<section class='pupil' id='{_e(sid)}' data-sid='{_e(sid)}' data-rev='{snapshot['revision']}' "
            f"data-max='{snapshot['score']['totals']['maximum']:g}'>"
            f"<h2>{_e(name)} <span class='total'></span></h2>"
            f"<p class='meta'>{_e(row['learner']['class_name'])} · revisie {snapshot['revision']} · "
            f"<a href='{_e(source)}' target='_blank' rel='noopener'>originele pdf openen</a>"
            f"{' · Vrijgegeven zonder menselijke controle' if waived else ' · al goedgekeurd' if approved else ''}{status}</p>{''.join(body)}"
            f"<div class='checks'><label><input type='checkbox' class='src'{' checked' if attested else ''}> "
            f"Originele pdf en lege oefeningen gecontroleerd</label>"
            f"<label><input type='checkbox' class='ok'{' checked' if approved and not waived else ''}> Punten en totaal goedgekeurd</label></div></section>")
    meta = {'format': FORMAT, 'class_id': class_id, 'created': datetime.now(timezone.utc).isoformat()}
    page = (f"<!doctype html><html lang='nl'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:\">"
            f"<title>Nakijken {_e(class_id)}</title><style>{_CSS}</style></head><body>"
            f"<header><h1>Nakijken {_e(class_id)}</h1><span class='grow meta'>Alleen lokaal en privé openen. "
            f"Wijzigingen worden pas bewaard via apply-decisions.</span><button id='download'>Beslissingen downloaden</button></header>"
            f"<nav aria-label='Leerlingen'>{''.join(nav)}</nav><main>{''.join(sections)}</main>"
            f"<script type='application/json' id='meta'>{json.dumps(meta)}</script><script>{_JS}</script></body></html>")
    out = workflow.private_path(workspace, f'reports/teacher/nakijkpagina-{class_id}.html')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding='utf-8')
    return out


def apply_decisions(workspace, decisions_path, actor):
    data = read_json(decisions_path)
    if data.get('format') != FORMAT or not isinstance(data.get('submissions'), dict):
        raise ValueError('Onbekend beslissingenbestand.')
    known = {row['submission_id']: row for row in class_rows(workspace, data['class_id'])}
    report = []
    for sid, decision in data['submissions'].items():
        row = known.get(sid)
        if row is None:
            raise ValueError(f'Onbekende inzending in beslissingen: {sid}')
        name = row['learner']['name']
        context, snapshot = _state(workspace, sid)
        if snapshot['revision'] != decision.get('revision'):
            report.append((name, f"overgeslagen: revisie {snapshot['revision']} ≠ {decision.get('revision')} (maak de pagina opnieuw)"))
            continue
        reason = 'Nakijkpagina (leerkracht)'
        if decision.get('marks'):
            by_id = {m['criterion_id']: dict(m) for m in snapshot['marks']}
            levels = {c['criterion_id']: c['levels'] for c in snapshot['score']['criteria']}
            code = {e['question_id']: e['evidence_id'] for e in context['baseline']['evidence'] if e.get('kind') == 'code'}
            for cid, points in decision['marks'].items():
                if cid not in levels or points not in levels[cid]:
                    raise ValueError(f'Ongeldige punten voor {cid}.')
                mark = by_id.setdefault(cid, {'criterion_id': cid, 'evidence_ids': [code[cid.rsplit('.', 1)[0]]], 'rationale': ''})
                note = 'Aangepast door de leerkracht in de nakijkpagina.'
                mark['points'] = points
                mark['rationale'] = (mark.get('rationale', '').strip() + ' ' + note).strip()
            snapshot = _mutate(workspace, sid, actor, f'{reason}: punten aangepast', 'marks',
                               {'marks': list(by_id.values()), 'checked_ids': []})
        if decision.get('source_checked') and not snapshot['source_attestation']:
            snapshot = _mutate(workspace, sid, actor, f'{reason}: originele pdf en lege antwoordzones gecontroleerd', 'attest', {})
        if not decision.get('approve'):
            report.append((name, 'bewaard, nog niet goedgekeurd'))
            continue
        found = classwork_blockers(workspace, snapshot)
        if found:
            report.append((name, found[0]))
            continue
        ids = {c['criterion_id'] for c in snapshot['score']['criteria']}
        if set(snapshot['checked_ids']) != ids:
            snapshot = _mutate(workspace, sid, actor, f'{reason}: alle criteria nagekeken', 'marks',
                               {'marks': snapshot['marks'], 'checked_ids': sorted(ids)})
        if not review_store.current_approval(snapshot):
            snapshot = _mutate(workspace, sid, actor, f'{reason}: criteria en totaal goedgekeurd', 'approve', {})
        from grading.release import release_status
        if release_status(workflow.private_path(workspace, 'reports'), sid, snapshot) != 'current':
            workflow.release(workspace, sid, snapshot['revision'], None)
        totals = snapshot['score']['totals']
        report.append((name, f"goedgekeurd en vrijgegeven · {totals['earned']:g}/{totals['maximum']:g}"))
    return report
