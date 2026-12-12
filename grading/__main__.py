"""Command line for the offline JavaScript in de Klas grading workflow."""

import argparse
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    raise SystemExit("Gestopt · De nakijkworkflow vraagt Python 3.11 of nieuwer. "
                     "Voer scripts/setup-grading.sh uit en gebruik .venv/bin/python.")
_missing = []
for _module in ("pypdf", "pdfplumber", "yaml", "reportlab", "pypdfium2", "cryptography"):
    try:
        __import__(_module)
    except ImportError:
        _missing.append(_module)
if _missing:
    raise SystemExit("Gestopt · Ontbrekende pakketten: " + ", ".join(_missing) +
                     ". Voer scripts/setup-grading.sh uit en gebruik .venv/bin/python.")

from grading import workflow


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=workflow.DEFAULT_WORKSPACE, help="privémap")
    parser.add_argument("--rubric", default=workflow.DEFAULT_RUBRIC, help="bestandsnaam in rubrics/ (standaard: automatisch volgens de toetsversie)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-kerst2026", help="maak drie conceptsleutels voor D02 zonder bestaande sleutels te wijzigen")
    commands.add_parser("intake", help="controleer de inzendingen uit intake/manifest.json")
    prepare = commands.add_parser("prepare", help="maak het nakijkdossier van een aanvaarde inzending")
    prepare.add_argument("submission")
    preview = commands.add_parser("preview", help="maak een privévoorvertoning van de huidige versie")
    preview.add_argument("submission")
    release = commands.add_parser("release", help="plaats een nagekeken set in de privémap voor de leerling")
    release.add_argument("submission")
    release.add_argument("--revision", type=int, required=True)
    commands.add_parser("overview", help="schrijf het privéoverzicht voor de leerkracht")
    draft = commands.add_parser("draft-class", help="leg conceptpunten en -feedback van een hele klas vast en maak voorvertoningen")
    draft.add_argument("--class", dest="class_id", required=True)
    draft.add_argument("--drafts", type=Path, required=True, help="map met <submission_id>/marks.json en feedback.json")
    draft.add_argument("--actor", default="Claude (conceptvoorstel)")
    draft.add_argument("--blanks-open", action="store_true", help="laat blanco antwoordzones open tot de bronverklaring (standaard: meteen 0 volgens de rubriek)")
    final = commands.add_parser("finalise-class", help="bevestig, keur goed en geef een hele klas vrij")
    final.add_argument("--class", dest="class_id", required=True)
    final.add_argument("--actor", required=True)
    final.add_argument("--reason", required=True)
    final.add_argument("--attest", action="store_true", help="leg ook de bronverklaring vast: originele pdf's en blanco antwoorden gecontroleerd")
    waive = commands.add_parser("approve-unreviewed", help="alleen op uitdrukkelijke instructie van de leerkracht: keur goed zonder menselijke controle")
    target = waive.add_mutually_exclusive_group(required=True)
    target.add_argument("--submission")
    target.add_argument("--class", dest="class_id")
    waive.add_argument("--confirmed-by", required=True, help="naam van de leerkracht die de controle overslaat")
    waive.add_argument("--reason", required=True, help="reden, minstens 10 tekens")
    waive.add_argument("--release", action="store_true", help="geef de goedgekeurde inzendingen ook meteen vrij")
    export = commands.add_parser("export-class", help="voeg de vrijgegeven feedbackkaarten van een klas samen tot één pdf")
    export.add_argument("--class", dest="class_id", required=True)
    export.add_argument("--out", type=Path)
    export.add_argument("--no-duplex", action="store_true", help="geen witte pagina's tussen kaarten")
    report = commands.add_parser("class-report", help="klasrapport voor de leerkracht: gemiddelden, veelvoorkomende werkpunten, scenario's")
    report.add_argument("--class", dest="class_id", required=True)
    page = commands.add_parser("review-page", help="maak de lokale nakijkpagina van een klas (alleen privé openen)")
    page.add_argument("--class", dest="class_id", required=True)
    apply = commands.add_parser("apply-decisions", help="leg de beslissingen uit de nakijkpagina vast en geef goedgekeurde inzendingen vrij")
    apply.add_argument("file", type=Path)
    apply.add_argument("--actor", required=True)
    scen = commands.add_parser("scenarios", help="voer de scenario's van de sleutel adviserend uit in een sandbox (alleen voor de leerkracht)")
    scen.add_argument("submission", nargs="?")
    scen.add_argument("--class", dest="class_id", help="alle aanvaarde inzendingen van deze klas")
    dash = commands.add_parser("dashboard", help="offline feedbackpagina: klasoverzicht en per leerling een versleutelde feedbackkaart")
    dash.add_argument("--roster", type=Path,
                      help="klaslijst met geboortedatum: Smartschool-Profiel .docx, CSV of een map daarmee ")
    dash.add_argument("--class", dest="class_ids", action="append", help="alleen deze klas (herhaalbaar; standaard alle klassen)")
    dash.add_argument("--output", type=Path, help="HTML-bestand (standaard reports/dashboard/feedback-dashboard.html)")
    dash.add_argument("--title", default="Toets Hoofdstuk 3 · De Selectie")
    dash.add_argument("--include-pending", action="store_true",
                      help="ook niet-goedgekeurde beoordelingen, als voorlopig gemarkeerd (alleen ter controle)")
    lms = commands.add_parser("import-lms", help="haal één klas uit een zip van het schoolplatform en vul het manifest aan")
    lms.add_argument("zip", type=Path)
    lms.add_argument("--class", dest="class_id", required=True, help="klasmap in de zip, bv. 2A")
    lms.add_argument("--batch", required=True, help="nieuwe submap onder submissions/")
    lms.add_argument("--assessment", default="toets_3", help="toets_3 of kerstexamen2026 (alle versies A/B/C samen)")
    lms.add_argument("--attempt", default="eerste")
    from grading import panel
    panel.add_commands(commands)
    from grading.reviewer import add_commands
    add_commands(commands)
    args = parser.parse_args(argv)
    try:
        workspace = workflow.workspace_path(args.workspace)
        if args.command == "init-kerst2026":
            from grading.kerstexamen import initialise
            initialise(workspace)
            return 0
        if args.command == "intake":
            rows = workflow.intake(workspace)
            for row in rows:
                identifier = row.get("submission_id", "—")
                print(f"{row['disposition']}\t{identifier}\t{', '.join(row['reasons'])}")
            return 0
        if args.command == "prepare":
            baseline = workflow.prepare(workspace, args.submission, args.rubric)
            print(f"Nakijkdossier klaar · {len(baseline['score']['criteria'])} criteria")
            return 0
        if args.command == "preview":
            print(workflow.preview(workspace, args.submission, args.rubric))
            return 0
        if args.command == "release":
            print(workflow.release(workspace, args.submission, args.revision, args.rubric))
            return 0
        if args.command in ("draft-class", "finalise-class"):
            from grading import classwork
            if args.command == "draft-class":
                rows = classwork.draft_class(workspace, args.class_id, args.drafts, args.actor, not args.blanks_open)
            else:
                rows = classwork.finalise_class(workspace, args.class_id, args.actor, args.reason, args.attest)
            for row, status in rows:
                print(f"{row['learner']['name']}\t{status}")
            return 0
        if args.command == "approve-unreviewed":
            from grading import classwork
            for row, status in classwork.approve_unreviewed(workspace, args.confirmed_by, args.reason, args.class_id,
                                                            args.submission, args.release):
                print(f"{row['learner']['name']}\t{status}")
            return 0
        if args.command == "scenarios":
            from grading import scenarios
            from grading.classwork import class_rows, _ensure_baseline
            if bool(args.submission) == bool(args.class_id):
                raise ValueError("Geef een inzending of --class op.")
            targets = [r["submission_id"] for r in class_rows(workspace, args.class_id)] if args.class_id else [args.submission]
            for submission in targets:
                _ensure_baseline(workspace, submission)
                _, result = scenarios.run_for_submission(workspace, submission)
                cells = []
                for qid, item in result["questions"].items():
                    cells.append(f"{qid[-2:]}:{item['passed']}/{item['total']}" if item["status"] == "gecontroleerd" else f"{qid[-2:]}:—")
                print(f"{submission[:16]}\t" + " ".join(cells))
            return 0
        if args.command == "review-page":
            from grading.reviewpage import build_review_page
            print(build_review_page(workspace, args.class_id))
            return 0
        if args.command == "apply-decisions":
            from grading.reviewpage import apply_decisions
            for name, status in apply_decisions(workspace, args.file, args.actor):
                print(f"{name}\t{status}")
            return 0
        if args.command == "class-report":
            from grading.classwork import class_report
            print(class_report(workspace, args.class_id))
            return 0
        if args.command == "export-class":
            from grading.classwork import export_class
            print(export_class(workspace, args.class_id, args.out, not args.no_duplex))
            return 0
        if args.command == "dashboard":
            from grading.dashboard import build
            if not args.roster:
                raise ValueError("Geef --roster op: de klaslijst met geboortedatum.")
            result = build(workspace, args.roster, args.output, class_ids=args.class_ids, title=args.title,
                           include_pending=args.include_pending)
            print(f"Dashboard: {result['dashboard']} ({result['bytes'] // 1024} kB)")
            print(f"{result['learnerCards']} feedbackkaarten"
                  + (f", waarvan {result['provisionalCards']} voorlopig" if result['provisionalCards'] else "")
                  + f" · {result['rosterWithoutReview']} leerlingen zonder kaart"
                  + f" · {result['unmatchedReviews']} niet gekoppeld · {result['conflicts']} dubbel")
            if result["skipped"]["nietGoedgekeurd"]:
                print(f"{result['skipped']['nietGoedgekeurd']} beoordelingen nog niet goedgekeurd en weggelaten.")
            print(f"Controleer vóór het delen: {result['matchReport']}")
            return 0
        if args.command == "import-lms":
            from grading.roster import import_lms
            rows = import_lms(workspace, args.zip, args.class_id, args.batch, args.assessment, args.attempt)
            for row in rows:
                note = "" if row["status"] == "match" else "  ← niet in het manifest; controleer en voeg zelf toe"
                print(f"{row['status']}\t{row['folder']}\t{row.get('cover_name') or '—'}\t{row.get('cover_class') or '—'}{note}")
            accepted = sum(row["status"] == "match" and bool(row.get("cover_class")) for row in rows)
            print(f"{accepted} van {len(rows)} inzendingen toegevoegd. Voer nu 'intake' uit.")
            return 0
        if args.command == "overview":
            print(workflow.overview(workspace, args.rubric))
            return 0
        args.handler(workspace, args)
        return 0
    except (OSError, ValueError, KeyError) as exc:
        print(f"Gestopt · {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
