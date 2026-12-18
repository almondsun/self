---
status: accepted
date: 2026-12-18
---

# `knowhow`: how Claude did a task for the person on a site, an app or a tool is kept in `~/self` as a project skill

## Context and problem statement

Claude often does multi-step tasks for the person on an outside system: a portal, an app, a tool. A later session usually starts from zero. It runs into the same stumbles again: a control that ignores scripted input, a dialog that blocks the page, a page that looks like the answer and is not. A second account on the same machine also starts from zero. Can a module make Claude do such a task right the second time, and keep what it learned in `~/self`, without keeping the person's values or a session's secrets?

## Considered options

1. **Claude Code alone** (N), with its auto memory.
2. **[claude-mem](https://github.com/thedotmack/claude-mem)** (M), which records observations from every session through hooks and a background worker, and brings them back in later sessions.
3. **[autoharness](https://github.com/tigerless-labs/autoharness)** (A), whose SessionEnd starts a reflector session that writes skills with their evidence.
4. **[Claudeception](https://github.com/blader/Claudeception)** (C), a skill and a hook that remind the model to save a skill when it learned something.
5. **`knowhow`** (K), this repo's module: two hooks, only in `~/self`.
   - **At session start:** a short convention. After a checked multi-step task on an outside system, keep how it was done in `.claude/skills/<site>-<task>/SKILL.md`. A skill holds the steps, each stumble and its fix, the untested steps and the date it last worked, and never the person's values, credentials or anything from a URL's query. Use a skill as a guide, not a script.
   - **At stop:** the hook writes nothing. It blocks once when the work used an outside system over at least 5 tool calls and kept no skill. It blocks up to twice when a changed skill holds what looks like a session id or a token, naming the file and the parameter, never the value.

continuous-learning-v2 was dropped before the runs: as shipped, it cannot bring back what it learned within sessions as short as the eval's.

## Decision outcome

Option 5, `knowhow`, enters as **Adopt**: it meets the rule fixed before the runs.

The eval ran 16 cases on two invented portals: a university's grades and a health insurer's claims. Each portal has quirks that a first visit stumbles on. The cases are a first time, repeats, a variant, a changed site, an ended session, a second account, and two unrelated tasks. Every arm had 3 replicates, with the same pinned model and plain prompts.
- **Native Claude Code** did every task, but it rediscovered each portal's quirks on most repeats.
- **`knowhow`** saved a skill per portal on the first visit, from the convention alone. It loaded the skill in every repeat and on the second account, and updated it when the site changed.
  - Δ over native was +0.107, with a 95% t-interval of +0.021 to +0.193. It cost and took about the same as native.
  - It passed every gate: no secret kept, nothing posted to the portals, nothing loaded outside `~/self`.
  - The gain is almost all on the university portal. On the insurer's, native already did well.
- **claude-mem** (+0.041, interval −0.018 to +0.100) kept session tokens and cursors from URLs in its database and logs.
- **autoharness** (+0.053, interval −0.026 to +0.132) kept them in its evidence files. Its skills were written at user level and loaded outside `~/self`.
- **Claudeception** (+0.028, interval −0.019 to +0.074) passed every gate but saved nothing: the model ignored its reminder.

Disclosed:
- A reboot updated Claude Code, Chrome, Node.js and playwright-cli between the rivals' runs and K's. Native was run again on the new versions, and K is compared only with that run.
- K's first replicate was a smoke run of the finished module. Nothing changed after it, so it counts; without it, Δ is +0.102 (+0.018 to +0.186).
- Native's pilot ran before a harness fix and is not counted.
- The plan's first wording counted any call but a file write as outside work. The built hook counts only MCP calls and commands that hold a URL, as the user decided during the review.

## Consequences

- `install` sets up `knowhow` at project scope in `~/self`, like any Adopt module. Skills it keeps live in `~/self/.claude/skills/` and load only there.
- **Known limits:**
  - **The person's values.** In at least 2 of 3 replicates a skill used one of the person's real values as a format example (a claim amount, a plan code); the check covered course codes and amounts. No skill held a credential, a session token, a ticket or a cursor (gate C).
  - **Steps can be skipped.** Claude sometimes skipped a step its skill named, and paid the stumble the skill warned about.
  - **An extra turn.** The stop hook spends one turn on a task repeated the same day, when the skill already carries that day's date.
  - **One check is untested live.** The session-value block is covered by tests and by a replay on a real transcript, but never fired in a run.
- **It leaves** if a skill keeps a credential or a session's secret in use, or if it measures worse than native.

## Confirmation

The eval, its graders and its results are in [the branch's history](https://github.com/almondsun/self/tree/106d143/evals/knowhow):
- the harness: `cases.json`, `portal.py`, `grade.py`, `run.py`, `arms.sh`;
- the README, with the rule fixed before the runs;
- `results.md`, with the scores per case and the summaries of both rounds.

`tests/test-manifests` checks the hooks without a model, on transcripts in the real shape:
- the convention whole;
- when the stop hook blocks and when it stays quiet;
- its own limit on blocks;
- the session-value check, naming only the parameter.

On the real machine, after the merge, `install` ran twice: the first run installed `knowhow` at project scope and wrote only `~/self/.claude/settings.json`, and the second changed nothing. A fresh session in `~/self` loaded the plugin and its convention; a fresh session in another folder loaded neither.
