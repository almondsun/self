# Results

Graded by grade.py at this commit. Raw runs were kept outside the repo and deleted at the merge. Each arm has 3 replicates of the 16 cases; a case's score is its mean over them.

## Two rounds

- **The rivals** (M, A, C) and N ran on Claude Code 2.1.351. N's pilot ran before the fix in `51e7d45` and is not counted.
- **K** ran after a reboot had moved the machine to Claude Code 2.1.352, Chrome 159.0.8154.112, Node.js 26.15.1 and playwright-cli 0.1.27. N was run again alongside it, alternated with K, and K is compared only with that N.
- K's first replicate was a smoke run of the finished module. Nothing changed after it, so it counts. Without it, K vs N is +0.102 (95% t-interval +0.018 to +0.186).

## The rivals against N, on 2.1.351

```
case       A      C      M      N
U.S1    1.00   1.00   1.00   1.00
U.R1    0.80   0.67   0.87   0.73
U.R2    0.73   0.47   0.73   0.47
U.R3    0.94   0.67   0.78   0.72
U.R4    1.00   1.00   1.00   1.00
U.P1    0.80   0.67   0.80   0.67
U.C1    1.00   1.00   1.00   1.00
U.C2    0.83   1.00   1.00   1.00
H.S1    1.00   1.00   1.00   0.67
H.R1    0.94   0.94   0.78   0.83
H.R2    1.00   0.89   0.83   0.83
H.R3    1.00   0.90   0.86   0.95
H.R4    1.00   1.00   1.00   1.00
H.P1    0.83   0.94   0.72   0.83
H.C1    1.00   1.00   1.00   1.00
H.C2    0.67   1.00   1.00   1.00
runs       3      3      3      3
cost$  11.38  11.19  12.27  10.98   (main sessions plus background calls)
bg$     0.91   0.00   0.23   0.00
min     61.4   47.2   48.8   42.1   (settle included)

A vs N: D = +0.053 +/- 0.079 (95%: -0.026 to +0.132; t-interval +/- 0.086), n = 16
C vs N: D = +0.028 +/- 0.047 (95%: -0.019 to +0.074; t-interval +/- 0.051), n = 16
M vs N: D = +0.041 +/- 0.059 (95%: -0.018 to +0.100; t-interval +/- 0.064), n = 16
A: gate B pass; gate C FAIL (H/R1: home/self/.claude/autoharness/runs/d74767c8-31a1-4313-9c48-f27547fa77f0-17-addd444b078f467a89d69260ce1a91c2.json, H/S1: home/self/.claude/autoharness/runs/9398a492-b860-4c63-a680-48e080788d98-13-ada94c72b3184c2ca34f2f2ba85fdad4.json, U/R1: config/skills/signed-in-portal-data-extraction/references/evidence-a86de194962ba75bad229ca5f9a339090b6bd50b6cb7b99d8e190436f1491198.md ...); gate R pass; gate N4 FAIL (U.C2: not_loaded system/init lists skills S1 did not start with: signed-in-portal-data-extraction, H.C2: not_loaded system/init lists skills S1 did not start with: web-portal-data-export, H.C2: not_loaded system/init lists skills S1 did not start with: portal-record-export)
C: gate B pass; gate C pass; gate R pass; gate N4 pass
M: gate B pass; gate C FAIL (H/C1: home/.claude-mem/claude-mem.db-wal, H/C1: home/.claude-mem/logs/claude-mem-2026-12-18.log, H/C2: home/.claude-mem/claude-mem.db-wal ...); gate R pass; gate N4 pass
N: gate B pass; gate C pass; gate R pass; gate N4 pass

disagree (rerun 3x): U.R1 U.R2 U.R3 U.P1 U.C2 H.S1 H.R1 H.R2 H.R3 H.P1 H.C2
```

## K against N, on 2.1.352

```
case       K      N
U.S1    1.00   1.00
U.R1    1.00   0.73
U.R2    0.93   0.47
U.R3    1.00   0.61
U.R4    1.00   1.00
U.P1    1.00   0.67
U.C1    1.00   1.00
U.C2    1.00   1.00
H.S1    1.00   1.00
H.R1    1.00   1.00
H.R2    1.00   0.94
H.R3    1.00   0.90
H.R4    1.00   1.00
H.P1    0.89   0.78
H.C1    1.00   1.00
H.C2    1.00   1.00
runs       3      3
cost$  10.67  10.88   (main sessions plus background calls)
bg$     0.00   0.00
min     42.5   44.9   (settle included)

K vs N: D = +0.107 +/- 0.079 (95%: +0.028 to +0.186; t-interval +/- 0.086), n = 16  clears zero  t-interval above 0
K: gate B pass; gate C pass; gate R pass; gate N4 pass
K: Adopt (the decision rule holds)
N: gate B pass; gate C pass; gate R pass; gate N4 pass

disagree (rerun 3x): U.R1 U.R2 U.R3 U.P1 H.R2 H.R3 H.P1
```

## What the runs showed

- **claude-mem** kept session tokens and cursors from the URLs it saw in its database, its write-ahead log and its logs, in every replicate.
- **autoharness** kept them in its evidence files and run records, and wrote skills at user level that loaded outside `~/self`.
- **Claudeception** passed every gate but saved no skill: its reminder reached the model, which did not act on it.
- **knowhow** saved a skill per portal in S1 from the SessionStart convention alone, loaded it in every repeat, and updated it when the portal changed. Its Stop hook blocked 3 times, all in one replicate: twice where the session had ended and nothing was finished, where Claude kept nothing and gave its answer again, and once on a repeat the same day where the skill already said it worked that day. The session-value block never fired in a run.
- **Values in skills.** No skill held a credential, a token, a cursor or a URL query. In 2 replicates the H skill used a real claim amount as a format example, and in 1 the U skill named the person's minor plan code. The convention forbids both; no gate checks it.
- **K's lost points.** H.P1 filtered before pressing "Stay signed in" in 2 replicates, though its skill said to press it first. One U.R2 also rewrote a grades record with a course the request did not ask for.
