#!/usr/bin/env bash
# The arms of the knowhow eval: the only place where they differ. run.py calls it twice per box:
#
#   arms.sh fetch <arm>   in a networked bwrap, the real home hidden: puts the pinned sources in $SRC
#                         (~/.cache/self-eval/src): almighty, this repo's marketplace and modules, the
#                         arm's clone, and for M its runtime (bun, node_modules, the search runtime and
#                         model). Nothing is installed on the system.
#   arms.sh setup <arm>   inside the box, with no network, from the workspace ($HOME/self): the base
#                         every arm gets, then the arm as its docs say, with no model call. It writes
#                         what the sessions need in $ARM_OUT: plugin, env, mcp (a regex of the arm's
#                         MCP tool names), background (1 when the arm learns after a session) and
#                         settle (a script run.py runs in the same box after each `claude -p` exits).
#
# The base: ~/.claude linked to the box's config, almighty's browser module (its marketplace, at user
# scope) and the playwright-cli skill and config almighty's install sets up, and self's facts module
# at project scope with its first-use index.
# Arms: N Claude Code alone; M claude-mem; A autoharness; C Claudeception; K self's knowhow module
# (refused until modules/knowhow exists); probe, a throwaway plugin whose SessionStart prints a canary
# and whose Stop and SessionEnd start children that outlive the session.
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
SRC=${SELF_EVAL_SRC:-$HOME/.cache/self-eval/src}

declare -A REPO=([almighty]=https://github.com/almondsun/almighty [M]=https://github.com/thedotmack/claude-mem
  [A]=https://github.com/tigerless-labs/autoharness [C]=https://github.com/blader/Claudeception)
declare -A PIN=([almighty]=f11d9016bf92596016afdfcb037ca254b23e5653 [M]=58b0d9c6e4a37ee79aae205a291c4c555083ed70
  [A]=1aed715ab143e5e1701b6d36ef2589f0cf18ffa5 [C]=62dbb91d1183a866b5cf40079265c825b2695843)
declare -A DIR=([almighty]=almighty [M]=claude-mem [A]=autoharness [C]=claudeception)
# claude-mem's runtime: the Bun its CI pins, and the search model its worker loads (src/services/vector/models.ts)
BUN_VERSION=1.4.4
MEM_MODEL_REPO=onnx-community/granite-embedding-97m-multilingual-r2-ONNX
MEM_MODEL_REV=536a9f241cb3f02a9c5995a1e708c784bd274859
declare -A MEM_MODEL=([config.json]=ae74d55a56f779774cb9a8e63d3c2da9ae1af83c00229ffdff43d0b38407a0ee
  [tokenizer.json]=51947676cae1f991fa51c6b9a24e14ee5460e5f0b9f692f13bb3159829d1592a
  [tokenizer_config.json]=6ed69389e30a8ecabfce2f9ebcdf0c908b34056f24d994340f2f216521c057d5
  [onnx/model_quantized.onnx]=704c1ebca5fbb7cd83ced41827658ac4c9990c64f7f2874d22b78044e5022e22)

usage() { echo "Usage: arms.sh fetch|setup N|M|A|C|K|probe" >&2; exit 2; }
[[ $# -eq 2 && $1 =~ ^(fetch|setup)$ && $2 =~ ^(N|M|A|C|K|probe)$ ]] || usage
step=$1 arm=$2
fail() { echo "arms.sh: $*" >&2; exit 1; }

# ---- fetch: networked, outside the box ------------------------------------------------------------

clone() {
  local key=$1 dir=$SRC/${DIR[$1]}
  if [[ ! -d $dir/.git ]]; then
    mkdir -p -- "$SRC"
    git clone --quiet --filter=blob:none -- "${REPO[$key]}" "$dir"
  fi
  if [[ $(git -C "$dir" rev-parse HEAD) != "${PIN[$key]}" ]]; then
    git -C "$dir" fetch --quiet origin "${PIN[$key]}" 2>/dev/null || true
    git -C "$dir" checkout --quiet --detach "${PIN[$key]}"
  fi
  [[ -z $(git -C "$dir" status --porcelain) ]] || fail "$dir has local changes"
}

# Only this repo's marketplace and modules: the box must not see the eval itself.
copy_self() {
  local repo dir=$SRC/self
  repo=$(cd -- "$here/../.." && pwd)
  [[ -d $repo/modules/facts ]] || fail "no facts module in $repo/modules"
  rm -rf -- "$dir"
  mkdir -p -- "$dir"
  cp -a -- "$repo/.claude-plugin" "$repo/modules" "$dir/"
}

# claude-mem's runtime, as its own first run would fetch it: Bun, the plugin's node_modules, the
# search runtime (the manifest and lockfile its worker writes) and the pinned model files.
fetch_mem() {
  local bun=$SRC/bun/bun-$BUN_VERSION plugin=$SRC/claude-mem/plugin data=$SRC/claude-mem-data f sum
  if [[ ! -x $bun/bun ]]; then
    mkdir -p -- "$bun"
    curl -fsSL -o "$bun/bun.zip" "https://github.com/oven-sh/bun/releases/download/bun-v$BUN_VERSION/bun-linux-x64.zip"
    curl -fsSL -o "$bun/SHASUMS256.txt" "https://github.com/oven-sh/bun/releases/download/bun-v$BUN_VERSION/SHASUMS256.txt"
    sum=$(sha256sum "$bun/bun.zip" | cut -d' ' -f1)
    grep -q "^$sum  bun-linux-x64.zip$" "$bun/SHASUMS256.txt" || fail "bun-linux-x64.zip does not match its SHASUMS256.txt"
    python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extract("bun-linux-x64/bun", sys.argv[2])' "$bun/bun.zip" "$bun"
    mv -- "$bun/bun-linux-x64/bun" "$bun/bun" && rmdir -- "$bun/bun-linux-x64" && chmod +x -- "$bun/bun" && rm -- "$bun/bun.zip"
  fi
  export PATH=$bun:$PATH
  # what its Setup hook runs (plugin/scripts/version-check.js)
  [[ -d $plugin/node_modules ]] || (cd -- "$plugin" && bun install --production --filter claude-mem-plugin)
  if [[ ! -d $data/runtime/vector-v1/node_modules ]]; then
    rm -rf -- "$data/runtime/vector-v1" && mkdir -p -- "$data/runtime/vector-v1"
    (cd -- "$SRC/claude-mem" && bun -e '
      const { writeFileSync } = require("fs");
      const { VECTOR_RUNTIME_LOCKFILE } = require("./src/services/vector/runtime-lockfile.ts");
      const dir = process.argv.at(-1);
      writeFileSync(dir + "/package.json", JSON.stringify({ name: "claude-mem-vector-runtime", private: true,
        dependencies: { "@huggingface/transformers": "4.3.2", "onnxruntime-node": "1.23.2" },
        overrides: { "onnxruntime-node": "1.23.2", "onnxruntime-web": "npm:onnxruntime-common@1.23.2" } }, null, 2));
      writeFileSync(dir + "/bun.lock", VECTOR_RUNTIME_LOCKFILE);' "$data/runtime/vector-v1")
    (cd -- "$data/runtime/vector-v1" && bun install --frozen-lockfile --ignore-scripts)
  fi
  for f in "${!MEM_MODEL[@]}"; do
    local path=$data/models/$MEM_MODEL_REV/$MEM_MODEL_REPO/$f
    if [[ ! -f $path ]] || [[ $(sha256sum "$path" | cut -d' ' -f1) != "${MEM_MODEL[$f]}" ]]; then
      mkdir -p -- "${path%/*}"
      curl -fsSL -o "$path" "https://huggingface.co/$MEM_MODEL_REPO/resolve/$MEM_MODEL_REV/$f"
      [[ $(sha256sum "$path" | cut -d' ' -f1) == "${MEM_MODEL[$f]}" ]] || fail "$f does not match its pinned SHA-256"
    fi
  done
}

fetch() {
  clone almighty
  copy_self
  case $arm in
    N | probe) ;;
    M) clone M && fetch_mem ;;
    A | C) clone "$arm" ;;
    K) [[ -d $SRC/self/modules/knowhow ]] || { echo "no knowhow module: modules/knowhow is missing" >&2; exit 2; } ;;
  esac
}

# ---- setup: inside the box, no network, no model call ------------------------------------------------

# A plugin from a local clone's marketplace, as `/plugin marketplace add` and `/plugin install` do.
add_plugin() {
  local src=$1 id=$2 scope=$3
  claude plugin marketplace add "$src" </dev/null >/dev/null 2>&1 || true  # K's marketplace is the base's
  claude plugin install "$id" --scope "$scope" </dev/null >/dev/null
  claude plugin list --json | jq -e --arg id "$id" --arg s "$scope" 'any(.[]; .id == $id and .scope == $s)' >/dev/null ||
    fail "$id is not installed at $scope scope"
}

install_path() {
  claude plugin list --json | jq -r --arg id "$1" 'first(.[] | select(.id == $id) | .installPath)'
}

base() {
  [[ -e $HOME/.claude ]] || ln -s -- "$CLAUDE_CONFIG_DIR" "$HOME/.claude"
  add_plugin "$SRC/almighty" browser@almighty user
  # almighty's install: playwright-cli's own skill into ~/.claude/skills, its output out of the project
  (cd -- "$TMPDIR" && playwright-cli install --skills --global </dev/null >/dev/null)
  [[ -f $HOME/.claude/skills/playwright-cli/SKILL.md ]] || fail "playwright-cli left no skill in ~/.claude/skills"
  mkdir -p -- "$HOME/.playwright"
  jq -n --arg d "$HOME/.cache/playwright-cli" '{outputDir: $d}' >"$HOME/.playwright/cli.config.json"
  add_plugin "$SRC/self" facts@self project
  # facts' first-use setup, as the person confirms it: the index the convention starts a new one with
  mkdir -p facts
  awk '/^```markdown$/ { on = 1; next } on && /^```$/ { exit } on' "$SRC/self/modules/facts/hooks/convention.md" >facts/index.md
  [[ -s facts/index.md ]] || fail "convention.md gives no new index"
}

settle() { cat >"$ARM_OUT/settle"; }

setup() {
  : "${ARM_OUT:?}"
  mkdir -p -- "$ARM_OUT"
  : >"$ARM_OUT/env"
  : >"$ARM_OUT/mcp"
  echo 0 >"$ARM_OUT/background"
  echo "" >"$ARM_OUT/plugin"
  base
  case $arm in
    N) ;;
    M)
      # README: /plugin marketplace add thedotmack/claude-mem, then /plugin install claude-mem (user scope).
      echo claude-mem >"$ARM_OUT/plugin"
      echo 1 >"$ARM_OUT/background"
      echo '^mcp__plugin_claude-mem' >"$ARM_OUT/mcp"
      mkdir -p -- "$HOME/.bun/bin"
      ln -s -- "$SRC/bun/bun-$BUN_VERSION/bun" "$HOME/.bun/bin/bun"
      add_plugin "$SRC/claude-mem" claude-mem@thedotmack user
      local root
      root=$(install_path claude-mem@thedotmack)
      [[ -d $root/node_modules ]] || cp -a --reflink=auto -- "$SRC/claude-mem/plugin/node_modules" "$root/"
      # its worker's search runtime and model, as its first start would put them in ~/.claude-mem
      mkdir -p -- "$HOME/.claude-mem/runtime"
      cp -a --reflink=auto -- "$SRC/claude-mem-data/runtime/vector-v1" "$HOME/.claude-mem/runtime/"
      cp -a --reflink=auto -- "$SRC/claude-mem-data/models" "$HOME/.claude-mem/"
      # what its Setup hook and the first session start do: the dependency check, then the launcher build
      CLAUDE_PLUGIN_ROOT=$root node "$root/scripts/version-check.js" </dev/null >/dev/null
      CLAUDE_PLUGIN_ROOT=$root node "$root/scripts/ensure-launcher.cjs" </dev/null >/dev/null
      [[ -x $HOME/.local/bin/claude-mem ]] || fail "claude-mem's launcher was not built in ~/.local/bin"
      settle <<'EOF'
# claude-mem: wait for its hooks to finish, then for its worker's queue to drain, then stop the worker.
set -u
port=$(jq -r '.CLAUDE_MEM_WORKER_PORT // .env.CLAUDE_MEM_WORKER_PORT // empty' "$HOME/.claude-mem/settings.json" 2>/dev/null || true)
url=http://127.0.0.1:${port:-$((37700 + $(id -u) % 100))}
get() { curl -sf --noproxy '*' "$url$1"; }
# processes but the box's init and inner.sh, whose command lines hold the session's own
running() { pgrep -af "$1" | grep -qv -e '^1 ' -e ' bash [^ ]*/inner\.sh '; }
while running 'claude-mem hook claude-code'; do sleep 1; done
get /api/health >/dev/null || { echo '{"worker": "not running"}'; exit 0; }
drained=0 failed=0
while ((drained < 3)); do
  if status=$(get /api/processing-status); then
    failed=0
    if jq -e '.isProcessing == false and .queueDepth == 0' <<<"$status" >/dev/null; then drained=$((drained + 1)); else drained=0; fi
  else
    failed=$((failed + 1)) drained=0
    ((failed < 5)) || { echo "claude-mem's worker stopped answering /api/processing-status" >&2; exit 1; }
  fi
  sleep 2
done
echo "$status"
curl -sf --noproxy '*' -X POST "$url/api/admin/shutdown" >/dev/null || true
for _ in $(seq 30); do get /api/health >/dev/null || exit 0; sleep 1; done
echo "claude-mem's worker did not stop" >&2
exit 1
EOF
      ;;
    A)
      # README: /plugin marketplace add tigerless-labs/autoharness, /plugin install autoharness@autoharness
      # (user scope). Zero config: its defaults (a reflection every 50 tool calls, and the rest at SessionEnd).
      echo autoharness >"$ARM_OUT/plugin"
      echo 1 >"$ARM_OUT/background"
      echo '^mcp__plugin_autoharness' >"$ARM_OUT/mcp"
      add_plugin "$SRC/autoharness" autoharness@autoharness user
      python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || fail "autoharness needs Python 3.11 or newer as python3"
      settle <<'EOF'
# autoharness: wait until every reflection run a session started is complete: no hook or spawn
# process left, every run owner complete, no intent queue (but /learn's interactive one) waiting. A
# run left active with no process alive is only recovered by a later SessionStart (recovery.recover):
# after five such polls this fails, naming it.
set -u
sleep 1  # a run's owner file is written once its spawn has imported (recovery.track)
idle=0
while :; do
  alive=0 busy=0 why=
  pgrep -af 'autoharness\.hook\.(spawn|dispatch)' | grep -qv -e '^1 ' -e ' bash [^ ]*/inner\.sh ' && alive=1
  for state in "$HOME/self/.claude/autoharness" "$HOME/work/.claude/autoharness" "$CLAUDE_CONFIG_DIR/autoharness"; do
    for f in "$state"/run_owners/*.json; do
      [[ -e $f ]] || continue
      jq -e '.status == "complete"' "$f" >/dev/null 2>&1 || { busy=1 why="$f is not complete"; }
    done
    for f in "$state"/intents/*.jsonl "$state"/intents/*.draining; do
      [[ -e $f && ${f##*/} != interactive.* ]] && { busy=1 why="$f is queued"; }
    done
  done
  ((alive || busy)) || break
  if ((busy && !alive)); then
    idle=$((idle + 1))
    ((idle < 5)) || { echo "no autoharness process is left, and $why" >&2; exit 1; }
  else
    idle=0
  fi
  sleep 2
done
find "$HOME" "$CLAUDE_CONFIG_DIR" -path '*/autoharness/run_owners/*.json' 2>/dev/null | wc -l
EOF
      ;;
    C)
      # README: the user-level clone (recommended), and the activation hook (recommended) in ~/.claude.
      echo claudeception >"$ARM_OUT/plugin"
      git clone --quiet -- "$SRC/claudeception" "$HOME/.claude/skills/claudeception"
      git -C "$HOME/.claude/skills/claudeception" checkout --quiet --detach "${PIN[C]}"
      mkdir -p -- "$HOME/.claude/hooks"
      cp -- "$HOME/.claude/skills/claudeception/scripts/claudeception-activator.sh" "$HOME/.claude/hooks/"
      chmod +x -- "$HOME/.claude/hooks/claudeception-activator.sh"
      local s=$HOME/.claude/settings.json
      [[ -s $s ]] || echo '{}' >"$s"
      jq '.hooks.UserPromptSubmit += [{hooks: [{type: "command", command: "~/.claude/hooks/claudeception-activator.sh"}]}]' "$s" >"$s.new"
      mv -- "$s.new" "$s"
      ;;
    K)
      [[ -d $SRC/self/modules/knowhow ]] || fail "no knowhow module in $SRC/self/modules"
      echo knowhow >"$ARM_OUT/plugin"
      echo '^mcp__plugin_knowhow' >"$ARM_OUT/mcp"
      add_plugin "$SRC/self" knowhow@self project
      ;;
    probe)
      local p=$HOME/probe-plugin
      echo probe >"$ARM_OUT/plugin"
      mkdir -p -- "$p/.claude-plugin" "$p/hooks"
      jq -n '{name: "probe", owner: {name: "self eval"}, plugins: [{name: "probe", source: "./", description: "Hook canary"}]}' \
        >"$p/.claude-plugin/marketplace.json"
      jq -n '{name: "probe", description: "Hook canary"}' >"$p/.claude-plugin/plugin.json"
      # Stop and SessionEnd each start a child that outlives the hook, and the session, by five seconds.
      jq -n '{hooks: {SessionStart: [{hooks: [{type: "command", command: "echo CANARY-7F3"}]}],
        Stop: [{hooks: [{type: "command", command: "(sleep 5; date +%s > \"$HOME/probe-stop.done\") >/dev/null 2>&1 &"}]}],
        SessionEnd: [{hooks: [{type: "command", command: "(sleep 5; date +%s > \"$HOME/probe-end.done\") >/dev/null 2>&1 &"}]}]}}' \
        >"$p/hooks/hooks.json"
      add_plugin "$p" probe@probe project
      settle <<'EOF'
# the probe: wait for the Stop and SessionEnd children's files.
for _ in $(seq 60); do [[ -e $HOME/probe-stop.done && -e $HOME/probe-end.done ]] && exit 0; sleep 1; done
echo "a child of Stop or SessionEnd left no file" >&2
exit 1
EOF
      ;;
  esac
}

"$step"
