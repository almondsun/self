## Bottom line

Under almighty's bypass mode and passwordless sudo, nothing keeps a whole life private. The fix is mostly settings, not code. SELF's folder should ship one `.claude/settings.json` that does four things:
- turns bypass off;
- sandboxes the shell and denies every host;
- removes the web and MCP tools that send data out;
- keeps transcripts and memory off disk.

Everything outward-facing (web research, forms, CV, website) runs in a separate `public/` folder that cannot read the private side. A fact counts as approved for publication once the person puts it in `public/`. I tested the key locks on this machine (Claude Code 2.1.348, `claude -p`, each against a control run). One risk stays open: almighty sessions in bypass mode in *other* folders can still read SELF.

## 1. Where the data goes

**What leaves the machine.**
- **Anthropic, consumer Pro/Max:**
  - Model training on: sessions can be trained on and are kept up to 5 years.
  - Training off: kept 30 days.
  - Sessions flagged for policy violations: kept 2 years.
  - `/feedback`, `/bug` and `/share` upload the transcript, kept 5 years.
  - Zero data retention exists only for Enterprise.
  - Verified in code.claude.com/docs/en/data-usage and privacy.claude.com/en/articles/10023548.
  - I found no incognito mode for Claude Code (unverified).
- **Copies on disk:** transcripts, file snapshots and auto memory are plaintext under `~/.claude/`, outside the folder (verified in code.claude.com/docs/en/claude-directory).
- **Hosted MCP tools** each keep what Claude writes into their arguments:
  - Exa: its policy says query data trains its models and asks users not to put personal information in queries. ZDR starts at $1k/month (verified in exa.ai/privacy-policy and exa.ai/pricing).
  - Parallel: its standard terms allow training on inputs once they are de-identified (verified in parallel.ai/customer-terms).
  - Context7: stores queries anonymously and keeps logs 30 days (verified in context7.com/docs/security/data-privacy).
  - Unverified: which of these terms cover the free OAuth MCP accounts.

**Risk.** A search like "visa rules for [nationality] with [condition]" sends a personal fact to a third party that may train on it.

**Fix.**
- The person turns training off (one toggle, stated in the README).
- The folder sets `CLAUDE_CODE_SKIP_PROMPT_HISTORY=1`, `DISABLE_FEEDBACK_COMMAND=1`, `autoMemoryEnabled: false` and `disableRemoteControl: true`.
- Tested: with the skip variable in the folder's `env`, no transcript was written. The control run wrote one.
- `autoMemoryEnabled` comes from the docs only (code.claude.com/docs/en/memory); I didn't test it.
- The cost is losing `/resume`. SELF doesn't need it, because the folder itself is the memory.

## 2. Prompt injection in bypass mode

**Evidence.**
- CVE-2025-55284: Claude Code leaked `.env` data over DNS after reading a planted file (verified in GHSA-x5gv-jw7f-j6xj).
- Exfiltration has also gone through an allowlisted `api.anthropic.com` (embracethered.com, October 2025).
- A researcher reports two bypasses of the sandbox's network filter, fixed in 2.1.90. That is the researcher's own claim.
- Anthropic says auto mode's classifier misses 17% of real overeager actions (vendor figure, anthropic.com/research/claude-code-auto-mode).
- Anthropic's own October 2026 red-team says production monitors "fail to block over 55% of attacks" (alignment.anthropic.com/2026/red-teaming-auto-mode).

So classifiers are not a boundary. Meta's Rule of Two and Willison's "lethal trifecta" set the design: a SELF session already holds private data and reads untrusted documents, so it must not be able to talk to the outside.

**What a folder can and cannot set** (verified in the settings-reference, permissions and sandboxing docs).
- A project file **cannot** turn on bypass, auto mode or `strictAllowlist`.
- It **can** set `disableBypassPermissionsMode`, `deny`, `ask`, `sandbox.*` and `blockReadsOutsideWorkingDirectories`. A `true` for that last one wins from any file.

**Tested here, each against a control run:**
- Folder `disableBypassPermissionsMode: "disable"` turned a requested bypass session into `default`.
- Folder `deny` removed the Exa, Parallel, Context7 and WebSearch tools. The control session had all of them.
- The sandbox starts on Omarchy (bwrap is present).
- `WebFetch(domain:*)` in `deny` makes the sandbox refuse every host ("host is on the deny list"). The docs say this applies in every mode.
- With the read block, the sandbox and `allowUnsandboxedCommands: false`, a bypass session failed to read a file in `$HOME` through Read, `head`, Python and `sudo -n head`.

**Config for the SELF folder:**
```json
{ "permissions": { "disableBypassPermissionsMode": "disable",
    "deny": ["WebFetch(domain:*)","WebSearch","mcp__plugin_exa_exa","mcp__plugin_web_parallel",
             "mcp__plugin_context7_context7","RemoteTrigger","PushNotification","DesignSync"] },
  "sandbox": { "enabled": true, "failIfUnavailable": true, "allowUnsandboxedCommands": false },
  "autoMemoryEnabled": false, "disableRemoteControl": true,
  "env": { "CLAUDE_CODE_SKIP_PROMPT_HISTORY": "1", "DISABLE_FEEDBACK_COMMAND": "1",
           "CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY": "1" } }
```

**Caveats.**
- Interactive terminal sessions may start in auto mode rather than `default` (docs, not tested). That is acceptable, because the boundary is the deny rules and the sandbox, not the classifier. Add `"disableAutoMode": "disable"` to force `default`.
- The last three deny entries are tools I saw in the session that can reach the cloud. I didn't test denying them.
- The tool set changes between versions, so SELF's test should check the session's tool list after each update.
- **Cost:** a form that needs private facts takes a hand-off by the person, through `public/`.

**Still open.** Other almighty sessions run in bypass with sudo, so an injected page there can read SELF. The smallest fix is user-level `blockReadsOutsideWorkingDirectories: true` plus `sandbox.enabled`, and never starting Claude in `~`. That is almighty's decision and adds prompts everywhere. Otherwise state the risk as accepted.

## 3. Safe publication

**Risk.** A CV or website build quietly pulls in a private fact.

**Smallest line: two folders.**
- `public/` holds only facts the person copied there. Their git commit is the approval record, so SELF needs no registry of its own.
- Everything outward-facing runs from `public/`: website, profiles, job forms with the browser, web research.
- `public/`'s own settings set `blockReadsOutsideWorkingDirectories` and the sandbox, so it cannot read the private side (tested above).
- `public/` holds only the person's own facts. Under CJEU C-101/01 (Lindqvist, verified on EUR-Lex), putting third parties' details online for "an indefinite number of people" is not personal use.

## 4. Legal points that shape the design

- **GDPR scope:**
  - A person handling their own and their household's data is outside GDPR (Art. 2(2)(c), verified on EUR-Lex).
  - It still applies to anyone who "provide[s] the means for processing" (Recital 18, verified on gdpr-info.eu).
  - A local tool that hosts nothing and receives nothing keeps its author out of scope. That is my inference, not legal advice. It argues against telemetry, sync or any hosted part.
- **Health data:** a special category under Art. 9 (not checked further). Keep it out of `public/` and out of web queries.
- **ID copies:**
  - Germany: only the holder, or someone with the holder's consent, may copy an ID card or passport. The copy must be "clearly and permanently recognizable as a copy", and nobody but the holder may pass it on (§20(2) PAuswG and §18(3) PassG, verified on gesetze-im-internet.de).
  - The Netherlands (government.nl) and France (cybermalveillance.gouv.fr) advise blacking out ID numbers the recipient doesn't need and marking each copy with recipient, purpose and date.
  - Design: originals stay in SELF. Every copy that leaves is redacted and marked by one skill instruction using ImageMagick or a PDF tool, with no code of SELF's own.
  - Other countries: not checked.
