---
status: accepted
date: 2026-12-17
---

# self updates when Omarchy does, after almighty

## Context and problem statement

self is used, not maintained, like almighty: a change published to the repo should reach every machine without the person opening a terminal. almighty already updates through Omarchy's `post-update` hook ([almighty's 0002](https://github.com/almondsun/almighty/blob/main/docs/decisions/0002-update-through-omarchy.md)), and self's modules may come to need what almighty's update brings.

## Considered options

1. A `post-update` hook of self's own, `self.hook`, beside almighty's.
2. almighty's update also updates self.
3. Updating by hand.

## Decision outcome

Option 1, the same design as almighty's, which keeps the two repos independent.

- `update` runs `git pull --ff-only` on `main`, then execs the new `install --upgrade`. The modules load from the clone, so the pull is what updates them.
- `install` writes a two-line hook that runs `<clone>/update` under `timeout --foreground 30m`, and installs it with `omarchy hook install post-update`, before any other change: only the checks that self's prerequisites are there run first.
- [Omarchy's hook runner](https://github.com/omacom/omarchy/blob/master/bin/omarchy-hook) runs the hooks in `post-update.d` in name order, so `almighty.hook` runs before `self.hook`.

## Consequences

- A failing or hanging update of self never breaks Omarchy's: the runner reports a failing hook and carries on, and the timeout ends `update` after 30 minutes.
- A failing update of almighty does not stop self's.
- The update follows `main` only. On another branch, or when local commits have diverged, it stops with a clear message and changes nothing.
- **Risk accepted.** Each update runs whatever `main` holds, as the person, on a machine where almighty has turned on passwordless sudo. Anyone who can push to this repo can run code on every machine that installed it, and read every `~/self`. A fork of the repo removes that trust.

## Confirmation

`tests/test-install` publishes a commit to a test origin, runs `omarchy hook post-update` inside a terminal, as `omarchy update` does, and checks that a stand-in `almighty.hook` runs first, that the clone has the commit and that the new module is installed. It also checks that a diverged clone and a clone on another branch fail cleanly.
