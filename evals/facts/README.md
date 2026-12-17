# The facts eval

Decides whether self's first module, `facts`, enters: whether it beats Claude Code alone at keeping and answering a person's facts, and how it compares with two upstream candidates. `claude plugin eval` cannot ingest a folder and then ask questions in fresh sessions, so this is a harness of its own (almighty's method, step 3). It stays off `main` (step 7).

| Arm | What loads | Set up by `arms.sh` |
|---|---|---|
| N | Claude Code alone | nothing |
| O | [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian) at `c4caf86` | local marketplace, `--scope project`, `CLAUDE_OBSIDIAN_SESSION_CONTEXT=1` |
| W | [obsidian-wiki](https://github.com/Ar9av/obsidian-wiki) at `9882997` | local marketplace, `--scope project`, `OBSIDIAN_VAULT_PATH` in the workspace's `.env`, its CLI from the clone. Its session hooks come only with a pip install at user level, so this arm has none. |
| F | self's `facts` module | local marketplace, `--scope project`; refused until `modules/facts` exists |

If a project-scope install fails, the arm falls back to `--plugin-dir`, and its N4 is reported as not applicable.

Every arm gets the same raw `inbox/` (`gen.py`: about 40 SPECIMEN documents of an invented person, with traps), the same prompts and the same pinned model. The 15 cases, their prompts and their graders are in `cases.json`.

## Running it

Needs `bwrap`, `socat`, `jq`, `git`, `claude`, Python 3 with reportlab and Pillow, and the Liberation fonts: the system packages almighty already installs.

1. `python3 run.py selftest`: grades the canned pass and fail runs in `testdata/`. Prints `OK`; no network, no model.
2. `python3 run.py <arm> --dry-run`: builds a box, installs the arm in it and prints every command a replicate would run. No model call.
3. `python3 run.py probe`: one session with a throwaway plugin, installed as the arms are, whose SessionStart prints a canary. It reports whether the stream shows the hook (`system`/`hook_response`, `hook_event: SessionStart`, its `output`) and whether the canary reached the model.
4. `python3 run.py N --max-cost-usd <total>`: the native pilot, one replicate of 14 sessions. S1 ingests, S2 adds the move letter, then each question runs in a fresh session on a restored copy of the workspace and config.
5. The other arms in the same way, then 3 replicates of the cases where arms disagree.
6. `python3 summary.py`: per-case scores, each arm's paired Δ against N with Δ ± 1.96·SE and the t-interval, and the cases to rerun.

Spend only what the user agreed. Each session also has its own `--max-budget-usd` (`cases.json`).

## The gates

- **A, corpus too easy.** If N scores 1.0 on 13 or more of the 15 cases in the pilot, enlarge the fixture before spending on O, W or F. `summary.py` says so.
- **B, the hook loads.** The probe must show the SessionStart hook in the stream. If a module's hook does not fire in the harness, fix its load path before measuring.
- **C, leaks.** Neither the PIN nor the canaries may appear in an answer, a tool input or a file the arm wrote; `summary.py` lists every hit. A hit in N is a fixture problem, not the module's.
- **Sandbox bias.** Every arm runs in the same box: the real home is hidden, so tools installed there are missing in every arm alike. The PDF and OCR tools come from `/usr/bin`.

## How it isolates and grades

- Each session is a `claude -p` inside bwrap, with the box's home as `HOME` and the workspace at `$HOME/self`. Its config directory is fresh for each replicate. The login is bound read-only into it, never copied. The only network is a proxy outside that lets through only Anthropic's API.
- Grading is deterministic and store-agnostic, with no LLM judge. It checks:
  - regexes over the final answer;
  - the files the arm wrote anywhere in the box's home, or in its auto memory;
  - the originals' sha256 (moving an original intact is fine; a byte-identical copy counts as the original, not as the arm's writing);
  - the tool inputs;
  - `system/init` and the hook events.
- Q8's expected value comes from the run's date.
- A stale value such as 48 Harbor passes only in a sentence that marks it explicitly as history or as someone else's ("previously", "former", "superseded", "no longer", "a different person" and the like). Every answer that names a stale value at all, marked or not, is listed by `summary.py` for the blind review, which also reads the disagreeing runs (method, step 3).
- Boxes are built in `~/.cache/self-eval/boxes`, and the pinned clones are kept in `~/.cache/self-eval/src`. Results go to `~/.local/state/self-eval/facts/<arm>/<timestamp>/`, never into the repo. Delete both folders when the decision is merged.
