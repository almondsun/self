---
status: accepted
date: 2026-12-17
---

# Modules are Claude plugins, installed for the person's folder only

## Context and problem statement

self's modules teach Claude Code to work with one person's private folder, `~/self`. They should load in sessions opened there and nowhere else: a coding session in another project has no use for them, and should not be steered towards the person's life. almighty already packages its modules as Claude plugins in a marketplace that is its own repo ([almighty's 0001](https://github.com/almondsun/almighty/blob/main/docs/decisions/0001-modules-as-claude-plugins.md)). How should self's modules be packaged and limited to the folder, with as little glue as possible?

## Considered options

1. Claude plugins in a `self` marketplace that is this repo, installed with `--scope project` from `~/self`.
2. The same plugins at user scope, each skill told to act only in `~/self`.
3. A Claude configuration of self's own (`CLAUDE_CONFIG_DIR`), used when the person works in `~/self`.
4. self's modules as almighty modules.

## Decision outcome

Option 1. The [plugin system's project scope](https://code.claude.com/docs/en/plugins/cli-reference#plugin-install) already limits a plugin to one folder, so self only lists its modules:

- A module is `modules/<name>/`, with `.claude-plugin/plugin.json`, listed in `.claude-plugin/marketplace.json`.
- `install` adds the marketplace, then runs `claude plugin install <module>@self --scope project` in `~/self` for each module that is not installed there yet.
- A module that left the repo is uninstalled from `~/self` the same way. A failed module is reported at the end, and the rest still install.

Option 2 loads every module in every session, and leaves the boundary to the model. Option 3 splits the person's Claude configuration in two, and almighty's settings with it. Option 4 puts the person's modules into every project.

## Consequences

- The plugin system writes one file in `~/self`: `.claude/settings.json`, with the modules in `enabledPlugins`. Uninstalling a module leaves `"enabledPlugins": {}`. Nothing else of self's goes in the folder.
- Updating is `git pull`: Claude loads self's plugins straight from the clone.
- `claude plugin disable <module>@self --scope project`, run in `~/self`, turns a module off.
- A session opened anywhere else lists the modules as installed but not enabled.
- Claude Code records the folder by its resolved path, so `install` compares against `~/self` with links resolved.
- The clone that last ran `install` is the source, as in almighty.

## Confirmation

Checked with Claude Code 2.1.348: `claude plugin install X --scope project`, run in a folder, writes only `<folder>/.claude/settings.json`; `claude plugin list --json` shows the plugin `enabled: true` there and `false` elsewhere, with its `projectPath`. `tests/test-install` installs a test module into a throwaway home, checks it is enabled in `~/self` only and that the person's files there are untouched, then removes it from the repo and checks it leaves.
