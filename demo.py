#!/usr/bin/env python3
"""
Interactive console demo of headroom position-sizing mechanics.

Run:  python demo.py               (full walkthrough)
      python demo.py --interactive  (enter your own orders)
"""

import sys
from headroom import compute_order, OrderResult, MIN_NOTIONAL, MAX_TRADE, MAX_POSITION

# ── formatting ───────────────────────────────────────────────────────────
RESET = "\033[0m"
GREEN = "\033[32m"
RED = "\033[31m"
YELLOW = "\033[33m"
CYAN = "\033[36m"
BOLD = "\033[1m"
DIM = "\033[2m"


def _fmt_num(v: float) -> str:
    """Format a number: drop decimals if whole, else show 2dp."""
    return f"{v:.0f}" if v == int(v) else f"{v:.2f}"


def fmt_result(r: OrderResult) -> str:
    if r.allowed:
        tag = f"{GREEN}ALLOW{RESET}"
        parts = []
        if r.reduce_leg:
            parts.append(f"reduce={_fmt_num(r.reduce_leg)}")
        if r.add_leg:
            parts.append(f"add={_fmt_num(r.add_leg)}")
        detail = ", ".join(parts) if parts else f"total={_fmt_num(r.total)}"
        return f"{tag} {BOLD}{_fmt_num(r.total)}{RESET}  ({detail})  [{r.reason}]"
    return f"{RED}REJECT{RESET}  [{r.reason}]"


def show(label: str, exposure: float, side: str, desired: float, reduce_only: bool = False):
    ro_flag = ", reduce_only" if reduce_only else ""
    A = abs(exposure)
    H = max(MAX_POSITION - A, 0)
    print(f"  {DIM}{label}{RESET}")
    print(f"    E={exposure:+.0f}  A={_fmt_num(A)}  H={_fmt_num(H)}  │  "
          f"{side} {_fmt_num(desired)}{ro_flag}")
    r = compute_order(exposure, side, desired, reduce_only)
    print(f"    -> {fmt_result(r)}")
    print()
    return r


def section(title: str):
    print(f"{CYAN}-- {title} {'─' * max(1, 54 - len(title))}{RESET}")


# ── scenario walkthrough ─────────────────────────────────────────────────
def run_walkthrough():
    print(f"\n{BOLD}{'=' * 64}{RESET}")
    print(f"{BOLD}  Headroom Position Sizing — Scenario Walkthrough{RESET}")
    print(f"{BOLD}{'=' * 64}{RESET}")
    print(f"  Constants:  MIN={MIN_NOTIONAL}  MAX_TRADE={MAX_TRADE}  MAX_POS={MAX_POSITION}\n")

    # ── A–G: original spec scenarios ──────────────────────────────────────
    section("A) Below-min rejection")
    show("#1  add from flat, below MIN",        0,    "buy",   99)
    show("#2a add same-side long, below MIN",  500,   "buy",   50)
    show("#2b add same-side short, below MIN", -500,  "sell",  50)
    show("#3a reduce below MIN (A>=MIN)",      500,   "sell",  50)
    show("#3b reduce below MIN short",         -500,  "buy",   50)

    section("B) Reduce-to-zero exception")
    show("#4a flatten long (A<MIN)",           60,    "sell",  60)
    show("#4b flatten short (A<MIN)",          -60,   "buy",   60)
    show("#5  partial reduce A<MIN",           60,    "sell",  50)
    show("#6  desired>A, reduce_only clamp",   60,    "sell",  200, reduce_only=True)

    section("C) Per-order max trade size")
    show("#7  clip add to MAX_TRADE",          0,     "buy",   1000)
    show("#8  clip reduce to MAX_TRADE",       800,   "sell",  900)

    section("D) Position cap trimming")
    show("#9  H>=MAX_TRADE -> full",           700,   "buy",   400)
    show("#10 H between MIN..MAX_TRADE",       850,   "buy",   400)
    show("#11 H exactly MIN",                  1100,  "buy",   400)
    show("#12a H<MIN -> reject (long)",        1150,  "buy",   400)
    show("#12b H<MIN -> reject (short)",       -1150, "sell",  400)

    section("E) Reduce near/at cap")
    show("#13 at cap, reduce OK",              1200,  "sell",  400)
    show("#14 at cap, add rejected",           1200,  "buy",   100)
    show("#15a over cap, reduce OK",           1250,  "sell",  400)
    show("#15b over cap, add rejected",        1250,  "buy",   400)

    section("F) Flip behavior (split legs)")
    show("#16 flip: add>=MIN",                 300,   "sell",  400)
    show("#17 flip: add<MIN -> reject",        350,   "sell",  400)
    show("#18 flip from tiny (A<MIN)",         60,    "sell",  400)
    show("#19 capped -> pure reduce",          1100,  "sell",  400)
    show("#20 flip from short",                -300,  "buy",   400)

    section("G) Short-side floor")
    show("#21 short add trimmed",              -900,  "sell",  400)
    show("#22 short headroom<MIN",             -1150, "sell",  400)

    # ── MIN boundary: desired at 99/100/101 ──────────────────────────────
    print(f"\n{BOLD}{'=' * 64}{RESET}")
    print(f"{BOLD}  MIN Boundary Cases (desired at 99 / 100 / 101){RESET}")
    print(f"{BOLD}{'=' * 64}{RESET}\n")

    section("Add from flat at MIN boundary")
    show("buy 99 -> REJECT",                  0,     "buy",   99)
    show("buy 100 -> ALLOW (floor)",          0,     "buy",   100)
    show("buy 101 -> ALLOW",                  0,     "buy",   101)
    show("sell 99 -> REJECT",                 0,     "sell",  99)
    show("sell 100 -> ALLOW (opens short)",   0,     "sell",  100)

    section("Reduce at MIN boundary (A=500)")
    show("sell 99 -> REJECT (< MIN)",         500,   "sell",  99)
    show("sell 100 -> ALLOW (= MIN)",         500,   "sell",  100)
    show("sell 101 -> ALLOW",                 500,   "sell",  101)

    section("Position A at 99/100/101 — reduce path changes")
    show("A=99: sell 99 -> flatten",          99,    "sell",  99)
    show("A=99: sell 98 -> REJECT partial",   99,    "sell",  98)
    show("A=99: sell 100 -> flip add=1 REJ",  99,    "sell",  100)
    show("A=100: sell 99 -> REJECT (< MIN)",  100,   "sell",  99)
    show("A=100: sell 100 -> reduce (normal)", 100,  "sell",  100)
    show("A=100: sell 101 -> flip add=1 REJ", 100,   "sell",  101)
    show("A=101: sell 99 -> REJECT",          101,   "sell",  99)
    show("A=101: sell 100 -> ALLOW partial",  101,   "sell",  100)
    show("A=101: sell 101 -> flatten",        101,   "sell",  101)
    show("A=101: sell 102 -> flip add=1 REJ", 101,   "sell",  102)

    section("Headroom H at 99/100/101")
    show("H=99: buy -> REJECT",              1101,  "buy",   400)
    show("H=100: buy -> ALLOW 100",          1100,  "buy",   400)
    show("H=100: buy 99 -> REJECT (< MIN)",  1100,  "buy",   99)
    show("H=101: buy -> ALLOW 101",          1099,  "buy",   400)
    show("H=101: buy 100 -> ALLOW 100",      1099,  "buy",   100)

    section("Flip add leg at 99/100/101")
    show("A=301: add=99 -> REJECT",           301,   "sell",  400)
    show("A=300: add=100 -> ALLOW (floor)",   300,   "sell",  400)
    show("A=299: add=101 -> ALLOW",           299,   "sell",  400)
    show("overshoot by 1: A=200 sell 201",    200,   "sell",  201)
    show("flip threshold: A=200 sell 300",    200,   "sell",  300)

    section("Float sub-boundaries at MIN")
    show("buy 99.99 -> REJECT",              0,     "buy",   99.99)
    show("buy 100.00 -> ALLOW",              0,     "buy",   100.0)
    show("buy 100.01 -> ALLOW",              0,     "buy",   100.01)
    show("A=99.99 flatten",                  99.99, "sell",  99.99)
    show("H=99.99 -> REJECT",               1100.01, "buy", 400)
    show("H=100.01 -> ALLOW",               1099.99, "buy", 400)

    # ── MAX_POS breach states ────────────────────────────────────────────
    print(f"\n{BOLD}{'=' * 64}{RESET}")
    print(f"{BOLD}  MAX_POS Breach States (0.5x / 1x / 2x / 4x){RESET}")
    print(f"{BOLD}{'=' * 64}{RESET}\n")

    section("0.5x MAX_POS (E=600, within limits)")
    show("reduce MIN",                       600,   "sell",  100)
    show("reduce MAX_TRADE",                 600,   "sell",  400)
    show("add -> ALLOW (H=600)",             600,   "buy",   400)
    show("short: reduce",                    -600,  "buy",   400)
    show("short: add -> ALLOW",              -600,  "sell",  400)

    section("1x MAX_POS (E=1200, at cap)")
    show("reduce MIN",                       1200,  "sell",  100)
    show("reduce MAX_TRADE",                 1200,  "sell",  400)
    show("add -> REJECT (H=0)",              1200,  "buy",   100)
    show("short: reduce",                    -1200, "buy",   400)
    show("short: add -> REJECT",             -1200, "sell",  100)

    section("2x MAX_POS (E=2400, serious breach)")
    show("reduce MIN",                       2400,  "sell",  100)
    show("reduce MAX_TRADE",                 2400,  "sell",  400)
    show("add MIN -> REJECT",                2400,  "buy",   100)
    show("add MAX_TRADE -> REJECT",          2400,  "buy",   400)
    show("short: reduce",                    -2400, "buy",   400)
    show("short: add -> REJECT",             -2400, "sell",  400)

    section("4x MAX_POS (E=4800, extreme breach)")
    show("reduce MIN",                       4800,  "sell",  100)
    show("reduce MAX_TRADE",                 4800,  "sell",  400)
    show("add -> REJECT",                    4800,  "buy",   100)
    show("short: reduce",                    -4800, "buy",   400)
    show("short: add -> REJECT",             -4800, "sell",  400)

    section("Breach: reduce_only clamp")
    show("2x reduce_only huge desired",      2400,  "sell",  9999, reduce_only=True)
    show("4x reduce_only huge desired",      4800,  "sell",  9999, reduce_only=True)
    show("4x short reduce_only",             -4800, "buy",   9999, reduce_only=True)

    section("Breach: no flip possible (N < A)")
    show("2x sell 400 -> pure reduce",       2400,  "sell",  400)
    show("4x sell 400 -> pure reduce",       4800,  "sell",  400)

    # ── sizing summary table ─────────────────────────────────────────────
    print(f"\n{BOLD}{'=' * 64}{RESET}")
    print(f"{BOLD}  Sizing Summary Table{RESET}")
    print(f"{BOLD}{'=' * 64}{RESET}\n")

    headers = f"  {'E':>7s}  {'side':<4s}  {'desired':>7s}  {'ro':>2s}  {'result':<8s}  {'total':>5s}  {'red':>5s}  {'add':>5s}  {'reason'}"
    print(f"{DIM}{headers}{RESET}")
    print(f"  {'-'*80}")

    cases = [
        # (E, side, desired, reduce_only)
        (0,     "buy",  99,   False),
        (0,     "buy",  100,  False),
        (0,     "buy",  400,  False),
        (0,     "buy",  999,  False),
        (500,   "sell", 99,   False),
        (500,   "sell", 100,  False),
        (500,   "sell", 400,  False),
        (99,    "sell", 99,   False),
        (99,    "sell", 50,   False),
        (100,   "sell", 99,   False),
        (100,   "sell", 100,  False),
        (101,   "sell", 100,  False),
        (101,   "sell", 101,  False),
        (850,   "buy",  400,  False),
        (1100,  "buy",  400,  False),
        (1101,  "buy",  400,  False),
        (300,   "sell", 400,  False),
        (301,   "sell", 400,  False),
        (200,   "sell", 300,  False),
        (200,   "sell", 201,  False),
        (60,    "sell", 400,  False),
        (1200,  "sell", 400,  False),
        (2400,  "sell", 400,  False),
        (4800,  "sell", 400,  False),
        (2400,  "buy",  400,  False),
        (-600,  "sell", 400,  False),
        (-1200, "sell", 100,  False),
        (-2400, "sell", 400,  False),
        (200,   "sell", 400,  True),
        (60,    "sell", 200,  True),
        (4800,  "sell", 9999, True),
    ]

    for E, side, desired, ro in cases:
        r = compute_order(E, side, desired, ro)
        status = f"{GREEN}ALLOW{RESET}" if r.allowed else f"{RED}REJECT{RESET}"
        ro_str = "Y" if ro else ""
        t = _fmt_num(r.total) if r.allowed else "-"
        rd = _fmt_num(r.reduce_leg) if r.reduce_leg else "-"
        ad = _fmt_num(r.add_leg) if r.add_leg else "-"
        print(f"  {E:>+7.0f}  {side:<4s}  {desired:>7.0f}  {ro_str:>2s}  "
              f"{status:<17s}  {t:>5s}  {rd:>5s}  {ad:>5s}  {r.reason}")

    print()


# ── interactive mode ─────────────────────────────────────────────────────
def run_interactive():
    print(f"\n{BOLD}Headroom — Interactive Mode{RESET}")
    print(f"  Constants:  MIN={MIN_NOTIONAL}  MAX_TRADE={MAX_TRADE}  MAX_POS={MAX_POSITION}")
    print(f"  Enter: exposure side desired [reduce_only]")
    print(f"  Example: 500 sell 400")
    print(f"  Type 'q' to quit.\n")

    while True:
        try:
            raw = input(f"{YELLOW}>{RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not raw or raw.lower() == "q":
            break

        parts = raw.split()
        if len(parts) < 3:
            print("  usage: exposure side desired [reduce_only]")
            continue

        try:
            exposure = float(parts[0])
            side = parts[1].lower()
            desired = float(parts[2])
            reduce_only = len(parts) > 3 and parts[3].lower() in ("true", "1", "yes")
        except ValueError:
            print("  bad input — numbers for exposure/desired, buy/sell for side")
            continue

        if side not in ("buy", "sell"):
            print("  side must be 'buy' or 'sell'")
            continue

        r = compute_order(exposure, side, desired, reduce_only)
        print(f"  -> {fmt_result(r)}\n")


# ── entry point ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    if "--interactive" in sys.argv or "-i" in sys.argv:
        run_interactive()
    else:
        run_walkthrough()
