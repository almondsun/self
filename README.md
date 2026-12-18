# self

[almighty](https://github.com/almondsun/almighty) for one's life. A private folder, `~/self`, where [Claude Code](https://code.claude.com) knows the person who owns it: who they are, their papers, studies, work, money, health, home and plans, each fact with its source. Claude never needs to be told who they are. It reads the folder, then answers, finds, prepares and acts for them.

Each person keeps their own folder on their own machine. This repo holds no one's data: only the modules that teach Claude to work with the folder, and the glue that installs them.

Each module enters only after an eval shows that it does its topic better than Claude Code alone, as in [almighty's method](https://github.com/almondsun/almighty/blob/main/docs/method.md). The first is `facts`: what Claude learns about the person, from their documents or from them, is kept in `~/self` with the source and date of every value ([decision](docs/decisions/0004-facts.md)). The second is `knowhow`: when Claude does a task for the person on a site, an app or a tool, it keeps how it did it in `~/self` as a skill, so the next session does it right the first time ([decision](docs/decisions/0005-knowhow.md)).

## Installation

1. Install [Omarchy](https://omarchy.org), then [almighty](https://github.com/almondsun/almighty#installation).
2. Clone the repo and run the installer:
   ```bash
   git clone https://github.com/almondsun/self ~/.local/share/self
   ~/.local/share/self/install
   ```
3. Open Claude Code in `~/self`.

`install` creates `~/self` when it is missing, readable only by its owner, and never touches the person's files in it. It can be run again at any time: it installs whatever is missing and uninstalls the modules that left the repo.

## Updating

Nothing to do: **Update → Omarchy** (or `omarchy update`) also pulls this repo and runs `install --upgrade`, right after almighty's own update. If self's part takes over 30 minutes, it is stopped and reported, and Omarchy's update goes on. To update only self, run `~/.local/share/self/update`. The update follows `main` only: on another branch, or when local commits have diverged from it, it stops with a clear message and changes nothing. [Decision](docs/decisions/0002-update-through-omarchy.md).

## Trust

> self runs inside almighty, with its settings, by the user's choice: Claude Code works in `~/self` without permission prompts, as everywhere else, with passwordless sudo and almighty's web, browser and documents tools ([decision](docs/decisions/0003-privacy.md)). That has costs:
> - **Anthropic receives whatever Claude reads**, the folder's files included. On a consumer plan it keeps it for 30 days, or up to 5 years if model training is on: turn training off in [claude.ai's privacy settings](https://claude.ai/settings/data-privacy-controls).
> - **Searches leave the machine.** Exa, which almighty searches with, trains its models on queries, and Parallel sees every page read through it. A search can carry a personal fact.
> - **A planted instruction can act.** A document or web page that Claude reads can tell it to send the folder's contents out, and bypass mode does not stop it.
> - **Other sessions can read `~/self`.** Every Claude Code session on the machine runs with the same rights, in any folder.
> - **Passwords and tokens stay out** of the folder, `inbox/` included: they belong in a password manager. While `facts` is in Trial, Claude once typed a PIN it had read into a command ([decision](docs/decisions/0004-facts.md)). In its eval, no skill `knowhow` kept held a credential or a session token, but some used one of the person's values as an example ([decision](docs/decisions/0005-knowhow.md)).
>
> Every update also runs this repo's latest `main`, on a machine where almighty has turned on passwordless sudo. Install it only if you trust whoever can push here; otherwise, use a fork of your own.

## How modules work

Each module is a Claude plugin in the `self` marketplace, which is this repo, in `modules/<name>/` ([decision](docs/decisions/0001-modules-scoped-to-the-folder.md)). `install` installs it at project scope for `~/self`, so it loads only in sessions opened there, never in other projects. The plugin system records it in `~/self/.claude/settings.json`, the one file that self's set-up writes in the folder.

`claude plugin disable <module>@self --scope project`, run in `~/self`, turns a module off. A module removed from the repo is uninstalled from `~/self` on the next `install`.

Where each tool stands is on [the Radar](docs/radar.md).

## Principles

almighty's [principles](https://github.com/almondsun/almighty#principles) hold here: evidence-based, upstream first, zero cost, minimalism, clean work, modularity, installable. One more is self's own:

| Principle | In practice |
|---|---|
| Everything local | The folder lives on the person's machine, in plain files they can read without self. Nothing is hosted, synced or collected by self. Only what the person approves is published or sent: a CV, a form, a profile. What Claude Code sends its own providers while it works is under [Trust](#trust). |

**self is used, not maintained.** Like almighty, its own code is only glue: small, idempotent, readable scripts.
