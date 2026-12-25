"""Design file for the Opus -> Haiku drafting test. The rule below is fixed before any grading.

  python swap_test.py tables               sample sizes, decision table, error rates
  python swap_test.py pilot grades.csv     after the first 50 tickets: stop or go on, and to what N
  python swap_test.py decide grades.csv    final verdict

grades.csv, one row per ticket:
  ticket_id,customer_id,opus_pass,haiku_pass,opus_critical,haiku_critical   (flags are 0 or 1)
"""
import csv
import math
import sys

MARGIN = 0.05          # Haiku may be at most this much worse on send-ready rate
Z = 1.6449             # one-sided 95%
CRIT_EXCESS_MAX = 3    # (Haiku-only critical) minus (Opus-only critical) allowed at the end
PILOT_N = 50
PILOT_STOP_NET = 7     # stop early if Haiku's net loss in the pilot reaches this many tickets
PILOT_STOP_CRIT = 3    # or if Haiku-only critical errors reach this many
# final N, chosen from how often the two models' grades differ in the pilot (not which one won)
N_BY_DIFFER = [(4, 200), (6, 300), (50, 350)]   # (differing tickets out of 50, up to and including; N)
SEED_NOTE = "exclude the 12 tuning customers; one ticket per customer"


def lower_stat(n, opus_only, haiku_only, margin=MARGIN):
    """Tango score statistic for H0: Haiku is worse than Opus by at least `margin`."""
    b, c = opus_only, haiku_only
    rest = n - b - c

    def slope(q):  # derivative of the log-likelihood with p(haiku_only)=q, p(opus_only)=q+margin
        s = 0.0
        if c:
            s += c / q
        if b:
            s += b / (q + margin)
        if rest:
            s -= 2 * rest / (1 - 2 * q - margin)
        return s

    lo, hi = 1e-12, (1 - margin) / 2 - 1e-12
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if slope(mid) > 0 else (lo, mid)
    var = n * (2 * lo + margin - margin ** 2)
    return (c - b + n * margin) / math.sqrt(var)


def max_net_loss(n, differ, margin=MARGIN):
    """Largest (opus_only - haiku_only) that still passes, given `differ` tickets; None if none."""
    best = None
    for b in range(differ + 1):
        if lower_stat(n, b, differ - b, margin) > Z:
            best = 2 * b - differ
    return best


def binom_logpmf(k, n, p):
    if p <= 0:
        return 0.0 if k == 0 else -math.inf
    if p >= 1:
        return 0.0 if k == n else -math.inf
    return (math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
            + k * math.log(p) + (n - k) * math.log1p(-p))


def pass_probability(n, differ_rate, true_diff, margin=MARGIN):
    """Exact chance the quality rule passes. true_diff = Haiku pass rate minus Opus pass rate."""
    p_haiku_only_given_differ = (differ_rate + true_diff) / 2 / differ_rate
    total = 0.0
    for d in range(n + 1):
        pd = math.exp(binom_logpmf(d, n, differ_rate))
        if pd < 1e-10:
            continue
        limit = max_net_loss(n, d, margin)
        if limit is None:
            continue
        need_c = math.ceil((d - limit) / 2)  # net loss = d - 2c <= limit
        total += pd * sum(math.exp(binom_logpmf(c, d, p_haiku_only_given_differ))
                          for c in range(max(need_c, 0), d + 1))
    return total


def n_formula(differ_rate, true_diff, margin, power_z=0.8416):
    return math.ceil((Z + power_z) ** 2 * (differ_rate - true_diff ** 2) / (margin + true_diff) ** 2)


def crit_gate_pass(n, opus_rate, haiku_rate):
    """Chance the critical-error gate passes, errors independent between the two drafts."""
    pb = haiku_rate * (1 - opus_rate)   # haiku only
    pc = opus_rate * (1 - haiku_rate)   # opus only
    differ = pb + pc
    total = 0.0
    for d in range(n + 1):
        pd = math.exp(binom_logpmf(d, n, differ))
        if pd < 1e-10:
            continue
        # haiku_only - (d - haiku_only) <= MAX
        top = math.floor((CRIT_EXCESS_MAX + d) / 2)
        total += pd * sum(math.exp(binom_logpmf(k, d, pb / differ)) for k in range(0, min(top, d) + 1))
    return total


def tables():
    print("Tickets needed, 80% chance of passing (formula)")
    print("margin  true_diff  differ=5%  10%  15%  20%")
    for margin in (0.03, 0.05, 0.10):
        for diff in (0.0, -0.02):
            row = [n_formula(r, diff, margin) for r in (0.05, 0.10, 0.15, 0.20)]
            print(f"{margin:>5.0%}  {diff:>+8.0%}  " + "  ".join(f"{x:>5}" for x in row))

    print("\nExact chance of passing the quality rule (margin 5)")
    print("  N  differ  truly_equal  2pt_worse  5pt_worse(false pass)  10pt_worse")
    for n in (60, 200, 300, 350):
        for r in (0.10, 0.15):
            vals = [pass_probability(n, r, d) for d in (0.0, -0.02, -0.05, -0.10)]
            print(f"{n:>4} {r:>6.0%}  " + "  ".join(f"{v:>10.1%}" for v in vals))

    print("\nDecision table: largest allowed net loss (Opus-only passes minus Haiku-only passes)")
    for n in (200, 300, 350):
        cells = []
        for d in (10, 15, 20, 25, 30, 40, 50, 60):
            m = max_net_loss(n, d)
            cells.append(f"differ {d}: {'none' if m is None else m}")
        print(f"N={n}  " + " | ".join(cells))

    print("\nCritical-error gate, chance of passing (Opus critical rate 2%)")
    for n in (200, 300, 350):
        print(f"N={n}  " + "  ".join(f"Haiku {h:.0%}: {crit_gate_pass(n, 0.02, h):.0%}" for h in (0.02, 0.04, 0.06, 0.08)))

    print("\nApprox. chance of SWITCH when the models are truly equal (quality x safety, Opus critical 2%)")
    for n, r in ((200, 0.08), (300, 0.12), (350, 0.15)):
        print(f"  N={n}, differ {r:.0%}: {pass_probability(n, r, 0.0) * crit_gate_pass(n, 0.02, 0.02):.0%}")

    print("\nPilot: chance of an early stop on net loss >= %d of %d" % (PILOT_STOP_NET, PILOT_N))
    for diff in (0.0, -0.05, -0.15):
        r = 0.15 if diff > -0.1 else 0.20
        p_b = (r - diff) / 2
        p_c = (r + diff) / 2
        total = 0.0
        for b in range(PILOT_N + 1):
            for c in range(PILOT_N + 1 - b):
                if b - c >= PILOT_STOP_NET:
                    total += math.exp(binom_logpmf(b, PILOT_N, p_b) + binom_logpmf(c, PILOT_N - b, p_c / (1 - p_b)))
        print(f"  true diff {diff:+.0%}, differ {r:.0%}: {total:.1%}")


def load(path):
    need = ["ticket_id", "customer_id", "opus_pass", "haiku_pass", "opus_critical", "haiku_critical"]
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows or any(k not in rows[0] for k in need):
        sys.exit(f"Cannot read {path}: needs a header row with {','.join(need)}. Fix the file and rerun.")
    for r in rows:
        for k in need[2:]:
            if r[k].strip() not in ("0", "1"):
                sys.exit(f"Ticket {r['ticket_id']}: {k} is '{r[k]}', must be 0 or 1. Grade it and rerun.")
            r[k] = int(r[k])
    for k in ("ticket_id", "customer_id"):
        if len({r[k] for r in rows}) != len(rows):
            sys.exit(f"Repeated {k} in {path}: the plan is {SEED_NOTE}. Redraw the repeats and rerun.")
    return rows


def counts(rows, a, b):
    return (sum(r[a] and not r[b] for r in rows), sum(r[b] and not r[a] for r in rows))


def pilot(path):
    rows = load(path)
    if len(rows) != PILOT_N:
        sys.exit(f"Pilot needs exactly {PILOT_N} graded tickets, found {len(rows)}.")
    opus_only, haiku_only = counts(rows, "opus_pass", "haiku_pass")
    haiku_crit, _ = counts(rows, "haiku_critical", "opus_critical")
    if opus_only - haiku_only >= PILOT_STOP_NET or haiku_crit >= PILOT_STOP_CRIT:
        print(f"STOP. Haiku net loss {opus_only - haiku_only}, Haiku-only critical errors {haiku_crit}.")
        print("Next: read those tickets, rework the Haiku prompt on the old 60, then test again on unused customers.")
        return
    differ = opus_only + haiku_only
    n = next(size for top, size in N_BY_DIFFER if differ <= top)
    print(f"GO ON. Grades differ on {differ}/{PILOT_N} tickets, so final N = {n}.")
    print(f"Next: draw {n - PILOT_N} more tickets, same method, same frozen prompts; then run 'decide' on all {n}.")


def decide(path):
    rows = load(path)
    n = len(rows)
    if n not in [size for _, size in N_BY_DIFFER]:
        sys.exit(f"{n} tickets graded; the verdict is only read at N = 200, 300 or 350 as set by the pilot. Finish grading.")
    opus_only, haiku_only = counts(rows, "opus_pass", "haiku_pass")
    h_crit, o_crit = counts(rows, "haiku_critical", "opus_critical")
    quality = lower_stat(n, opus_only, haiku_only) > Z
    safety = h_crit - o_crit <= CRIT_EXCESS_MAX
    for m in ("opus", "haiku"):
        print(f"{m}: send-ready {sum(r[m + '_pass'] for r in rows)}/{n}, critical {sum(r[m + '_critical'] for r in rows)}")
    print(f"Opus-only passes {opus_only}, Haiku-only passes {haiku_only}: net loss {opus_only - haiku_only}, "
          f"allowed {max_net_loss(n, opus_only + haiku_only)} -> quality {'PASS' if quality else 'FAIL'}")
    print(f"Critical: Haiku-only {h_crit}, Opus-only {o_crit} -> safety {'PASS' if safety else 'FAIL'}")
    if quality and safety:
        print("SWITCH. Next: move a share of live tickets to Haiku and keep the weekly spot check in plan.md.")
    else:
        print("DO NOT SWITCH. Next: read every Opus-only and Haiku-critical ticket and sort them by cause.")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["tables"]:
        tables()
    elif len(args) == 2 and args[0] == "pilot":
        pilot(args[1])
    elif len(args) == 2 and args[0] == "decide":
        decide(args[1])
    else:
        sys.exit(__doc__)
