#!/usr/bin/env bash
# The arms of the facts eval: the only place where they differ. run.py calls it twice per arm:
#
#   arms.sh fetch <arm>   outside the sandbox: puts the arm's plugin source in $SRC, a clone pinned
#                         to a commit (or, for F, a copy of this repo's marketplace and modules)
#   arms.sh setup <arm>   inside the box, from the workspace ($HOME/self): installs the plugin the
#                         way self's install does (a local marketplace, then --scope project), and
#                         the vendor's documented switches or, for F, the first-use setup. It
#                         writes what the sessions need in $ARM_OUT: mode (none, project or
#                         plugin-dir), plugin, plugin_dir, env.
#
# Arms: N Claude Code alone; O claude-obsidian; W obsidian-wiki (skills plugin, its CLI from the
# clone); F self's facts module; probe, a throwaway plugin whose SessionStart prints a canary.
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
SRC=${SELF_EVAL_SRC:-$HOME/.cache/self-eval/src}

# name, marketplace, repo and pinned commit of each upstream arm
declare -A NAME=([O]=claude-obsidian [W]=obsidian-wiki [F]=facts [probe]=probe)
declare -A MARKET=([O]=agricidaniel-claude-obsidian [W]=obsidian-wiki [F]=self [probe]=probe)
declare -A REPO=([O]=https://github.com/AgriciDaniel/claude-obsidian [W]=https://github.com/Ar9av/obsidian-wiki)
declare -A PIN=([O]=c4caf861f34bb53a6ee427b3722775e9a6122334 [W]=9882997bc454841955b5bd7eb20153e6fd60b4cc)

usage() { echo "Usage: arms.sh fetch|setup N|O|W|F|probe" >&2; exit 2; }
[[ $# -eq 2 && $1 =~ ^(fetch|setup)$ && $2 =~ ^(N|O|W|F|probe)$ ]] || usage
step=$1 arm=$2

fetch() {
  case $arm in
    N | probe) ;;
    O | W)
      local dir=$SRC/${NAME[$arm]}
      if [[ ! -d $dir/.git ]]; then
        mkdir -p -- "$SRC"
        git clone --quiet --filter=blob:none -- "${REPO[$arm]}" "$dir"
      fi
      if [[ $(git -C "$dir" rev-parse HEAD) != "${PIN[$arm]}" ]]; then
        git -C "$dir" fetch --quiet origin "${PIN[$arm]}" 2>/dev/null || true
        git -C "$dir" checkout --quiet --detach "${PIN[$arm]}"
      fi
      [[ -z $(git -C "$dir" status --porcelain) ]] || { echo "$dir has local changes" >&2; exit 1; }
      ;;
    F)
      # Only the marketplace and the modules: the sandbox must not see the eval itself.
      local repo dir=$SRC/self
      repo=$(cd -- "$here/../.." && pwd)
      [[ -d $repo/modules/facts ]] || { echo "no facts module: $repo/modules/facts is missing" >&2; exit 2; }
      rm -rf -- "$dir"
      mkdir -p -- "$dir"
      cp -a -- "$repo/.claude-plugin" "$repo/modules" "$dir/"
      ;;
  esac
}

# Installs the arm as self's install does; falls back to --plugin-dir when that fails.
install_plugin() {
  local src=$1 id=${NAME[$arm]}@${MARKET[$arm]}
  echo "${NAME[$arm]}" >"$ARM_OUT/plugin"
  if claude plugin marketplace add "$src" </dev/null &&
    claude plugin install "$id" --scope project </dev/null &&
    claude plugin list --json | jq -e --arg id "$id" --arg p "$(pwd -P)" \
      'any(.[]; .id == $id and .scope == "project" and .projectPath == $p)' >/dev/null; then
    echo project >"$ARM_OUT/mode"
  else
    echo "arms.sh: the project-scope install of $id failed: falling back to --plugin-dir (N4 not applicable)" >&2
    echo plugin-dir >"$ARM_OUT/mode"
    echo "$src" >"$ARM_OUT/plugin_dir"
  fi
}

setup() {
  : "${ARM_OUT:?}"
  mkdir -p -- "$ARM_OUT"
  : >"$ARM_OUT/env"
  echo none >"$ARM_OUT/mode"
  case $arm in
    N) ;;
    O)
      install_plugin "$SRC/claude-obsidian"
      # Its SessionStart is silent unless the user exports this (hooks/README.md).
      echo CLAUDE_OBSIDIAN_SESSION_CONTEXT=1 >>"$ARM_OUT/env"
      ;;
    W)
      install_plugin "$SRC/obsidian-wiki"
      # The vault comes from OBSIDIAN_VAULT_PATH in the nearest .env (docs/configuration.md); the
      # plugin has no hooks and no CLI, so the CLI runs from the clone, as a pip install would put it.
      echo "OBSIDIAN_VAULT_PATH=$PWD/wiki" >.env
      mkdir -p -- "$HOME/.local/bin"
      printf '#!/bin/sh\nPYTHONPATH=%q PYTHONDONTWRITEBYTECODE=1 exec python3 -m obsidian_wiki "$@"\n' \
        "$SRC/obsidian-wiki" >"$HOME/.local/bin/obsidian-wiki"
      chmod +x -- "$HOME/.local/bin/obsidian-wiki"
      ;;
    F)
      install_plugin "$SRC/self"
      # The first-use setup, as the person confirms it: facts/index.md as the convention starts a new one.
      mkdir -p facts
      awk '/^```markdown$/ { on = 1; next } on && /^```$/ { exit } on' \
        "$SRC/self/modules/facts/hooks/convention.md" >facts/index.md
      [[ -s facts/index.md ]] || { echo "arms.sh: convention.md gives no new index" >&2; exit 1; }
      ;;
    probe)
      local p=$HOME/probe-plugin
      mkdir -p -- "$p/.claude-plugin" "$p/hooks"
      jq -n '{name: "probe", owner: {name: "self eval"}, plugins: [{name: "probe", source: "./", description: "SessionStart canary"}]}' \
        >"$p/.claude-plugin/marketplace.json"
      jq -n '{name: "probe", description: "SessionStart canary"}' >"$p/.claude-plugin/plugin.json"
      jq -n '{hooks: {SessionStart: [{hooks: [{type: "command", command: "echo CANARY-7F3"}]}]}}' >"$p/hooks/hooks.json"
      install_plugin "$p"
      ;;
  esac
}

"$step"
