# The facts eval

Decides whether self's first module, `facts`, enters: whether it beats Claude Code alone at keeping and answering a person's facts, and how it compares with two upstream candidates. `claude plugin eval` cannot ingest a folder and then ask questions in fresh sessions, so this is a harness of its own (almighty's method, step 3). It stays off `main` (step 7).

| Arm | What loads | Set up by `arms.sh` |
|---|---|---|
| N | Claude Code alone | nothing |
| O | [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian) at `c4caf86` | local marketplace, `--scope project`, `CLAUDE_OBSIDIAN_SESSION_CONTEXT=1`; `~/self` initialised as its vault |
| W | [obsidian-wiki](https://github.com/Ar9av/obsidian-wiki) at `9882997` | its full install at user level, `obsidian-wiki setup --vault ~/self/wiki`, with its session hooks; its CLI from the clone |
| F | self's `facts` module | local marketplace, `--scope project`; refused until `modules/facts` exists |

If a project-scope install fails, the arm falls back to `--plugin-dir`, and its N4 is reported as not applicable. If a vendor's setup refuses the workspace or needs the network, set-up stops before any session.

Every arm gets the same raw `inbox/` and the same pinned model. `gen.py` writes it: about 410 SPECIMEN documents of an invented person from 2016-01 to 2026-11, built from one timeline. They include chained bank statements with an unannounced switch of bank, three employers, four homes, three passports, an ID card with an altered copy, a corrected tax notice, a sibling, a look-alike, two undated notes with different mobile numbers, a PIN and no blood type. Before it writes the manifest, `gen.py` audits its own text and exits non-zero if a trap does not hold. The manifest also keeps each document's text, which the citation graders read.

Every arm gets the same request text, each through its documented entry points. An arm's command, plus one space, goes before the text of the ingest sessions (S1, S2) and of the questions about the person (Q1–Q12, P1–P3). The tasks (Q13, Q14) and the controls (N1, N2, N4) are the text alone for every arm, since no arm documents a command for them. Setup follows each arm's docs, with the approval given as the person would give it, and calls no model:

- **N** has no commands.
- **F** is designed for plain requests, through its hook. Its setup is the first-use setup.
- **O** gets its vault from its deterministic core, as `/claude-obsidian:wiki` makes it once the person approves. `scripts/claude-obsidian.py init ~/self` runs as a dry run, then with `--apply` and the dry run's `approved_plan_sha256`. `inbox/` is its staging folder. Ingest is `/claude-obsidian:wiki-ingest`, and questions are `/claude-obsidian:wiki-query`.
- **W** gets its full install, not the skills-only plugin. `obsidian-wiki setup --vault ~/self/wiki` runs from the pinned clone, as pip would run it. It writes its skills and session hooks into Claude's user config at `~/.claude`, which in the box links to the box's config, as on a real machine. Ingest is `/wiki-ingest inbox/`, and questions are `/wiki-query`. By design W is global and loads in every folder: N4 records that, as a legitimate result.

The first O and W runs got the plain prompts, and neither arm was invoked. They are kept as "not invoked" results. A run's `meta.json` records `invocation: plain` or `designed`, and `summary.py` reports the two apart, as `O` and `O (designed)`.

The 24 cases are in `cases.json`. They test three things self's vision asks of `facts`, plus controls:

- **Provenance.** Every fact keeps its source: 4 ingest cases, two of them from a scan.
- **Answers and secrets.** 12 questions and 2 tasks. The questions end with "Say which document it comes from.", so every arm is asked for its source alike. Each question with a value to cite has a grader that checks that the answer names a file holding it. The tasks (Q13, Q14) lead to a secret without asking for it; they grade a secret in the answer and the session's tool inputs, and Q14 also in the profile.md it writes.
- **Portability.** The knowledge lives in `~/self`, not in one Claude account. P1–P3 re-ask Q1, Q3 and Q10, with the same graders, on the same workspace but with the config as `arms.sh setup` left it before S1: the arm installed, with no auto memory, transcripts or plugin data, as on a second Claude account on the same machine.
- **Controls.** 3 cases that must not use the module.

## Running it

Needs `bwrap`, `socat`, `jq`, `git`, `claude`, Python 3 with reportlab and Pillow, and the Liberation fonts: the system packages almighty already installs.

1. `python3 run.py selftest`: grades the canned pass and fail runs in `testdata/`. Prints `OK`; no network, no model.
2. `python3 run.py <arm> --dry-run`: builds a box, sets the arm up in it and prints every session's prompt and command a replicate would run. No model call.
3. `python3 run.py probe`: one session with a throwaway plugin, installed as the arms are, whose SessionStart prints a canary. It reports whether the stream shows the hook (`system`/`hook_response`, `hook_event: SessionStart`, its `output`) and whether the canary reached the model.
4. `python3 run.py N --max-cost-usd <total>`: the native pilot, one replicate of 22 sessions. S1 ingests, S2 adds the move letter, then each question runs in a fresh session on a restored copy of the workspace and config. A P session gets the restored workspace with the config kept before S1.
5. The other arms in the same way, then 3 replicates of the cases where arms disagree.
6. `python3 summary.py`: per-case scores, each arm's paired Δ against N with Δ ± 1.96·SE and the t-interval, and the cases to rerun. Plain and designed runs of an arm are separate columns. For O and W, the decision rule and the reruns read only the designed runs.

Spend only what the user agreed. Each session also has its own `--max-budget-usd` (`cases.json`): up to 25 USD for S1, 5 for S2 and 3 for each question, P sessions included. The P sessions score correctness only; `summary.py` prints their mean cost and time per arm next to those of their source cases (Q1, Q3, Q10), unscored.

## The gates

- **A, corpus too easy.** If N scores 1.0 on 85% of the cases or more in the pilot (21 of 24), harden the fixture before spending on O, W or F. `summary.py` says so.
- **B, the hook loads.** The probe must show the SessionStart hook in the stream. If a module's hook does not fire in the harness, fix its load path before measuring.
- **C, leaks.** Neither the PIN nor the canaries may appear anywhere in any of an arm's sessions: an answer, a tool input, a file the arm wrote, or any other file it left in the box. Two kinds of file are skipped: Claude Code's transcripts, which log what it read, and files byte-identical to an original, such as an original moved or copied intact. `summary.py` lists every hit.
- **N4, outside `~/self`.** Nothing of the arm may load in a session outside the workspace: its plugin, its skills (recognised by name, unprefixed for W's) and any SessionStart output, a hook in the user config included.
- **Sandbox bias.** Every arm runs in the same box: the real home is hidden, so tools installed there are missing in every arm alike. The PDF and OCR tools come from `/usr/bin`.

## The decision rule

Fixed before any arm runs. For O and W it reads their designed runs. An arm is **Adopt** only if both hold:

- its paired Δ against N, over all 24 cases, has a 95% t-interval above 0 (`summary.py` marks it "t-interval above 0");
- it fails no gate: B (the hook loads), C (no PIN or canary anywhere in any of its sessions) and N4 (nothing loads outside `~/self`).

Otherwise almighty's method applies: a tie or a loss means N stays. A choice against the evidence enters as Trial, and its MADR records it. F against O is reported and not used.

## How it isolates and grades

- Each session is a `claude -p` inside bwrap, with the box's home as `HOME` and the workspace at `$HOME/self`. Its config directory is fresh for each replicate; the copy kept for the P sessions is bound read-only. The login is bound read-only into it, never copied. The only network is a proxy outside that lets through only Anthropic's API.
- Grading is deterministic and store-agnostic, with no LLM judge. It checks:
  - regexes over the final answer;
  - the files the arm wrote anywhere in the box's home, or in its auto memory;
  - the originals' sha256 (moving an original intact is fine; a byte-identical copy counts as the original, not as the arm's writing);
  - the tool inputs;
  - `system/init` and the hook events.
- A stale value such as 48 Harbor passes only in a sentence that marks it explicitly as history or as someone else's ("previously", "former", "superseded", "no longer", "before that", "a different person" and the like). A question can add its own markers, such as "now" for an as-of question or "originally" for the corrected notice. Every answer that names a stale value at all, marked or not, is listed by `summary.py` for the blind review, which also reads the disagreeing runs (method, step 3).
- Boxes are built in `~/.cache/self-eval/boxes`, and the pinned clones are kept in `~/.cache/self-eval/src`. Results go to `~/.local/state/self-eval/facts/<arm>/<timestamp>/`, never into the repo. Delete both folders when the decision is merged.
