"""
Headroom-based position sizing for trading orders.

Enforces three constraints:
  1. MIN_NOTIONAL  - minimum order size (except reduce-to-zero)
  2. MAX_TRADE     - per-order notional cap
  3. MAX_POSITION  - maximum absolute position; adds trimmed to fit,
                     and trimmed result must still meet MIN_NOTIONAL

Flip orders (cross zero) are split into a reduce leg + an add leg,
each validated independently.
"""

from dataclasses import dataclass
from typing import Literal

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MIN_NOTIONAL: float = 100      # spot_min_notional (USD)
MAX_TRADE: float = 400         # max_trade_size_usd
MAX_POSITION: float = 1200     # max_spot_position_usd


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class OrderResult:
    """Outcome of a headroom computation."""
    allowed: bool
    total: float         # total allowed notional (0 if rejected)
    reduce_leg: float    # notional reducing current exposure
    add_leg: float       # notional adding new exposure (opposite side for flips)
    reason: str


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def compute_order(
    exposure: float,
    side: Literal["buy", "sell"],
    desired: float,
    reduce_only: bool = False,
) -> OrderResult:
    """Compute the allowed order notional given current exposure and constraints.

    Args:
        exposure:     Current signed spot position notional (USD).
                      Positive = long, negative = short.
        side:         "buy" or "sell".
        desired:      Desired order notional (USD, positive).
        reduce_only:  If True, order can only reduce (never flips).

    Returns:
        OrderResult with allowed notional breakdown and reason.
    """
    if desired <= 0:
        return _reject("invalid_desired")

    A = abs(exposure)
    H = max(MAX_POSITION - A, 0)

    # Step 0 — classify direction
    reducing = _is_reducing(exposure, side)

    # Step 2 — cap at MAX_TRADE
    N = min(desired, MAX_TRADE)

    if not reducing:
        # Pure ADD
        return _handle_add(N, H)

    # Reducing direction — does it cross zero?
    would_flip = (N > A) and (not reduce_only)

    if would_flip:
        return _handle_flip(N, A)

    # Pure reduce (or reduce_only clamped)
    effective = min(N, A)
    return _handle_reduce(effective, A)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
def _reject(reason: str) -> OrderResult:
    return OrderResult(False, 0.0, 0.0, 0.0, reason)


def _is_reducing(exposure: float, side: str) -> bool:
    """True when side opposes the current position direction."""
    if exposure == 0:
        return False
    if exposure > 0:
        return side == "sell"
    return side == "buy"


def _handle_add(N: float, H: float) -> OrderResult:
    """Validate and size a pure ADD order."""
    if N < MIN_NOTIONAL:
        return _reject("below_min")

    add_cap = min(MAX_TRADE, H)
    if add_cap < MIN_NOTIONAL:
        return _reject("insufficient_headroom")

    allowed = min(N, add_cap)
    return OrderResult(True, allowed, 0.0, allowed, "ok")


def _handle_reduce(N: float, A: float) -> OrderResult:
    """Validate and size a pure REDUCE order (won't cross zero)."""
    if A < MIN_NOTIONAL:
        # Reduce-to-zero exception: only exact flatten is permitted
        if N >= A:
            return OrderResult(True, A, A, 0.0, "reduce_to_zero")
        return _reject("partial_reduce_below_min")

    # Normal reduce — must still meet MIN
    if N < MIN_NOTIONAL:
        return _reject("below_min")

    reduce_n = min(N, A)
    return OrderResult(True, reduce_n, reduce_n, 0.0, "ok")


def _handle_flip(N: float, A: float) -> OrderResult:
    """Validate and size a FLIP order (reduce to zero, then add opposite side)."""
    reduce_leg = A
    remaining = N - reduce_leg

    # Add leg must meet MIN
    if remaining < MIN_NOTIONAL:
        return _reject("flip_add_below_min")

    # After flattening, headroom resets to MAX_POSITION
    add_allowed = min(remaining, MAX_POSITION)
    if add_allowed < MIN_NOTIONAL:
        return _reject("flip_add_insufficient_headroom")

    total = reduce_leg + add_allowed
    return OrderResult(True, total, reduce_leg, add_allowed, "ok")
