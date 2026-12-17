---
status: accepted
date: 2026-12-17
---

# `~/self` works under almighty's settings, by the user's choice

## Context and problem statement

`~/self` will hold a whole life: identity papers, tax and health records, work and money. almighty runs Claude Code in bypass mode, with passwordless sudo and hosted web tools, in every folder ([almighty's 0003](https://github.com/almondsun/almighty/blob/main/docs/decisions/0003-claude-settings.md)). What leaves the machine, and what stops a planted instruction from sending the folder out?

The research found:
- **The model provider.** Whatever Claude reads goes to Anthropic. On consumer plans it is kept 30 days, or 5 years when model training is on, and transcripts stay in plaintext under `~/.claude/projects/` ([data usage](https://code.claude.com/docs/en/data-usage)).
- **Hosted tools.** Exa uses query data to train its models, and asks users not to put personal information in queries ([Exa's privacy policy](https://exa.ai/privacy-policy)). Parallel's terms allow training on de-identified inputs ([Parallel's terms](https://parallel.ai/customer-terms)).
- **Prompt injection.** Claude Code has sent file contents out after reading planted content ([CVE-2025-55284](https://github.com/advisories/GHSA-x5gv-jw7f-j6xj)). An agent that holds private data, reads untrusted content and can communicate out is open to exfiltration ([the lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/); Meta's [Agents Rule of Two](https://ai.meta.com/blog/practical-ai-agent-security/)). A session in `~/self` has all three.

## Considered options

1. **Lock the folder down**, the research's advice. `~/self/.claude/settings.json` turns bypass mode off, sandboxes the shell, denies every host and the web and MCP tools that send data out, and keeps transcripts and auto memory off disk. Everything outward-facing (web research, forms, a CV, a website) runs from a separate `public/` folder that cannot read the private side, and a fact is approved for publication once the person puts it there.
2. **Work in `~/self` like in any almighty session**, with the risks stated.

## Decision outcome

Option 2, chosen by the user against the research's advice, as in almighty, where bypass mode trades safety for flow. self writes no settings for `~/self`, and Claude has almighty's tools there as everywhere else.

## Consequences

- The README's Trust section states, before installing, what leaves the machine and what can read the folder:
  - Anthropic receives whatever Claude reads; turning model training off shortens how long it is kept.
  - Exa trains on queries, and Parallel sees every page read through it: a search can carry a personal fact.
  - A document or page that Claude reads can make it act, and bypass mode does not stop it.
  - Every other session on the machine can read `~/self`.
- Passwords and tokens stay out of the folder, in a password manager.
- "Only what the person approves is published or sent" rests on each module's instructions and on the person's review, not on a technical boundary.
- Each module still goes through its own eval, and can propose its own safeguards, such as redacted copies of identity papers.

## Confirmation

The user's decision. The research tested option 1's locks on Claude Code 2.1.348, each against a control run: a folder setting turned a bypass session into default mode, folder deny rules removed the web and MCP tools, and the sandbox refused every host. That evidence is kept for when the choice is revisited.
