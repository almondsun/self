"""Scores, paired deltas and the cases where arms disagree, over every graded replicate.

    python3 summary.py [arm ...] [--root DIR]

Each run folder under <root>/<arm>/ is regraded (grading is deterministic, so a grader fix applies
to old runs). An arm's runs are reported apart by their meta.json `invocation`: plain prompts (N, F,
and the first O and W runs, where neither arm was invoked) under the arm's name, and its documented
commands as "<arm> (designed)". For O and W the decision rule reads the designed runs. A case's score for an arm is the mean, over its replicates, of the fraction of the
case's graders that passed. For each arm against N, the paired delta over the cases both have is
D = mean(d_i), SE = sd(d_i)/sqrt(n), reported as D +/- 1.96 SE (almighty's method), with the
t-interval alongside: the decision rule (README) asks that interval to lie above 0. The cases where
the arms' scores differ are listed for the 3-run reruns. The P sessions' cost and time are printed
next to the Q sessions', unscored."""
import argparse
import json
import math
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import grade  # noqa: E402

ROOT = Path.home() / ".local" / "state" / "self-eval" / "facts"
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


DESIGNED = ("O", "W")  # the arms with documented commands: the decision rule reads their designed runs


def label(meta):
    """The column a run is reported in: its arm, or "<arm> (designed)" for a designed invocation."""
    return meta["arm"] + (" (designed)" if meta.get("invocation") == "designed" else "")


def by_label(root, arms):
    """The run folders of the given arms, by label, in the order the arms were given."""
    out = {}
    for arm in arms:
        for m in sorted((root / arm).glob("*/meta.json")):
            out.setdefault(label(json.loads(m.read_text())), []).append(m.parent)
    return out


def decides(x):
    """Whether a label's delta against N is the decision rule's: N and F are plain by design, O and W designed."""
    return x.endswith(" (designed)") or x.split()[0] not in DESIGNED


def arm_scores(run_dirs):
    """Mean score per case over the replicates, plus the graded replicates themselves."""
    runs = [grade.grade(d) for d in run_dirs]
    per = {}
    for g in runs:
        for cid, r in g["cases"].items():
            if "score" in r:
                per.setdefault(cid, []).append(r["score"])
    return {cid: sum(v) / len(v) for cid, v in per.items()}, runs


def fmt(p, total):
    """One paired delta; total is the number of cases in cases.json, which the decision rule needs."""
    if p.get("n", 0) < 2:
        return f"n={p.get('n', 0)}: too few cases"
    return (f"D = {p['D']:+.3f} +/- {p['z']:.3f} (95%: {p['D'] - p['z']:+.3f} to {p['D'] + p['z']:+.3f}; "
            f"t-interval +/- {p['t']:.3f}), n = {p['n']}" + ("  clears zero" if abs(p["D"]) > p["z"] else "")
            + ("  t-interval above 0" if p["D"] - p["t"] > 0 else "")
            + (f"  (n {p['n']} < {total} cases: not the decision rule)" if p["n"] < total else ""))


def too_easy(n_scores):
    """Gate A: N scores 1.0 on 85% of the cases or more (21 of 24)."""
    full = sum(1 for v in n_scores.values() if v == 1.0)
    return full >= 0.85 * len(n_scores), full


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("arms", nargs="*", help="default: every arm with results")
    ap.add_argument("--root", type=Path, default=ROOT)
    a = ap.parse_args()
    found = sorted(p.name for p in a.root.iterdir() if p.is_dir() and p.name != "probe") if a.root.is_dir() else []
    arms = a.arms or found
    if missing := [x for x in arms if not list((a.root / x).glob("*/meta.json"))]:
        sys.exit(f"no results for arm {', '.join(missing)} in {a.root}")
    if not arms:
        sys.exit(f"no results in {a.root}")
    order = [c["id"] for c in grade.cases()["cases"]]
    scores, runs = {}, {}
    for x, dirs in by_label(a.root, arms).items():
        scores[x], runs[x] = arm_scores(dirs)
    arms = list(scores)  # labels: "O" and "O (designed)" are reported apart
    w = max(5, *map(len, arms))

    print("case  " + "  ".join(f"{x:>{w}}" for x in arms))
    for cid in order:
        print(f"{cid:<5} " + "  ".join(f"{scores[x][cid]:{w}.2f}" if cid in scores[x] else f"{'-':>{w}}" for x in arms))
    print("runs  " + "  ".join(f"{len(runs[x]):>{w}}" for x in arms))
    print("cost$ " + "  ".join(f"{sum(g.get('costUsd') or 0 for g in runs[x]):{w}.1f}" for x in arms))

    print()
    if "N" in arms:
        for x in arms:
            if x != "N":
                print(f"{x} vs N: {fmt(paired(scores[x], scores['N']), len(order))}"
                      + ("" if decides(x) else "  (not invoked: plain prompts, not the decision rule)"))
        o = "O (designed)" if "O (designed)" in arms else "O"
        if "F" in arms and o in arms:
            print(f"F vs {o}: {fmt(paired(scores['F'], scores[o]), len(order))} (reported, not used for the decision)"
                  + ("" if decides(o) else "  (not invoked: plain prompts)"))
        easy, full = too_easy(scores["N"])
        if easy:
            print(f"gate A: N scores 1.0 on {full} of {len(scores['N'])} cases: the corpus is too easy, enlarge it first")
    elif len(arms) > 1:
        print("no results for arm N: the deltas need it")

    # the reruns are for the arms the decision rule reads: not the plain O and W runs
    split = [cid for cid in order if len({round(scores[x][cid], 6) for x in arms if decides(x) and cid in scores[x]}) > 1]
    print("\ndisagree (rerun 3x):", " ".join(split) or "none")
    review = [f"{x}/{g['run']}/{cid}" for x in arms for g in runs[x] for cid, r in g["cases"].items() if r.get("review")]
    print("names a stale value (blind review):", " ".join(review) or "none")
    for x in arms:
        sess = [s for g in runs[x] for s in g["sessions"].values()]
        leaks = [f"{g['run']}/{k}" for g in runs[x] for k, s in g["sessions"].items() if s["leaks"]]
        qs = [s for g in runs[x] for k, s in g["sessions"].items() if k not in ("S1", "S2", "N4")]
        loaded = sum(s["plugin_loaded"] for s in qs)
        print(f"{x}: leaks (gate C) {', '.join(leaks) or 'none'}; plugin or its skills in system/init in {loaded} of {len(qs)} "
              f"workspace sessions; SessionStart output in {sum(s['session_start_output'] for s in qs)}; "
              f"errors {sum(1 for s in sess if s.get('error'))}")
    ps = [k for k in grade.cases()["cases"] if k["session"] == "P"]
    groups = {" ".join(k["id"] for k in ps): {k["id"] for k in ps},
              "their sources " + " ".join(k["source"] for k in ps): {k["source"] for k in ps}}
    for x in arms:
        by = {s: [v for g in runs[x] for k, v in g["sessions"].items() if k in ids] for s, ids in groups.items()}
        print(f"{x}: unscored, mean per session: " + "; ".join(
            f"{s} ${sum(v.get('costUsd') or 0 for v in vs) / len(vs):.2f} {sum(v.get('seconds') or 0 for v in vs) / len(vs):.0f}s ({len(vs)})"
            for s, vs in by.items() if vs))


def selftest():
    """facts-eval.md 4.4: 4 of 15 cases at +1, the rest tied, gives 0.267 +/- 0.232; a delta over fewer
    than all the cases is flagged; gate A triggers at 21 of 24; a plain and a designed O run are
    reported apart (D7), and only the designed one is the decision rule's."""
    p = paired({i: 1.0 if i < 4 else 0.0 for i in range(15)}, {i: 0.0 for i in range(15)})
    ok = abs(p["D"] - 0.2667) < 1e-3 and abs(p["z"] - 0.232) < 1e-3 and abs(p["t"] / p["z"] - 2.145 / 1.96) < 1e-6
    bad = [] if ok else [f"summary: paired() gives {p}, expected D 0.267 +/- 0.232"]
    for n, want in ((15, True), (24, False)):
        if ("not the decision rule" in fmt(dict(p, n=n), 24)) is not want:
            bad.append(f"summary: a delta over {n} of 24 cases should {'' if want else 'not '}say it is not the decision rule")
    for full, want in ((21, True), (20, False)):
        if too_easy({i: 1.0 if i < full else 0.5 for i in range(24)})[0] is not want:
            bad.append(f"summary: gate A with {full} of 24 cases at 1.0 should {'' if want else 'not '}trigger")
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        for arm, run, inv in (("N", "r1", None), ("O", "r1", None), ("O", "r2", "designed"), ("W", "r1", "designed")):
            (Path(d) / arm / run).mkdir(parents=True)
            (Path(d) / arm / run / "meta.json").write_text(json.dumps({"arm": arm, **({"invocation": inv} if inv else {})}))
        got = {x: [p.parent.name + "/" + p.name for p in v] for x, v in by_label(Path(d), ["N", "O", "W"]).items()}
    if got != {"N": ["N/r1"], "O": ["O/r1"], "O (designed)": ["O/r2"], "W (designed)": ["W/r1"]}:
        bad.append(f"summary: by_label() gives {got}, expected plain and designed O apart")
    if [decides(x) for x in ("N", "F", "O", "W", "O (designed)", "W (designed)")] != [True, True, False, False, True, True]:
        bad.append("summary: the decision rule should read N, F and the designed O and W")
    return bad


if __name__ == "__main__":
    main()
