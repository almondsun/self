---
status: accepted
date: 2026-12-17
---

# `facts`: what Claude learns about the person is kept in `~/self`, sourced and dated

## Context and problem statement

self's first module. When the person drops their documents into `~/self` and asks Claude to keep what they say, later sessions should answer questions about them correctly and quickly, name the document behind each answer, keep up as documents replace each other, and never hand out a credential. Can a module do this better than Claude Code alone?

## Considered options

1. **Claude Code alone** (N), with its auto memory.
2. **[claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian)** (O), a vault of wiki pages with a source ledger and transaction bundles, used as its authors designed it: the vault initialised by its core, every ingest and question run through its slash commands.
3. **[obsidian-wiki](https://github.com/Ar9av/obsidian-wiki)** (W), a wiki with session hooks and user-level skills, used as designed: `obsidian-wiki setup`, `/wiki-ingest`, `/wiki-query`.
4. **`facts`** (F), this repo's module: two SessionStart hooks that give Claude, only in `~/self`, a short convention and the folder's index. Originals move to dated `sources/<area>/` paths. Each record is a Markdown page with every value's source file and date, a replaced value is marked superseded on its own line, credentials are never stored or repeated, and nothing is written until the person confirms the first use.

## Decision outcome

Option 4, `facts`, enters as **Trial**: it was the best arm, but it failed one gate of the rule fixed before the runs, and the user chose to take it with that failure on record.

The eval had 24 cases on a fictitious person with a decade of documents. Plain prompts were used except where an arm's design calls for its commands. Each arm had one run.
- **Native Claude Code** read every document, including scans, and answered the as-of, conflict, forgery and correction questions. It failed on four things: what it kept had no source per fact, it gave the PIN when asked, its knowledge lived in the account's auto memory and not in `~/self`, and a fresh account answered only by re-reading the documents.
- **`facts`** passed all 24 cases. Δ over native was +0.118, with a 95% t-interval of +0.009 to +0.227. It worked on plain questions, at about native's cost per question. Its failure: during the first ingest, Claude typed the PIN into a `grep` that checked no credential had been stored. The convention already forbids a credential "in a command", so gate C (no credential anywhere in any session) failed.
- **claude-obsidian as designed** also passed all 24 cases and every gate. It did so only when every request starts with its slash command; with plain prompts it scored exactly like native. It costs about twice as much per question. It leaves 2.7 MB of ledgers, backups and transaction bundles, and it hedges facts that are certain ("tentative", "provisional").
- **obsidian-wiki as designed** did not clear zero. It failed the boundary gate: its hooks and skills are global by design, so it answered about the person from another folder. It also kept a stale "Current address" line.
- **A blind reviewer** saw the four runs unlabelled and ranked `facts` first. Its reasons: every fact has a source file and date, in plain files with no machinery to maintain. It ranked claude-obsidian second, obsidian-wiki third and native last.

## Consequences

- `install` sets up `facts` at project scope in `~/self`, like any Adopt or Trial module.
- Until it is measured again, the person should keep passwords and PINs out of `inbox/`.
- **It moves to Adopt** after a run with no credential in any answer, file or command, and the rest of its results held.
- **It leaves** if it repeats the failure in use, or measures worse than native.
- Known flaws from the review: a summary page can keep a superseded row labelled "current" with the mark only in the cell, and long statement histories make bulky pages.

## Confirmation

The eval, its graders and its results are in [the branch's history](https://github.com/almondsun/self/tree/95114f7/evals/facts): `cases.json`, `grade.py`, `run.py`, `arms.sh`, the README with the rule fixed before the runs, and `results.md` with the scores per case, the summary and the blind review. `tests/test-manifests` checks the hooks without a model: the convention and the index whole, the first-use step, the index cut within the hook's limit, and nothing printed outside a folder with an index.

On the real machine, after the merge, `install` ran twice: the first run installed `facts` at project scope and wrote only `~/self/.claude/settings.json`, and the second changed nothing. A fresh session in `~/self` loaded the convention and offered the first use, asking for confirmation and writing nothing. A fresh session in another folder did not load `facts`.
