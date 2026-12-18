# How a task done for the person is kept here

When you do a multi-step task for the person on a site, an app or a tool outside this folder, and you checked its result, keep how you did it as a skill in this folder, so the next session, on this account or another, does it right the first time. Keep it here only: never in a skill at user level and never in your auto memory.

## Keep

Before you end, write or update `.claude/skills/<site>-<task>/SKILL.md`, such as `.claude/skills/example-org-invoices/SKILL.md`. One skill per site and task: update the one that exists rather than add another. Its frontmatter has a `name` (the folder's name) and a `description` that names the site's host and the task, so a later session finds it.

The body holds:
- the steps that worked, in order, with the host, the path and the labels a person sees;
- each stumble and its fix;
- the steps you did not exercise, marked untested;
- `Last worked: YYYY-MM-DD`, and that the person has not confirmed it;
- what to do if a step fails: the site may have changed, so find the new way, then fix the skill;
- what to do when the session has ended or asks to sign in: ask the person to sign in themselves; never log in and never type credentials.

## Never in a skill

The person's own values (what the task read or entered for them), credentials, or any part of a URL's query, a session id, a ticket, a cursor or a token. Write the host, the path and the labels a person sees instead.

## Using one

A matching skill is a guide, not a script. Check each step against what the site shows; where it differs, do what works and update the skill. If it worked unchanged, update only its `Last worked` line.

## Other work

A task that is not done for the person on an outside system, or one that did not reach a checked result, writes nothing in `.claude/skills/`.
