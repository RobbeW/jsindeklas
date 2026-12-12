# Shared grading review contract (jsindeklas ↔ Delphi)

Version 1 · 2026-12-12. Both grading pipelines implement these rules. The same file is kept in
`jsindeklas/docs/grading-review-contract.md` and `delphi/eval_grading/REVIEW_CONTRACT.md`; change both together.
The pipelines differ in shape: jsindeklas reviews one student at a time on selected questions, while Delphi grades
every submission of one exercise in one packet. The rules below apply to both shapes.

Neither CLI calls a model. Agents are started by the Director (Claude Code or Codex) and exchange files with the CLI.
The CLI checks what it can check; the rest is procedure, marked **(procedure)**.

## C1 · Panels are bound to their inputs

- Every panel or review case has an id that is a SHA-256 over its canonical input: the packet content, the
  workspace/baseline revision, the threshold and margin, and any flags.
- Applying refuses a case whose packet, key map, grade files or student revision changed since export.
- Every applied run keeps its own audit file named by the digest of all replies (graders + Director). A later run
  never overwrites an earlier audit. A "latest notes" file for the UI may exist next to the audits.

## C2 · Graders, effort ladder and sequential runs

- Round 1 has three graders at **low, medium and high** reasoning effort (`laag`, `midden`, `hoog`) plus a Director.
  Round 2 has three new graders on the same ladder plus a Co-Director.
- Models come from the project's `.harness/models.json` (`claude` section): graders use the worker model, Director and
  Co-Director use the director model. Each reply records its actor, model and effort.
- Graders never see each other's output and never see the draft points or earlier-round scores.
  The Director sees the three grader replies, the code and the draft. **(procedure, partly checked: the packet for
  graders contains no draft or earlier scores)**
- **Only one subagent runs at a time** (`laag` → `midden` → `hoog` → Director), never in the background in parallel,
  unless the user explicitly says otherwise in the current chat. **(procedure)**

## C3 · Disagreement is measured, not guessed

Per submission × question/exercise × criterion, with `L` the sorted allowed levels of that criterion and `idx(p)` the
position of `p` in `L`:

- `spread = max(idx) − min(idx)` over the three graders (a missing grader score counts as major);
- `director_outside = idx(director) < min(idx) or idx(director) > max(idx)`.

Classification per case (one student's question in jsindeklas, one submission of an exercise in Delphi):

| Class | Rule |
|---|---|
| `unanimous` | every criterion has spread 0 |
| `disputed` | some criterion has spread ≥ 1, none is major |
| `major` | some criterion has spread ≥ 2, or the Director is outside the graders' range, or a grader score is missing |

For a `disputed` or `major` case the Director must write a dissent explanation of at least 10 characters (why the
rejected advice is less convincing). The CLI refuses the verdict without it. The Director never averages and does not
follow the majority or the `hoog` grader by default.

## C4 · At-risk students are gated

- `pass_points` = the pass mark in points (jsindeklas: `pass_percent × maximum / 100` from the calibrated key, default 50%;
  Delphi: the exam's `pass_mark`, default half the maximum).
- `margin` = review margin in points (key/exam setting, default 1).
- A student is **at risk** when the total is complete (nothing pending) and `earned < pass_points` or
  `|earned − pass_points| ≤ margin`.
- An at-risk student needs a full round 1 (all readable questions/exercises) before approval.
  Extra selection flags (`--pass-percent`, `--pass-mark`, `--question`, `--exercise`) can only add work, never remove
  this gate.

## C5 · Round 2: blind reread plus Co-Director

Round 2 is **due** for a student after round 1 when any of these holds:

1. the student is still at risk (C4);
2. a round-1 case of the student is `major` (C3);
3. the student is drawn in the stratified sample (C6);
4. the teacher asks for it.

Round 2 content:

- the three new graders get a **blind** packet: assignment, code, rubric and levels, test/scenario summary. No draft
  points, no round-1 decision, no earlier grader replies;
- the Co-Director gets the blind packet, the three new replies and the round-1 Director decision with its reasons,
  and decides per criterion with the same dissent rule as C3;
- applying round 2 writes an **unapproved** draft revision under the Co-Director's actor. No scores are typed over by
  hand.

A due round 2 blocks approval until it is applied, or until the teacher waives it with a recorded name and reason.

## C6 · Stratified and blind sampling

- Stratified sample over complete student totals: population SD (`pstdev`), band =
  `bisect_right((-2, -1, 0, 1, 2), (earned − mean) / sd)` (0 when sd = 0), six bands, sample size default
  `max(1, round(n / 3))`, proportional largest-remainder seats, every populated band gets a seat when the sample size
  allows, students within a band ordered by
  `sha256(json.dumps([seed, student_id], ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())`,
  default seed `v1`.
- Blind focus: the two questions/exercises with the highest share of `disputed` + `major` round-1 cases (ties by id)
  receive up to six extra unanimous cases, interleaved by class and full-marks status in hash order.
- Both pipelines test against the same vectors (`stratified_vectors.json`) and must reproduce them exactly.

## C7 · Two agent rounds; the teacher is the third round

- Round 1 runs again only when the marks change after it (a new at-risk total requires a full round 1 again). At most one applied round 2 per student in a workspace. No third agent round.
- After round 2, only the teacher changes scores.

## C8 · Human end validation, and the opt-in skip

- Default: the teacher checks every criterion, confirms the source and approves. Agents never approve.
- **Opt-in skip:** only when the user explicitly instructs it in the current chat, the Director may run the CLI's
  skip command, which approves without per-criterion teacher checks or source confirmation. It requires a
  `--confirmed-by` name and a `--reason`. It still refuses when C4/C5 gates are open, points are pending, or a technical
  safety check fails. The history records `human_review: "waived"` with name and reason, and the review page and
  reports show that the release was approved without human review. **(The decision to skip is the user's; the CLI
  only records and enforces the remaining gates.)**
