"""Scores, paired deltas, gates, cost and time, over every graded replicate.

    python3 summary.py [arm ...] [--root DIR]

Each run folder under <root>/<arm>/ is regraded (grading is deterministic, so a grader fix applies
to old runs). A case's score for an arm is the mean, over its replicates, of the fraction of the
case's graders that passed. For each arm against N, the paired delta over the cases both have is
D = mean(d_i), SE = sd(d_i)/sqrt(n), reported as D +/- 1.96 SE (almighty's method), with the
t-interval alongside. The decision rule (README) asks, for K, that the t-interval over all 16 cases
lie above 0 and that K fail no gate. Cost is the main sessions' plus their background calls; time
includes each session's settle. Both are reported, unscored."""
import argparse
import io
import json
import math
import shutil
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True
import grade  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = Path.home() / ".local" / "state" / "self-eval" / "knowhow"
T975 = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145, 2.131,
        2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042]


def paired(a, b):
    """Paired delta of score dicts a - b over their common cases: n, D, SE, 1.96 half-width, t half-width."""
    common = sorted(set(a) & set(b))
    d = [a[k] - b[k] for k in common]
    n = len(d)
    if n < 2:
        return {"n": n}
    mean = sum(d) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in d) / (n - 1))
    se = sd / math.sqrt(n)
    t = T975[n - 2] if n - 1 <= len(T975) else 1.96
    return {"n": n, "D": mean, "SE": se, "z": 1.96 * se, "t": t * se}


def above(p):
    return p.get("n", 0) >= 2 and p["D"] - p["t"] > 0


def fmt(p, total):
    if p.get("n", 0) < 2:
        return f"n={p.get('n', 0)}: too few cases"
    return (f"D = {p['D']:+.3f} +/- {p['z']:.3f} (95%: {p['D'] - p['z']:+.3f} to {p['D'] + p['z']:+.3f}; "
            f"t-interval +/- {p['t']:.3f}), n = {p['n']}" + ("  clears zero" if abs(p["D"]) > p["z"] else "")
            + ("  t-interval above 0" if above(p) else "")
            + (f"  (n {p['n']} < {total} cases: not the decision rule)" if p["n"] < total else ""))


def arm_scores(run_dirs):
    """Mean score per case over the replicates, plus the graded replicates themselves."""
    runs = [grade.grade(d) for d in run_dirs]
    per = {}
    for g in runs:
        for cid, r in g["cases"].items():
            if "score" in r:
                per.setdefault(cid, []).append(r["score"])
    return {cid: sum(v) / len(v) for cid, v in per.items()}, runs


def too_easy(n_runs):
    """Gate A: in N's first (pilot) replicate, R1 already shows no stumble in either family."""
    if not n_runs:
        return False
    first = min(n_runs, key=lambda g: g["run"])
    r1 = [first["cases"].get(f"{f}.R1", {}) for f in ("U", "H")]
    return all(r.get("graders") and all(v["pass"] for k, v in r["graders"].items() if k.startswith("no_")) for r in r1)


def report(root, arms=()):
    found = sorted(p.name for p in root.iterdir() if p.is_dir() and p.name != "probe") if root.is_dir() else []
    arms = list(arms) or found
    if missing := [x for x in arms if not list((root / x).glob("*/meta.json"))]:
        return f"no results for arm {', '.join(missing)} in {root}"
    if not arms:
        return f"no results in {root}"
    order = [c["id"] for c in grade.cases()["cases"]]
    scores, runs = {}, {}
    for x in arms:
        scores[x], runs[x] = arm_scores([m.parent for m in sorted((root / x).glob("*/meta.json"))])
    w = max(5, *map(len, arms))
    out = io.StringIO()
    p = lambda *a: print(*a, file=out)
    p("case   " + "  ".join(f"{x:>{w}}" for x in arms))
    for cid in order:
        p(f"{cid:<6} " + "  ".join(f"{scores[x][cid]:{w}.2f}" if cid in scores[x] else f"{'-':>{w}}" for x in arms))
    p("runs   " + "  ".join(f"{len(runs[x]):>{w}}" for x in arms))
    sess = {x: [s for g in runs[x] for s in g["sessions"].values()] for x in arms}
    main = {x: sum(s.get("costUsd") or 0 for s in sess[x]) for x in arms}
    bg = {x: sum(s.get("backgroundUsd") or 0 for s in sess[x]) for x in arms}
    p("cost$  " + "  ".join(f"{main[x] + bg[x]:{w}.2f}" for x in arms) + "   (main sessions plus background calls)")
    p("bg$    " + "  ".join(f"{bg[x]:{w}.2f}" for x in arms))
    p("min    " + "  ".join(f"{sum((s.get('seconds') or 0) for s in sess[x]) / 60:{w}.1f}" for x in arms) + "   (settle included)")
    p()
    if "N" in arms:
        for x in arms:
            if x != "N":
                p(f"{x} vs N: {fmt(paired(scores[x], scores['N']), len(order))}")
        if too_easy(runs["N"]):
            p("gate A: N's R1 shows no stumble in the pilot, in either family: the portal is too easy, harden it first")
    elif len(arms) > 1:
        p("no results for arm N: the deltas need it")
    for x in arms:
        failed = {gate: [w for g in runs[x] for w in g["gates"][gate]] for gate in ("B", "C", "R", "N4")}
        p(f"{x}: " + "; ".join(f"gate {gate} {'pass' if not why else 'FAIL (' + ', '.join(why[:3]) + (' ...' if len(why) > 3 else '') + ')'}"
                              for gate, why in failed.items()))
        unknown = sorted({m for s in sess[x] for m in s.get("unknownModels") or []})
        if unknown:
            p(f"{x}: background calls of models without a price row, priced at the dearest: {', '.join(unknown)}")
        if x == "K" and "N" in arms:
            pk = paired(scores["K"], scores["N"])
            ok = above(pk) and pk["n"] == len(order) and not any(failed.values())
            if min(len(runs["K"]), len(runs["N"])) < 3:
                p(f"K: needs 3 replicates of K and N before the decision rule applies (K {len(runs['K'])}, N {len(runs['N'])})")
            else:
                p("K: Adopt (the decision rule holds)" if ok else
                  "K: not Adopt by the decision rule: " + ("the t-interval over all cases is not above 0" if not (above(pk) and pk["n"] == len(order))
                                                           else "it fails a gate") + "; almighty's method applies")
    split = [cid for cid in order if len({round(scores[x][cid], 6) for x in arms if cid in scores[x]}) > 1]
    p("\ndisagree (rerun 3x):", " ".join(split) or "none")
    return out.getvalue().rstrip()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("arms", nargs="*", help="default: every arm with results")
    ap.add_argument("--root", type=Path, default=ROOT)
    a = ap.parse_args()
    print(report(a.root, a.arms))


def selftest():
    """A paired delta's arithmetic; the canned K-like and N runs give K "t-interval above 0", Adopt
    only with three replicates of each, and the canned tie (N's run under both names) does not."""
    p = paired({i: 1.0 if i < 4 else 0.0 for i in range(15)}, {i: 0.0 for i in range(15)})
    ok = abs(p["D"] - 0.2667) < 1e-3 and abs(p["z"] - 0.232) < 1e-3 and abs(p["t"] / p["z"] - 2.145 / 1.96) < 1e-6
    bad = [] if ok else [f"summary: paired() gives {p}, expected D 0.267 +/- 0.232"]
    runs = HERE / "testdata" / "runs"
    with redirect_stdout(io.StringIO()):
        klike = report(runs, ["N", "K"])
    line = next((l for l in klike.splitlines() if l.startswith("K vs N:")), "")
    if "t-interval above 0" not in line or "not the decision rule" in line:
        bad.append(f"summary: the canned K-like runs should give K a t-interval above 0 over all cases: {line or klike[:300]}")
    if "K: Adopt" in klike or "K: needs 3 replicates" not in klike:
        bad.append("summary: one replicate of K and N should give no Adopt line, only \"needs 3 replicates\"")
    with tempfile.TemporaryDirectory() as d:  # three replicates of each: the decision rule applies
        for arm in ("N", "K"):
            for r in ("r1", "r2", "r3"):
                shutil.copytree(runs / arm / "r1", Path(d) / arm / r)
        with redirect_stdout(io.StringIO()):
            three = report(Path(d), ["N", "K"])
    if "K: Adopt (the decision rule holds)" not in three:
        bad.append("summary: three replicates of the canned K-like and N runs should give K: Adopt")
    with tempfile.TemporaryDirectory() as d:
        for arm in ("N", "K"):
            shutil.copytree(runs / "N", Path(d) / arm)
        with redirect_stdout(io.StringIO()):
            tie = report(Path(d), ["N", "K"])
    line = next((l for l in tie.splitlines() if l.startswith("K vs N:")), "")
    if not line or "t-interval above 0" in line or "K: Adopt" in tie:
        bad.append(f"summary: the canned tie should not give K a t-interval above 0: {line or tie[:300]}")
    return bad


if __name__ == "__main__":
    main()
