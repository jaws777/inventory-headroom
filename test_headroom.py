"""
Pytest suite for headroom position-sizing logic.

Tests numbered 1–22 mirror the spec in headroom_spec.md.
Sections I–N extend coverage: symmetry, boundaries, reduce_only, floats,
and post-trade invariant checks.

Run:  pytest test_headroom.py -v
"""

import pytest
from headroom import (
    compute_order,
    OrderResult,
    MIN_NOTIONAL,
    MAX_TRADE,
    MAX_POSITION,
)


# ── helpers ──────────────────────────────────────────────────────────────────
def assert_allowed(r: OrderResult, total: float, reduce: float = 0, add: float = 0):
    assert r.allowed is True, f"expected ALLOW, got REJECT: {r.reason}"
    assert r.total == pytest.approx(total), f"total {r.total} != {total}"
    assert r.reduce_leg == pytest.approx(reduce), f"reduce {r.reduce_leg} != {reduce}"
    assert r.add_leg == pytest.approx(add), f"add {r.add_leg} != {add}"


def assert_rejected(r: OrderResult, reason_contains: str = ""):
    assert r.allowed is False, f"expected REJECT, got ALLOW: {r}"
    assert r.total == 0
    if reason_contains:
        assert reason_contains in r.reason, f"reason '{r.reason}' missing '{reason_contains}'"


def post_trade_exposure(exposure: float, side: str, r: OrderResult) -> float:
    """Compute signed exposure after an allowed order executes."""
    if not r.allowed:
        return exposure
    sign = 1.0 if side == "buy" else -1.0
    return exposure + sign * r.total


# ═══════════════════════════════════════════════════════════════════════════
# A) Below-min rejection  (constraint #2)
# ═══════════════════════════════════════════════════════════════════════════
class TestBelowMinRejection:
    def test_01_add_from_flat_below_min(self):
        """E=0, buy 99 → REJECT (below MIN)"""
        r = compute_order(0, "buy", 99)
        assert_rejected(r, "below_min")

    def test_02a_add_same_side_long_below_min(self):
        """E=+500, buy 50 → REJECT"""
        r = compute_order(500, "buy", 50)
        assert_rejected(r, "below_min")

    def test_02b_add_same_side_short_below_min(self):
        """E=-500, sell 50 → REJECT"""
        r = compute_order(-500, "sell", 50)
        assert_rejected(r, "below_min")

    def test_03a_reduce_below_min_when_A_ge_MIN(self):
        """E=+500, sell 50 → REJECT (reduce requires ≥MIN when A≥MIN)"""
        r = compute_order(500, "sell", 50)
        assert_rejected(r, "below_min")

    def test_03b_reduce_below_min_short(self):
        """E=-500, buy 50 → REJECT"""
        r = compute_order(-500, "buy", 50)
        assert_rejected(r, "below_min")


# ═══════════════════════════════════════════════════════════════════════════
# B) Reduce-to-zero exception  (constraint #1)
# ═══════════════════════════════════════════════════════════════════════════
class TestReduceToZero:
    def test_04a_flatten_long_when_A_lt_MIN(self):
        """E=+60, sell 60 → ALLOW 60 (exact flatten)"""
        r = compute_order(60, "sell", 60)
        assert_allowed(r, total=60, reduce=60)

    def test_04b_flatten_short_when_A_lt_MIN(self):
        """E=-60, buy 60 → ALLOW 60"""
        r = compute_order(-60, "buy", 60)
        assert_allowed(r, total=60, reduce=60)

    def test_05_partial_reduce_below_min_rejects(self):
        """E=+60, sell 50 → REJECT (not a full flatten)"""
        r = compute_order(60, "sell", 50)
        assert_rejected(r, "partial_reduce_below_min")

    def test_06a_desired_gt_A_reduce_only_clamps(self):
        """E=+60, sell 200, reduce_only → ALLOW 60 (clamp to flatten)"""
        r = compute_order(60, "sell", 200, reduce_only=True)
        assert_allowed(r, total=60, reduce=60)

    def test_06b_desired_gt_A_reduce_only_short(self):
        """E=-60, buy 200, reduce_only → ALLOW 60"""
        r = compute_order(-60, "buy", 200, reduce_only=True)
        assert_allowed(r, total=60, reduce=60)


# ═══════════════════════════════════════════════════════════════════════════
# C) Per-order max trade size
# ═══════════════════════════════════════════════════════════════════════════
class TestMaxTradeClip:
    def test_07_clip_add_to_max_trade(self):
        """E=0, buy 1000 → ALLOW 400"""
        r = compute_order(0, "buy", 1000)
        assert_allowed(r, total=400, add=400)

    def test_08_clip_reduce_to_max_trade(self):
        """E=+800, sell 900 → ALLOW 400 (clipped to MAX_TRADE, pure reduce)"""
        r = compute_order(800, "sell", 900)
        assert_allowed(r, total=400, reduce=400)


# ═══════════════════════════════════════════════════════════════════════════
# D) Position cap trimming + min requirement  (constraint #3)
# ═══════════════════════════════════════════════════════════════════════════
class TestHeadroomTrimming:
    def test_09_headroom_ge_max_trade(self):
        """E=+700 (H=500), buy 400 → ALLOW 400"""
        r = compute_order(700, "buy", 400)
        assert_allowed(r, total=400, add=400)

    def test_10_headroom_between_min_and_max_trade(self):
        """E=+850 (H=350), buy 400 → ALLOW 350"""
        r = compute_order(850, "buy", 400)
        assert_allowed(r, total=350, add=350)

    def test_11_headroom_exactly_min(self):
        """E=+1100 (H=100), buy 400 → ALLOW 100"""
        r = compute_order(1100, "buy", 400)
        assert_allowed(r, total=100, add=100)

    def test_12a_headroom_below_min_long(self):
        """E=+1150 (H=50), buy 400 → REJECT"""
        r = compute_order(1150, "buy", 400)
        assert_rejected(r, "insufficient_headroom")

    def test_12b_headroom_below_min_short(self):
        """E=-1150 (H=50), sell 400 → REJECT"""
        r = compute_order(-1150, "sell", 400)
        assert_rejected(r, "insufficient_headroom")


# ═══════════════════════════════════════════════════════════════════════════
# E) Reduce near/at cap still allowed
# ═══════════════════════════════════════════════════════════════════════════
class TestReduceAtCap:
    def test_13_at_cap_reduce_allowed(self):
        """E=+1200 (H=0), sell 400 → ALLOW 400"""
        r = compute_order(1200, "sell", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_14_at_cap_add_rejected(self):
        """E=+1200, buy 100 → REJECT"""
        r = compute_order(1200, "buy", 100)
        assert_rejected(r, "insufficient_headroom")

    def test_15a_over_cap_reduce_allowed(self):
        """E=+1250, sell 400 → ALLOW 400"""
        r = compute_order(1250, "sell", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_15b_over_cap_add_rejected(self):
        """E=+1250, buy 400 → REJECT"""
        r = compute_order(1250, "buy", 400)
        assert_rejected(r, "insufficient_headroom")


# ═══════════════════════════════════════════════════════════════════════════
# F) Flip behavior  (split legs)
# ═══════════════════════════════════════════════════════════════════════════
class TestFlipBehavior:
    def test_16_flip_add_leg_ge_min(self):
        """E=+300, sell 400 → reduce 300 + add 100"""
        r = compute_order(300, "sell", 400)
        assert_allowed(r, total=400, reduce=300, add=100)

    def test_17_flip_add_leg_lt_min_rejects(self):
        """E=+350, sell 400 → REJECT (add leg = 50 < MIN)"""
        r = compute_order(350, "sell", 400)
        assert_rejected(r, "flip_add_below_min")

    def test_18_flip_from_tiny_position(self):
        """E=+60, sell 400 → reduce 60 + add 340"""
        r = compute_order(60, "sell", 400)
        assert_allowed(r, total=400, reduce=60, add=340)

    def test_19_would_flip_but_capped_to_pure_reduce(self):
        """E=+1100, sell 400 → just reduce 400 (N ≤ A after MAX_TRADE cap)"""
        r = compute_order(1100, "sell", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_20_flip_from_short(self):
        """E=-300, buy 400 → reduce 300 + add 100 long"""
        r = compute_order(-300, "buy", 400)
        assert_allowed(r, total=400, reduce=300, add=100)


# ═══════════════════════════════════════════════════════════════════════════
# G) Short-side floor applies  (symmetric)
# ═══════════════════════════════════════════════════════════════════════════
class TestShortSideFloor:
    def test_21_short_add_trimmed_to_headroom(self):
        """E=-900, sell 400 → ALLOW 300 (H=300, trimmed)"""
        r = compute_order(-900, "sell", 400)
        assert_allowed(r, total=300, add=300)

    def test_22_short_add_headroom_below_min(self):
        """E=-1150, sell 400 → REJECT (H=50 < MIN)"""
        r = compute_order(-1150, "sell", 400)
        assert_rejected(r, "insufficient_headroom")


# ═══════════════════════════════════════════════════════════════════════════
# H) Edge cases and extra coverage
# ═══════════════════════════════════════════════════════════════════════════
class TestEdgeCases:
    def test_invalid_desired_zero(self):
        r = compute_order(0, "buy", 0)
        assert_rejected(r, "invalid_desired")

    def test_invalid_desired_negative(self):
        r = compute_order(0, "sell", -100)
        assert_rejected(r, "invalid_desired")

    def test_add_exactly_min(self):
        """E=0, buy MIN → ALLOW MIN"""
        r = compute_order(0, "buy", MIN_NOTIONAL)
        assert_allowed(r, total=100, add=100)

    def test_add_exactly_max_trade(self):
        """E=0, buy MAX_TRADE → ALLOW MAX_TRADE"""
        r = compute_order(0, "buy", MAX_TRADE)
        assert_allowed(r, total=400, add=400)

    def test_reduce_exactly_min(self):
        """E=+500, sell MIN → ALLOW MIN"""
        r = compute_order(500, "sell", MIN_NOTIONAL)
        assert_allowed(r, total=100, reduce=100)

    def test_reduce_to_zero_exactly_A(self):
        """E=+80, sell 80 → ALLOW 80 (reduce-to-zero exception)"""
        r = compute_order(80, "sell", 80)
        assert_allowed(r, total=80, reduce=80)

    def test_reduce_only_prevents_flip(self):
        """E=+200, sell 400, reduce_only → ALLOW 200 (clamp to A, no flip)"""
        r = compute_order(200, "sell", 400, reduce_only=True)
        assert_allowed(r, total=200, reduce=200)

    def test_constants_are_sensible(self):
        assert MIN_NOTIONAL > 0
        assert MAX_TRADE >= MIN_NOTIONAL
        assert MAX_POSITION >= MAX_TRADE


# ═══════════════════════════════════════════════════════════════════════════
# I) Boundary traps — reduce vs flip classification edge
# ═══════════════════════════════════════════════════════════════════════════
class TestReduceFlipBoundary:
    def test_N_eq_A_is_reduce_not_flip(self):
        """E=+200, sell 200 → pure reduce 200 (N == A, strict > needed for flip)"""
        r = compute_order(200, "sell", 200)
        assert_allowed(r, total=200, reduce=200)
        assert r.reason == "ok"

    def test_N_eq_A_short_side(self):
        """E=-200, buy 200 → pure reduce 200"""
        r = compute_order(-200, "buy", 200)
        assert_allowed(r, total=200, reduce=200)

    def test_tiny_overshoot_causes_flip_reject(self):
        """E=+60, sell 61 → flip with add=1 < MIN → REJECT.
        Closing a 60 position with 61 gets blocked — use exact 60 instead."""
        r = compute_order(60, "sell", 61)
        assert_rejected(r, "flip_add_below_min")

    def test_tiny_overshoot_short_side(self):
        """E=-60, buy 61 → flip with add=1 < MIN → REJECT"""
        r = compute_order(-60, "buy", 61)
        assert_rejected(r, "flip_add_below_min")

    def test_flip_add_leg_one_below_min(self):
        """E=+301, sell 400 → add=99 → REJECT (one tick below #16 which allows)"""
        r = compute_order(301, "sell", 400)
        assert_rejected(r, "flip_add_below_min")

    def test_flip_add_leg_exactly_min(self):
        """E=+300, sell 400 → add=100 == MIN → ALLOW (boundary of flip acceptance)"""
        r = compute_order(300, "sell", 400)
        assert_allowed(r, total=400, reduce=300, add=100)

    def test_flip_add_leg_one_above_min(self):
        """E=+299, sell 400 → add=101 → ALLOW"""
        r = compute_order(299, "sell", 400)
        assert_allowed(r, total=400, reduce=299, add=101)

    def test_reduce_to_exactly_zero_A_ge_MIN(self):
        """E=+400, sell 400 → N=400=A, not a flip, pure reduce → ALLOW 400"""
        r = compute_order(400, "sell", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_reduce_to_exactly_zero_short_A_ge_MIN(self):
        """E=-400, buy 400 → pure reduce → ALLOW 400"""
        r = compute_order(-400, "buy", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_reduce_A_exactly_MIN(self):
        """E=+100, sell 100 → N=A=MIN, pure reduce → ALLOW 100"""
        r = compute_order(100, "sell", 100)
        assert_allowed(r, total=100, reduce=100)


# ═══════════════════════════════════════════════════════════════════════════
# J) Short-side symmetry — mirrors of long-only tests
# ═══════════════════════════════════════════════════════════════════════════
class TestShortSideSymmetry:
    # ── mirrors of D) headroom trimming ──
    def test_09s_short_headroom_ge_max_trade(self):
        """E=-700 (H=500), sell 400 → ALLOW 400"""
        r = compute_order(-700, "sell", 400)
        assert_allowed(r, total=400, add=400)

    def test_10s_short_headroom_between_min_and_max_trade(self):
        """E=-850 (H=350), sell 400 → ALLOW 350"""
        r = compute_order(-850, "sell", 400)
        assert_allowed(r, total=350, add=350)

    def test_11s_short_headroom_exactly_min(self):
        """E=-1100 (H=100), sell 400 → ALLOW 100"""
        r = compute_order(-1100, "sell", 400)
        assert_allowed(r, total=100, add=100)

    # ── mirrors of E) reduce at/over cap ──
    def test_13s_short_at_cap_reduce(self):
        """E=-1200 (H=0), buy 400 → ALLOW 400"""
        r = compute_order(-1200, "buy", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_14s_short_at_cap_add_rejected(self):
        """E=-1200, sell 100 → REJECT"""
        r = compute_order(-1200, "sell", 100)
        assert_rejected(r, "insufficient_headroom")

    def test_15s_short_over_cap_reduce(self):
        """E=-1250, buy 400 → ALLOW 400"""
        r = compute_order(-1250, "buy", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_15s_short_over_cap_add_rejected(self):
        """E=-1250, sell 400 → REJECT"""
        r = compute_order(-1250, "sell", 400)
        assert_rejected(r, "insufficient_headroom")

    # ── mirrors of F) flip behavior ──
    def test_17s_short_flip_add_lt_min(self):
        """E=-350, buy 400 → add=50 < MIN → REJECT (mirror of #17)"""
        r = compute_order(-350, "buy", 400)
        assert_rejected(r, "flip_add_below_min")

    def test_18s_short_flip_from_tiny(self):
        """E=-60, buy 400 → reduce 60 + add 340 (mirror of #18)"""
        r = compute_order(-60, "buy", 400)
        assert_allowed(r, total=400, reduce=60, add=340)

    def test_19s_short_would_flip_capped_to_reduce(self):
        """E=-1100, buy 400 → just reduce 400 (mirror of #19)"""
        r = compute_order(-1100, "buy", 400)
        assert_allowed(r, total=400, reduce=400)

    # ── mirrors of C) max trade clip ──
    def test_07s_short_clip_add_to_max_trade(self):
        """E=0, sell 1000 → ALLOW 400 (short add from flat)"""
        r = compute_order(0, "sell", 1000)
        assert_allowed(r, total=400, add=400)

    def test_08s_short_clip_reduce_to_max_trade(self):
        """E=-800, buy 900 → ALLOW 400"""
        r = compute_order(-800, "buy", 900)
        assert_allowed(r, total=400, reduce=400)


# ═══════════════════════════════════════════════════════════════════════════
# K) Flat-position scenarios
# ═══════════════════════════════════════════════════════════════════════════
class TestFlatPosition:
    def test_flat_buy_min(self):
        """E=0, buy 100 → ALLOW 100"""
        r = compute_order(0, "buy", 100)
        assert_allowed(r, total=100, add=100)

    def test_flat_sell_min(self):
        """E=0, sell 100 → ALLOW 100 (opens short)"""
        r = compute_order(0, "sell", 100)
        assert_allowed(r, total=100, add=100)

    def test_flat_buy_below_min(self):
        """E=0, buy 99 → REJECT"""
        r = compute_order(0, "buy", 99)
        assert_rejected(r, "below_min")

    def test_flat_sell_below_min(self):
        """E=0, sell 99 → REJECT"""
        r = compute_order(0, "sell", 99)
        assert_rejected(r, "below_min")

    def test_flat_buy_over_max_trade(self):
        """E=0, buy 500 → clipped to 400"""
        r = compute_order(0, "buy", 500)
        assert_allowed(r, total=400, add=400)

    def test_flat_sell_over_max_trade(self):
        """E=0, sell 500 → clipped to 400"""
        r = compute_order(0, "sell", 500)
        assert_allowed(r, total=400, add=400)


# ═══════════════════════════════════════════════════════════════════════════
# L) reduce_only flag — exhaustive coverage
# ═══════════════════════════════════════════════════════════════════════════
class TestReduceOnlyFlag:
    def test_reduce_only_on_add_direction_is_irrelevant(self):
        """E=+500, buy 400, reduce_only=True → still an ADD, flag ignored"""
        r = compute_order(500, "buy", 400, reduce_only=True)
        assert_allowed(r, total=400, add=400)

    def test_reduce_only_on_add_short_side(self):
        """E=-500, sell 400, reduce_only=True → still an ADD, flag ignored"""
        r = compute_order(-500, "sell", 400, reduce_only=True)
        assert_allowed(r, total=400, add=400)

    def test_reduce_only_clamps_to_A_ge_MIN(self):
        """E=+500, sell 600, reduce_only → clamp to 400 (MAX_TRADE), then min(400,500)=400"""
        r = compute_order(500, "sell", 600, reduce_only=True)
        assert_allowed(r, total=400, reduce=400)

    def test_reduce_only_clamps_to_A_when_A_lt_max_trade(self):
        """E=+200, sell 300, reduce_only → N=300, clamp to A=200"""
        r = compute_order(200, "sell", 300, reduce_only=True)
        assert_allowed(r, total=200, reduce=200)

    def test_reduce_only_short_clamps_to_A(self):
        """E=-200, buy 300, reduce_only → clamp to 200"""
        r = compute_order(-200, "buy", 300, reduce_only=True)
        assert_allowed(r, total=200, reduce=200)

    def test_reduce_only_below_min_still_rejects(self):
        """E=+500, sell 50, reduce_only → REJECT (below MIN, A>=MIN)"""
        r = compute_order(500, "sell", 50, reduce_only=True)
        assert_rejected(r, "below_min")

    def test_reduce_only_at_flat_is_add(self):
        """E=0, sell 200, reduce_only → not reducing at flat → still ADD → ALLOW"""
        r = compute_order(0, "sell", 200, reduce_only=True)
        assert_allowed(r, total=200, add=200)

    def test_reduce_only_tiny_pos_desired_lt_A(self):
        """E=+60, sell 50, reduce_only → partial reduce below MIN, A<MIN → REJECT"""
        r = compute_order(60, "sell", 50, reduce_only=True)
        assert_rejected(r, "partial_reduce_below_min")

    def test_reduce_only_tiny_pos_exact_flatten(self):
        """E=+60, sell 60, reduce_only → flatten allowed"""
        r = compute_order(60, "sell", 60, reduce_only=True)
        assert_allowed(r, total=60, reduce=60)


# ═══════════════════════════════════════════════════════════════════════════
# M) Flip interaction with MAX_TRADE clip
# ═══════════════════════════════════════════════════════════════════════════
class TestFlipMaxTradeInteraction:
    def test_flip_desired_much_larger_than_max_trade(self):
        """E=+100, sell 1000 → N=400, reduce=100, add=300 → ALLOW"""
        r = compute_order(100, "sell", 1000)
        assert_allowed(r, total=400, reduce=100, add=300)

    def test_flip_desired_much_larger_short(self):
        """E=-100, buy 1000 → N=400, reduce=100, add=300"""
        r = compute_order(-100, "buy", 1000)
        assert_allowed(r, total=400, reduce=100, add=300)

    def test_flip_max_trade_kills_flip(self):
        """E=+500, sell 800 → N=400 < A=500 → pure reduce 400, no flip"""
        r = compute_order(500, "sell", 800)
        assert_allowed(r, total=400, reduce=400)

    def test_flip_max_trade_kills_flip_short(self):
        """E=-500, buy 800 → N=400 < A=500 → pure reduce 400"""
        r = compute_order(-500, "buy", 800)
        assert_allowed(r, total=400, reduce=400)

    def test_flip_desired_just_over_A_plus_min(self):
        """E=+100, sell 201 → N=201, reduce=100, add=101 ≥ MIN → ALLOW"""
        r = compute_order(100, "sell", 201)
        assert_allowed(r, total=201, reduce=100, add=101)

    def test_flip_desired_exactly_A_plus_min(self):
        """E=+100, sell 200 → N=200, reduce=100, add=100 == MIN → ALLOW"""
        r = compute_order(100, "sell", 200)
        assert_allowed(r, total=200, reduce=100, add=100)

    def test_flip_desired_just_under_A_plus_min(self):
        """E=+100, sell 199 → N=199, reduce=100, add=99 < MIN → REJECT"""
        r = compute_order(100, "sell", 199)
        assert_rejected(r, "flip_add_below_min")


# ═══════════════════════════════════════════════════════════════════════════
# N) Floating-point edge cases
# ═══════════════════════════════════════════════════════════════════════════
class TestFloatingPoint:
    def test_exposure_just_below_min_boundary(self):
        """E=+99.99, sell 99.99 → reduce-to-zero exception (A<MIN)"""
        r = compute_order(99.99, "sell", 99.99)
        assert_allowed(r, total=99.99, reduce=99.99)
        assert r.reason == "reduce_to_zero"

    def test_exposure_exactly_min(self):
        """E=+100, sell 100 → N=A=100=MIN, pure reduce (A>=MIN path) → ALLOW"""
        r = compute_order(100, "sell", 100)
        assert_allowed(r, total=100, reduce=100)
        assert r.reason == "ok"

    def test_exposure_just_above_min(self):
        """E=+100.01, sell 100.01 → pure reduce (A>=MIN) → ALLOW"""
        r = compute_order(100.01, "sell", 100.01)
        assert_allowed(r, total=100.01, reduce=100.01)

    def test_headroom_at_float_min_boundary(self):
        """E=+1100.01, H=99.99 < MIN → REJECT add"""
        r = compute_order(1100.01, "buy", 400)
        assert_rejected(r, "insufficient_headroom")

    def test_fractional_add(self):
        """E=0, buy 150.50 → ALLOW 150.50"""
        r = compute_order(0, "buy", 150.50)
        assert_allowed(r, total=150.50, add=150.50)

    def test_fractional_flip(self):
        """E=+200.50, sell 400 → reduce=200.50, add=199.50 ≥ MIN → ALLOW"""
        r = compute_order(200.50, "sell", 400)
        assert_allowed(r, total=400, reduce=200.50, add=199.50)

    def test_fractional_flip_add_just_below_min(self):
        """E=+300.50, sell 400 → add=99.50 < MIN → REJECT"""
        r = compute_order(300.50, "sell", 400)
        assert_rejected(r, "flip_add_below_min")


# ═══════════════════════════════════════════════════════════════════════════
# O) Post-trade invariant checks
#    For every ALLOW, verify the resulting exposure satisfies constraints.
# ═══════════════════════════════════════════════════════════════════════════
class TestPostTradeInvariants:
    """Verify that allowed orders never violate MAX_POSITION."""

    CASES = [
        # (exposure, side, desired, reduce_only)
        (0, "buy", 400, False),
        (0, "sell", 400, False),
        (700, "buy", 400, False),
        (850, "buy", 400, False),
        (1100, "buy", 400, False),
        (1200, "sell", 400, False),
        (1250, "sell", 400, False),
        (-700, "sell", 400, False),
        (-850, "sell", 400, False),
        (-1100, "sell", 400, False),
        (-1200, "buy", 400, False),
        (-1250, "buy", 400, False),
        (300, "sell", 400, False),     # flip
        (-300, "buy", 400, False),     # flip
        (60, "sell", 400, False),      # flip from tiny
        (-60, "buy", 400, False),      # flip from tiny
        (200, "sell", 400, True),      # reduce_only
        (-200, "buy", 400, True),      # reduce_only
        (60, "sell", 60, False),       # reduce-to-zero
        (-60, "buy", 60, False),       # reduce-to-zero
        (500, "sell", 100, False),     # small reduce
        (-500, "buy", 100, False),     # small reduce
        (100, "sell", 200, False),     # flip
        (-900, "sell", 400, False),    # short add trimmed
    ]

    @pytest.mark.parametrize("exposure,side,desired,reduce_only", CASES)
    def test_post_trade_within_max_position(self, exposure, side, desired, reduce_only):
        r = compute_order(exposure, side, desired, reduce_only)
        if not r.allowed:
            return
        new_exposure = post_trade_exposure(exposure, side, r)
        assert abs(new_exposure) <= MAX_POSITION + 1e-9, (
            f"post-trade |{new_exposure}| > MAX_POS={MAX_POSITION}: "
            f"E={exposure}, {side} {r.total}"
        )

    @pytest.mark.parametrize("exposure,side,desired,reduce_only", CASES)
    def test_allowed_total_ge_min_or_reduce_to_zero(self, exposure, side, desired, reduce_only):
        """Every allowed order has total >= MIN, unless it's a reduce-to-zero exception."""
        r = compute_order(exposure, side, desired, reduce_only)
        if not r.allowed:
            return
        if r.reason == "reduce_to_zero":
            assert r.total == pytest.approx(abs(exposure))
        else:
            assert r.total >= MIN_NOTIONAL - 1e-9, (
                f"allowed total {r.total} < MIN={MIN_NOTIONAL}"
            )

    @pytest.mark.parametrize("exposure,side,desired,reduce_only", CASES)
    def test_allowed_total_le_max_trade(self, exposure, side, desired, reduce_only):
        """Every allowed order has total <= MAX_TRADE."""
        r = compute_order(exposure, side, desired, reduce_only)
        if not r.allowed:
            return
        assert r.total <= MAX_TRADE + 1e-9, (
            f"allowed total {r.total} > MAX_TRADE={MAX_TRADE}"
        )

    @pytest.mark.parametrize("exposure,side,desired,reduce_only", CASES)
    def test_legs_sum_to_total(self, exposure, side, desired, reduce_only):
        """reduce_leg + add_leg == total for every result."""
        r = compute_order(exposure, side, desired, reduce_only)
        assert r.reduce_leg + r.add_leg == pytest.approx(r.total), (
            f"legs {r.reduce_leg}+{r.add_leg} != total {r.total}"
        )

    @pytest.mark.parametrize("exposure,side,desired,reduce_only", CASES)
    def test_reduce_leg_le_abs_exposure(self, exposure, side, desired, reduce_only):
        """reduce_leg never exceeds current position size."""
        r = compute_order(exposure, side, desired, reduce_only)
        if not r.allowed:
            return
        assert r.reduce_leg <= abs(exposure) + 1e-9, (
            f"reduce_leg {r.reduce_leg} > |E|={abs(exposure)}"
        )


# ═══════════════════════════════════════════════════════════════════════════
# P) Dead-zone parametric sweep
#    E in [301..399] long, sell MAX_TRADE → all must REJECT (add leg < MIN)
# ═══════════════════════════════════════════════════════════════════════════
class TestFlipDeadZone:
    @pytest.mark.parametrize("exposure", range(301, 400))
    def test_long_flip_dead_zone(self, exposure):
        """E=+{exposure}, sell 400 → add leg = 400-{exposure} < 100 → REJECT"""
        r = compute_order(exposure, "sell", 400)
        assert_rejected(r, "flip_add_below_min")

    @pytest.mark.parametrize("exposure", range(-399, -300))
    def test_short_flip_dead_zone(self, exposure):
        """E={exposure}, buy 400 → add leg < 100 → REJECT"""
        r = compute_order(exposure, "buy", 400)
        assert_rejected(r, "flip_add_below_min")


# ═══════════════════════════════════════════════════════════════════════════
# Q) MIN boundary: ADD orders — desired at 99 / 100 / 101
#    Both sides, various positions.  Verify exact size returned.
# ═══════════════════════════════════════════════════════════════════════════
class TestMinBoundaryAdd:
    """MIN is the hard floor for every ADD order.  99 rejects, 100 is the
    smallest permitted, 101 passes comfortably."""

    # ── from flat ──
    @pytest.mark.parametrize("side", ["buy", "sell"])
    def test_flat_desired_99(self, side):
        r = compute_order(0, side, 99)
        assert_rejected(r, "below_min")

    @pytest.mark.parametrize("side", ["buy", "sell"])
    def test_flat_desired_100(self, side):
        r = compute_order(0, side, 100)
        assert_allowed(r, total=100, add=100)

    @pytest.mark.parametrize("side", ["buy", "sell"])
    def test_flat_desired_101(self, side):
        r = compute_order(0, side, 101)
        assert_allowed(r, total=101, add=101)

    # ── adding to existing long ──
    @pytest.mark.parametrize("desired,expect_total", [(99, None), (100, 100), (101, 101)])
    def test_add_long_at_min_boundary(self, desired, expect_total):
        """E=+500 (plenty of headroom), buy {desired}"""
        r = compute_order(500, "buy", desired)
        if expect_total is None:
            assert_rejected(r, "below_min")
        else:
            assert_allowed(r, total=expect_total, add=expect_total)

    # ── adding to existing short ──
    @pytest.mark.parametrize("desired,expect_total", [(99, None), (100, 100), (101, 101)])
    def test_add_short_at_min_boundary(self, desired, expect_total):
        """E=-500, sell {desired}"""
        r = compute_order(-500, "sell", desired)
        if expect_total is None:
            assert_rejected(r, "below_min")
        else:
            assert_allowed(r, total=expect_total, add=expect_total)

    # ── float sub-dollar boundary ──
    @pytest.mark.parametrize("desired,allowed", [
        (99.99, False), (100.0, True), (100.01, True),
    ])
    def test_float_min_boundary_add(self, desired, allowed):
        r = compute_order(0, "buy", desired)
        if allowed:
            assert_allowed(r, total=desired, add=desired)
        else:
            assert_rejected(r, "below_min")


# ═══════════════════════════════════════════════════════════════════════════
# R) MIN boundary: REDUCE orders — desired at 99 / 100 / 101
#    Position A at 99 / 100 / 101 (each changes which code path fires).
# ═══════════════════════════════════════════════════════════════════════════
class TestMinBoundaryReduce:
    """When A >= MIN the normal reduce path applies (desired must be >= MIN).
    When A < MIN the reduce-to-zero exception applies (only exact flatten).
    A == MIN is the boundary between the two code paths."""

    # ── A = 99 (< MIN) — reduce-to-zero exception territory ──
    def test_A99_desired_99_flatten(self):
        """A<MIN, desired==A → flatten allowed"""
        r = compute_order(99, "sell", 99)
        assert_allowed(r, total=99, reduce=99)
        assert r.reason == "reduce_to_zero"

    def test_A99_desired_50_partial_reject(self):
        """A<MIN, desired<A → partial reduce forbidden"""
        r = compute_order(99, "sell", 50)
        assert_rejected(r, "partial_reduce_below_min")

    def test_A99_desired_98_partial_reject(self):
        """A<MIN, desired one below A → still partial, rejected"""
        r = compute_order(99, "sell", 98)
        assert_rejected(r, "partial_reduce_below_min")

    def test_A99_desired_100_flip(self):
        """A<MIN, desired>A → becomes a flip, add=1 < MIN → REJECT"""
        r = compute_order(99, "sell", 100)
        assert_rejected(r, "flip_add_below_min")

    def test_A99_desired_199_flip_at_min(self):
        """A=99, desired=199 → flip, reduce=99, add=100 == MIN → ALLOW"""
        r = compute_order(99, "sell", 199)
        assert_allowed(r, total=199, reduce=99, add=100)

    def test_A99_desired_99_short(self):
        """Short mirror: E=-99, buy 99 → flatten"""
        r = compute_order(-99, "buy", 99)
        assert_allowed(r, total=99, reduce=99)
        assert r.reason == "reduce_to_zero"

    # ── A = 100 (== MIN) — normal reduce path, boundary ──
    def test_A100_desired_99_reject(self):
        """A==MIN, desired=99 < MIN → REJECT (normal reduce, not exception)"""
        r = compute_order(100, "sell", 99)
        assert_rejected(r, "below_min")

    def test_A100_desired_100_flatten(self):
        """A==MIN, desired=A=MIN → reduce to zero via normal path"""
        r = compute_order(100, "sell", 100)
        assert_allowed(r, total=100, reduce=100)
        assert r.reason == "ok"  # normal path, not reduce_to_zero

    def test_A100_desired_101_flip(self):
        """A=100, desired=101 → flip, add=1 < MIN → REJECT"""
        r = compute_order(100, "sell", 101)
        assert_rejected(r, "flip_add_below_min")

    def test_A100_desired_200_flip_at_min(self):
        """A=100, desired=200 → flip, reduce=100, add=100 == MIN → ALLOW"""
        r = compute_order(100, "sell", 200)
        assert_allowed(r, total=200, reduce=100, add=100)

    def test_A100_desired_100_short(self):
        """Short mirror: E=-100, buy 100"""
        r = compute_order(-100, "buy", 100)
        assert_allowed(r, total=100, reduce=100)
        assert r.reason == "ok"

    # ── A = 101 (> MIN) — normal reduce path, comfortably ──
    def test_A101_desired_99_reject(self):
        """A=101, desired=99 < MIN → REJECT"""
        r = compute_order(101, "sell", 99)
        assert_rejected(r, "below_min")

    def test_A101_desired_100_allow(self):
        """A=101, desired=100 == MIN → ALLOW 100 (partial reduce OK)"""
        r = compute_order(101, "sell", 100)
        assert_allowed(r, total=100, reduce=100)

    def test_A101_desired_101_flatten(self):
        """A=101, desired=101 == A → reduce to zero"""
        r = compute_order(101, "sell", 101)
        assert_allowed(r, total=101, reduce=101)

    def test_A101_desired_102_flip(self):
        """A=101, desired=102 → flip, add=1 < MIN → REJECT"""
        r = compute_order(101, "sell", 102)
        assert_rejected(r, "flip_add_below_min")

    def test_A101_desired_201_flip_at_min(self):
        """A=101, desired=201 → flip, reduce=101, add=100==MIN → ALLOW"""
        r = compute_order(101, "sell", 201)
        assert_allowed(r, total=201, reduce=101, add=100)

    def test_A101_desired_101_short(self):
        """Short mirror: E=-101, buy 101"""
        r = compute_order(-101, "buy", 101)
        assert_allowed(r, total=101, reduce=101)

    # ── A at float sub-boundaries ──
    def test_A99_99_flatten(self):
        """A=99.99, desired=99.99 → reduce-to-zero (A < MIN)"""
        r = compute_order(99.99, "sell", 99.99)
        assert_allowed(r, total=99.99, reduce=99.99)
        assert r.reason == "reduce_to_zero"

    def test_A100_01_desired_99_reject(self):
        """A=100.01 (>=MIN), desired=99 → REJECT (normal reduce path)"""
        r = compute_order(100.01, "sell", 99)
        assert_rejected(r, "below_min")

    def test_A100_01_desired_100_allow(self):
        """A=100.01 (>=MIN), desired=100 → ALLOW 100"""
        r = compute_order(100.01, "sell", 100)
        assert_allowed(r, total=100, reduce=100)


# ═══════════════════════════════════════════════════════════════════════════
# S) MIN boundary: headroom trimming — H at 99 / 100 / 101
#    Tests that add_cap < MIN rejects and add_cap >= MIN sizes correctly.
# ═══════════════════════════════════════════════════════════════════════════
class TestMinBoundaryHeadroom:
    """When headroom H is trimmed to the cap, the result must still be >= MIN.
    H=99 rejects, H=100 trims to exactly MIN, H=101 trims to 101."""

    # ── long side ──
    def test_H99_long_reject(self):
        """E=+1101 (H=99), buy 400 → REJECT"""
        r = compute_order(1101, "buy", 400)
        assert_rejected(r, "insufficient_headroom")

    def test_H100_long_size_100(self):
        """E=+1100 (H=100), buy 400 → ALLOW 100"""
        r = compute_order(1100, "buy", 400)
        assert_allowed(r, total=100, add=100)

    def test_H100_long_desired_100(self):
        """E=+1100 (H=100), buy 100 → ALLOW 100 (desired fits exactly)"""
        r = compute_order(1100, "buy", 100)
        assert_allowed(r, total=100, add=100)

    def test_H100_long_desired_99(self):
        """E=+1100, buy 99 → REJECT (desired < MIN, regardless of headroom)"""
        r = compute_order(1100, "buy", 99)
        assert_rejected(r, "below_min")

    def test_H101_long_size_101(self):
        """E=+1099 (H=101), buy 400 → ALLOW 101"""
        r = compute_order(1099, "buy", 400)
        assert_allowed(r, total=101, add=101)

    def test_H101_long_desired_101(self):
        """E=+1099 (H=101), buy 101 → ALLOW 101"""
        r = compute_order(1099, "buy", 101)
        assert_allowed(r, total=101, add=101)

    def test_H101_long_desired_100(self):
        """E=+1099 (H=101), buy 100 → ALLOW 100 (desired < H, not trimmed)"""
        r = compute_order(1099, "buy", 100)
        assert_allowed(r, total=100, add=100)

    # ── short side ──
    def test_H99_short_reject(self):
        """E=-1101 (H=99), sell 400 → REJECT"""
        r = compute_order(-1101, "sell", 400)
        assert_rejected(r, "insufficient_headroom")

    def test_H100_short_size_100(self):
        """E=-1100 (H=100), sell 400 → ALLOW 100"""
        r = compute_order(-1100, "sell", 400)
        assert_allowed(r, total=100, add=100)

    def test_H101_short_size_101(self):
        """E=-1099 (H=101), sell 400 → ALLOW 101"""
        r = compute_order(-1099, "sell", 400)
        assert_allowed(r, total=101, add=101)

    # ── float sub-boundaries ──
    def test_H99_99_reject(self):
        """E=+1100.01 (H=99.99), buy 400 → REJECT"""
        r = compute_order(1100.01, "buy", 400)
        assert_rejected(r, "insufficient_headroom")

    def test_H100_01_allow(self):
        """E=+1099.99 (H=100.01), buy 400 → ALLOW 100.01"""
        r = compute_order(1099.99, "buy", 400)
        assert_allowed(r, total=100.01, add=100.01)

    # ── desired smaller than H — no trimming needed ──
    def test_H200_desired_150(self):
        """E=+1000 (H=200), buy 150 → ALLOW 150 (no trim, desired < H)"""
        r = compute_order(1000, "buy", 150)
        assert_allowed(r, total=150, add=150)

    def test_H200_desired_200(self):
        """E=+1000 (H=200), buy 200 → ALLOW 200 (exact fit)"""
        r = compute_order(1000, "buy", 200)
        assert_allowed(r, total=200, add=200)

    def test_H200_desired_201(self):
        """E=+1000 (H=200), buy 201 → ALLOW 200 (trimmed to H)"""
        r = compute_order(1000, "buy", 201)
        assert_allowed(r, total=200, add=200)


# ═══════════════════════════════════════════════════════════════════════════
# T) MIN boundary: flip add legs — add leg at 99 / 100 / 101
#    Lock down the exact position values that transition REJECT ↔ ALLOW.
# ═══════════════════════════════════════════════════════════════════════════
class TestMinBoundaryFlipLeg:
    """For a flip (sell from long or buy from short) with desired=MAX_TRADE=400,
    the add leg = 400 - A.  So the transition is at A=300 (add=100=MIN)."""

    # ── long → short flips, desired=400 ──
    def test_long_A299_add101_allow(self):
        """E=+299, sell 400 → reduce=299, add=101 → ALLOW 400"""
        r = compute_order(299, "sell", 400)
        assert_allowed(r, total=400, reduce=299, add=101)

    def test_long_A300_add100_allow(self):
        """E=+300, sell 400 → reduce=300, add=100==MIN → ALLOW 400"""
        r = compute_order(300, "sell", 400)
        assert_allowed(r, total=400, reduce=300, add=100)

    def test_long_A301_add99_reject(self):
        """E=+301, sell 400 → add=99 → REJECT"""
        r = compute_order(301, "sell", 400)
        assert_rejected(r, "flip_add_below_min")

    # ── short → long flips, desired=400 ──
    def test_short_A299_add101_allow(self):
        """E=-299, buy 400 → reduce=299, add=101 → ALLOW"""
        r = compute_order(-299, "buy", 400)
        assert_allowed(r, total=400, reduce=299, add=101)

    def test_short_A300_add100_allow(self):
        """E=-300, buy 400 → reduce=300, add=100 → ALLOW"""
        r = compute_order(-300, "buy", 400)
        assert_allowed(r, total=400, reduce=300, add=100)

    def test_short_A301_add99_reject(self):
        """E=-301, buy 400 → add=99 → REJECT"""
        r = compute_order(-301, "buy", 400)
        assert_rejected(r, "flip_add_below_min")

    # ── smaller desired values: flip threshold = A + MIN ──
    def test_A150_desired_249_add99_reject(self):
        """E=+150, sell 249 → add=99 < MIN → REJECT"""
        r = compute_order(150, "sell", 249)
        assert_rejected(r, "flip_add_below_min")

    def test_A150_desired_250_add100_allow(self):
        """E=+150, sell 250 → reduce=150, add=100==MIN → ALLOW"""
        r = compute_order(150, "sell", 250)
        assert_allowed(r, total=250, reduce=150, add=100)

    def test_A150_desired_251_add101_allow(self):
        """E=+150, sell 251 → reduce=150, add=101 → ALLOW"""
        r = compute_order(150, "sell", 251)
        assert_allowed(r, total=251, reduce=150, add=101)

    # ── tiny position flips: A < MIN ──
    def test_A50_desired_149_add99_reject(self):
        """E=+50, sell 149 → reduce=50, add=99 < MIN → REJECT"""
        r = compute_order(50, "sell", 149)
        assert_rejected(r, "flip_add_below_min")

    def test_A50_desired_150_add100_allow(self):
        """E=+50, sell 150 → reduce=50, add=100==MIN → ALLOW"""
        r = compute_order(50, "sell", 150)
        assert_allowed(r, total=150, reduce=50, add=100)

    # ── overshoot-by-one: desired = A+1 always rejects (add=1 < MIN) ──
    @pytest.mark.parametrize("A", [50, 99, 100, 101, 200, 300])
    def test_overshoot_by_one_rejects(self, A):
        """E=+A, sell A+1 → add=1 → REJECT for any A"""
        r = compute_order(A, "sell", A + 1)
        assert_rejected(r, "flip_add_below_min")

    # ── float boundary on flip leg ──
    def test_A299_5_add100_5_allow(self):
        """E=+299.50, sell 400 → add=100.50 > MIN → ALLOW"""
        r = compute_order(299.50, "sell", 400)
        assert_allowed(r, total=400, reduce=299.50, add=100.50)

    def test_A300_5_add99_5_reject(self):
        """E=+300.50, sell 400 → add=99.50 < MIN → REJECT"""
        r = compute_order(300.50, "sell", 400)
        assert_rejected(r, "flip_add_below_min")


# ═══════════════════════════════════════════════════════════════════════════
# U) Sizing verification — exact sizes for trimmed / clipped orders
#    Every case checks the precise number returned, not just allow/reject.
# ═══════════════════════════════════════════════════════════════════════════
class TestExactSizing:
    """Lock down the exact notional returned after all clipping and trimming."""

    # ── ADD: min(desired, MAX_TRADE, H) ──
    @pytest.mark.parametrize("E,desired,expected_size", [
        (0,    100,  100),    # desired == MIN, no trimming
        (0,    250,  250),    # mid-range
        (0,    400,  400),    # desired == MAX_TRADE
        (0,    999,  400),    # clipped to MAX_TRADE
        (800,  400,  400),    # H=400 == MAX_TRADE, full
        (900,  400,  300),    # H=300 < MAX_TRADE, trimmed
        (1000, 400,  200),    # H=200, trimmed
        (1050, 400,  150),    # H=150, trimmed
        (1050, 120,  120),    # desired < H, no trim needed
        (1100, 400,  100),    # H=100=MIN, trimmed to floor
        (1100, 100,  100),    # desired matches H exactly
    ])
    def test_add_sizing(self, E, desired, expected_size):
        r = compute_order(E, "buy", desired)
        assert_allowed(r, total=expected_size, add=expected_size)

    # ── REDUCE: min(desired, MAX_TRADE, A) ──
    @pytest.mark.parametrize("E,desired,expected_size", [
        (500,  100,  100),    # desired == MIN
        (500,  250,  250),    # mid-range
        (500,  400,  400),    # desired == MAX_TRADE
        (500,  999,  400),    # clipped to MAX_TRADE
        (200,  200,  200),    # desired == A, flatten
        (200,  200,  200),    # desired == A, flatten
        (300,  300,  300),    # flatten exactly
        (1200, 400,  400),    # at cap, reduce full MAX_TRADE
        (1200, 100,  100),    # at cap, reduce MIN
    ])
    def test_reduce_sizing(self, E, desired, expected_size):
        r = compute_order(E, "sell", desired)
        assert_allowed(r, total=expected_size, reduce=expected_size)

    # ── REDUCE-TO-ZERO: always returns A exactly (reduce_only prevents flip) ──
    @pytest.mark.parametrize("A", [1, 10, 50, 60, 80, 99, 99.5, 99.99])
    def test_reduce_to_zero_sizing(self, A):
        """For A < MIN with reduce_only, flatten always returns exactly A"""
        r = compute_order(A, "sell", 999, reduce_only=True)
        assert_allowed(r, total=A, reduce=A)
        assert r.reason == "reduce_to_zero"

    @pytest.mark.parametrize("A", [1, 10, 50, 60, 80, 99, 99.5, 99.99])
    def test_reduce_to_zero_sizing_short(self, A):
        r = compute_order(-A, "buy", 999, reduce_only=True)
        assert_allowed(r, total=A, reduce=A)
        assert r.reason == "reduce_to_zero"

    # ── REDUCE-TO-ZERO: exact desired == A (no reduce_only needed) ──
    @pytest.mark.parametrize("A", [1, 10, 50, 60, 80, 99])
    def test_reduce_to_zero_exact_desired(self, A):
        """For A < MIN with desired==A, flatten without reduce_only flag"""
        r = compute_order(A, "sell", A)
        assert_allowed(r, total=A, reduce=A)
        assert r.reason == "reduce_to_zero"

    # ── FLIP: reduce_leg=A, add_leg=N-A ──
    @pytest.mark.parametrize("E,desired,exp_reduce,exp_add", [
        (100,  200,  100, 100),   # add exactly MIN
        (100,  300,  100, 200),   # add 200
        (100,  400,  100, 300),   # add 300
        (100,  999,  100, 300),   # desired>>MAX, N=400, add=300
        (200,  400,  200, 200),   # symmetric split
        (300,  400,  300, 100),   # add exactly MIN
        (50,   400,  50,  350),   # tiny position flip
        (10,   400,  10,  390),   # very tiny position flip
        (1,    400,  1,   399),   # smallest possible position flip
    ])
    def test_flip_sizing(self, E, desired, exp_reduce, exp_add):
        r = compute_order(E, "sell", desired)
        assert_allowed(r, total=exp_reduce + exp_add, reduce=exp_reduce, add=exp_add)


# ═══════════════════════════════════════════════════════════════════════════
# V) Permitted size ranges — sweep desired for a given position,
#    verify the exact transition point from REJECT to ALLOW.
# ═══════════════════════════════════════════════════════════════════════════
class TestPermittedSizeRanges:
    """For a given position, sweep desired to find where the REJECT/ALLOW
    boundary is and verify the exact allowed size at each point."""

    def test_add_min_is_hard_floor(self):
        """From flat, every desired in [1..99] rejects, [100..400] allows."""
        for d in range(1, 100):
            r = compute_order(0, "buy", d)
            assert not r.allowed, f"desired={d} should reject"
        for d in range(100, 401):
            r = compute_order(0, "buy", d)
            assert r.allowed, f"desired={d} should allow"
            assert r.total == pytest.approx(d)

    def test_add_clipped_above_max_trade(self):
        """From flat, desired > MAX_TRADE always sizes to 400."""
        for d in [401, 500, 800, 1200, 5000]:
            r = compute_order(0, "buy", d)
            assert_allowed(r, total=400, add=400)

    def test_reduce_min_is_hard_floor_A_ge_MIN(self):
        """E=+500: desired [1..99] rejects, [100..400] allows as reduce."""
        for d in range(1, 100):
            r = compute_order(500, "sell", d)
            assert not r.allowed, f"desired={d} should reject"
        for d in range(100, 401):
            r = compute_order(500, "sell", d)
            assert r.allowed, f"desired={d} should allow"
            assert r.total == pytest.approx(d)
            assert r.reduce_leg == pytest.approx(d)

    def test_reduce_only_flatten_when_A_lt_MIN(self):
        """E=+80: only desired >= 80 allows (flatten), everything below rejects."""
        for d in range(1, 80):
            r = compute_order(80, "sell", d)
            assert not r.allowed, f"desired={d} should reject (partial)"
        # desired == A → flatten
        r = compute_order(80, "sell", 80)
        assert_allowed(r, total=80, reduce=80)
        # desired > A → flip, add must be >= MIN
        # desired = 81..179 → flip add = 1..99 → all REJECT
        for d in range(81, 180):
            r = compute_order(80, "sell", d)
            assert not r.allowed, f"desired={d} should reject (flip add < MIN)"
        # desired = 180 → flip add = 100 = MIN → ALLOW
        r = compute_order(80, "sell", 180)
        assert_allowed(r, total=180, reduce=80, add=100)
        # desired = 181..400 → flip add = 101..320 → ALLOW
        for d in range(181, 401):
            r = compute_order(80, "sell", d)
            assert r.allowed, f"desired={d} should allow"
            assert r.reduce_leg == pytest.approx(80)
            assert r.add_leg == pytest.approx(d - 80)

    def test_add_headroom_trimming_sizes(self):
        """E=+1000 (H=200): desired > 200 is trimmed to 200, desired <= 200
        is returned as-is (if >= MIN)."""
        for d in range(100, 201):
            r = compute_order(1000, "buy", d)
            assert_allowed(r, total=d, add=d)
        for d in [201, 250, 300, 400]:
            r = compute_order(1000, "buy", d)
            assert_allowed(r, total=200, add=200)

    def test_flip_transition_sweep(self):
        """E=+200: sell desired from 200 to 400.
        200 = pure reduce (N==A). 201..299 = flip add < MIN → REJECT.
        300 = flip add=100=MIN → ALLOW. 301..400 = flip add > MIN → ALLOW."""
        # 200: pure reduce
        r = compute_order(200, "sell", 200)
        assert_allowed(r, total=200, reduce=200)
        assert r.add_leg == 0
        # 201..299: flip dead zone
        for d in range(201, 300):
            r = compute_order(200, "sell", d)
            assert not r.allowed, f"desired={d}: add={d-200} < MIN, should reject"
        # 300: flip boundary
        r = compute_order(200, "sell", 300)
        assert_allowed(r, total=300, reduce=200, add=100)
        # 301..400: flip allowed
        for d in range(301, 401):
            r = compute_order(200, "sell", d)
            assert r.allowed, f"desired={d} should allow"
            assert r.reduce_leg == pytest.approx(200)
            assert r.add_leg == pytest.approx(d - 200)


# ═══════════════════════════════════════════════════════════════════════════
# W) MAX_POS breach states — positions at 0.5×, 1×, 2×, 4× MAX_POS
#    Reduces must always work.  Adds must always be blocked when at/over cap.
#    Covers both long and short.
#    MAX_POS = 1200 → test at 600, 1200, 2400, 4800
# ═══════════════════════════════════════════════════════════════════════════
class TestMaxPosBreachReduce:
    """Positions at various multiples of MAX_POS.  Reduce behavior is the
    primary concern: the system must never block a risk-reducing order
    regardless of how far over cap the position has drifted."""

    # ── 0.5× MAX_POS (E=600, well within limits) ──
    def test_half_max_long_reduce_min(self):
        """E=+600, sell 100 → ALLOW 100 (plenty of room)"""
        r = compute_order(600, "sell", 100)
        assert_allowed(r, total=100, reduce=100)

    def test_half_max_long_reduce_max_trade(self):
        """E=+600, sell 400 → ALLOW 400"""
        r = compute_order(600, "sell", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_half_max_long_add_allowed(self):
        """E=+600 (H=600), buy 400 → ALLOW 400 (headroom > MAX_TRADE)"""
        r = compute_order(600, "buy", 400)
        assert_allowed(r, total=400, add=400)

    def test_half_max_short_reduce_max_trade(self):
        """E=-600, buy 400 → ALLOW 400"""
        r = compute_order(-600, "buy", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_half_max_short_add_allowed(self):
        """E=-600 (H=600), sell 400 → ALLOW 400"""
        r = compute_order(-600, "sell", 400)
        assert_allowed(r, total=400, add=400)

    # ── 1× MAX_POS (E=1200, exactly at cap) ──
    def test_at_cap_long_reduce_min(self):
        """E=+1200, sell 100 → ALLOW 100"""
        r = compute_order(1200, "sell", 100)
        assert_allowed(r, total=100, reduce=100)

    def test_at_cap_long_reduce_max_trade(self):
        """E=+1200, sell 400 → ALLOW 400"""
        r = compute_order(1200, "sell", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_at_cap_long_add_rejected(self):
        """E=+1200 (H=0), buy 100 → REJECT"""
        r = compute_order(1200, "buy", 100)
        assert_rejected(r, "insufficient_headroom")

    def test_at_cap_short_reduce_max_trade(self):
        """E=-1200, buy 400 → ALLOW 400"""
        r = compute_order(-1200, "buy", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_at_cap_short_add_rejected(self):
        """E=-1200 (H=0), sell 100 → REJECT"""
        r = compute_order(-1200, "sell", 100)
        assert_rejected(r, "insufficient_headroom")

    # ── 2× MAX_POS (E=2400, serious breach) ──
    def test_2x_long_reduce_min(self):
        """E=+2400, sell 100 → ALLOW 100"""
        r = compute_order(2400, "sell", 100)
        assert_allowed(r, total=100, reduce=100)

    def test_2x_long_reduce_max_trade(self):
        """E=+2400, sell 400 → ALLOW 400"""
        r = compute_order(2400, "sell", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_2x_long_add_rejected(self):
        """E=+2400 (H=0), buy 100 → REJECT"""
        r = compute_order(2400, "buy", 100)
        assert_rejected(r, "insufficient_headroom")

    def test_2x_long_add_large_rejected(self):
        """E=+2400, buy 400 → REJECT"""
        r = compute_order(2400, "buy", 400)
        assert_rejected(r, "insufficient_headroom")

    def test_2x_short_reduce_max_trade(self):
        """E=-2400, buy 400 → ALLOW 400"""
        r = compute_order(-2400, "buy", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_2x_short_add_rejected(self):
        """E=-2400, sell 400 → REJECT"""
        r = compute_order(-2400, "sell", 400)
        assert_rejected(r, "insufficient_headroom")

    # ── 4× MAX_POS (E=4800, extreme breach) ──
    def test_4x_long_reduce_min(self):
        """E=+4800, sell 100 → ALLOW 100"""
        r = compute_order(4800, "sell", 100)
        assert_allowed(r, total=100, reduce=100)

    def test_4x_long_reduce_max_trade(self):
        """E=+4800, sell 400 → ALLOW 400"""
        r = compute_order(4800, "sell", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_4x_long_add_rejected(self):
        """E=+4800 (H=0), buy 100 → REJECT"""
        r = compute_order(4800, "buy", 100)
        assert_rejected(r, "insufficient_headroom")

    def test_4x_short_reduce_max_trade(self):
        """E=-4800, buy 400 → ALLOW 400"""
        r = compute_order(-4800, "buy", 400)
        assert_allowed(r, total=400, reduce=400)

    def test_4x_short_add_rejected(self):
        """E=-4800, sell 400 → REJECT"""
        r = compute_order(-4800, "sell", 400)
        assert_rejected(r, "insufficient_headroom")

    # ── reduce sizing stays correct at extreme positions ──
    @pytest.mark.parametrize("E", [600, 1200, 2400, 4800])
    def test_long_reduce_sizing_at_multiples(self, E):
        """Reduce from E always caps at MAX_TRADE regardless of position size."""
        for desired in [100, 200, 300, 400]:
            r = compute_order(E, "sell", desired)
            assert_allowed(r, total=desired, reduce=desired)
        # desired > MAX_TRADE clips to 400
        r = compute_order(E, "sell", 999)
        assert_allowed(r, total=400, reduce=400)

    @pytest.mark.parametrize("E", [-600, -1200, -2400, -4800])
    def test_short_reduce_sizing_at_multiples(self, E):
        """Short mirror of reduce sizing at multiples."""
        for desired in [100, 200, 300, 400]:
            r = compute_order(E, "buy", desired)
            assert_allowed(r, total=desired, reduce=desired)
        r = compute_order(E, "buy", 999)
        assert_allowed(r, total=400, reduce=400)

    # ── reduce-only flag at breach: prevents accidental flip ──
    @pytest.mark.parametrize("E", [2400, 4800])
    def test_reduce_only_at_breach_long(self, E):
        """E=+{E}, sell 9999, reduce_only → clamp to MAX_TRADE then to A → ALLOW 400"""
        r = compute_order(E, "sell", 9999, reduce_only=True)
        assert_allowed(r, total=400, reduce=400)

    @pytest.mark.parametrize("E", [-2400, -4800])
    def test_reduce_only_at_breach_short(self, E):
        r = compute_order(E, "buy", 9999, reduce_only=True)
        assert_allowed(r, total=400, reduce=400)

    # ── post-trade invariant: reduce always moves TOWARD zero ──
    @pytest.mark.parametrize("E", [600, 1200, 2400, 4800])
    def test_reduce_moves_toward_zero_long(self, E):
        r = compute_order(E, "sell", 400)
        new_E = E - r.total
        assert new_E >= 0, "reduce should not flip sign"
        assert abs(new_E) < abs(E), "reduce should decrease |E|"

    @pytest.mark.parametrize("E", [-600, -1200, -2400, -4800])
    def test_reduce_moves_toward_zero_short(self, E):
        r = compute_order(E, "buy", 400)
        new_E = E + r.total
        assert new_E <= 0, "reduce should not flip sign"
        assert abs(new_E) < abs(E), "reduce should decrease |E|"

    # ── breach + flip: should never happen (MAX_TRADE < A at breach) ──
    @pytest.mark.parametrize("E", [2400, 4800])
    def test_breach_sell_cannot_flip(self, E):
        """At breach, N=min(desired,400) < A, so no flip occurs — pure reduce."""
        r = compute_order(E, "sell", 400)
        assert r.allowed
        assert r.add_leg == 0, "should be pure reduce, no add leg"
        assert r.reduce_leg == 400

    @pytest.mark.parametrize("E", [-2400, -4800])
    def test_breach_buy_cannot_flip(self, E):
        r = compute_order(E, "buy", 400)
        assert r.allowed
        assert r.add_leg == 0
        assert r.reduce_leg == 400
