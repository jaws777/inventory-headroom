# Headroom — Position Sizing Engine

Reference implementation for deterministic sizing-policy evaluation. It does not connect to an exchange, submit orders, or replace portfolio-level risk controls. Configure and independently validate all limits before operational use.

Notional-first position sizing that enforces three constraints on every order:

| Constant | Value | Meaning |
|----------|-------|---------|
| `MIN_NOTIONAL` | 100 | Minimum order size (USD) |
| `MAX_TRADE` | 400 | Per-order notional cap (USD) |
| `MAX_POSITION` | 1200 | Maximum absolute position (USD) |

## How it works

```
compute_order(exposure, side, desired, reduce_only=False) -> OrderResult
```

1. **Classify** — is the order ADD, REDUCE, or FLIP (crosses zero)?
2. **Cap** — clip desired to `MAX_TRADE`
3. **Size** — trim adds to available headroom (`MAX_POSITION - abs(E)`)
4. **Validate** — result must still meet `MIN_NOTIONAL` or be rejected
5. **Split flips** — reduce leg (flatten) + add leg (new direction), each validated independently

Special case: **reduce-to-zero exception** — when `abs(E) < MIN`, only an exact flatten is permitted.

## Files

| File | Purpose |
|------|---------|
| `headroom.py` | Core engine (~150 lines) |
| `test_headroom.py` | 576 pytest cases across 23 sections (A–W) |
| `demo.py` | Console walkthrough + interactive mode |
| `headroom_spec.md` | Original policy specification |

## Usage

### Run tests

```bash
python -m pytest test_headroom.py -v
```

### Run demo walkthrough

```bash
python demo.py
```

Prints color-coded scenarios covering spec cases (A–G), MIN boundary behavior, MAX_POS breach states, and a sizing summary table.

### Interactive mode

```bash
python demo.py --interactive
```

Enter `exposure side desired [reduce_only]` to test any scenario:

```
> 500 sell 400
-> ALLOW 400  (reduce=400)  [ok]

> 300 sell 400
-> ALLOW 400  (reduce=300, add=100)  [ok]

> 1150 buy 400
-> REJECT  [insufficient_headroom]
```

## Test coverage

| Section | What it tests |
|---------|---------------|
| A–G | Original 22 spec scenarios |
| H | Edge cases (invalid input, exact boundaries) |
| I | Boundary traps (N==A, tiny overshoot, flip add leg ±1 of MIN) |
| J | Short-side symmetry |
| K | Flat position (E=0) |
| L | `reduce_only` flag |
| M | Flip + MAX_TRADE clip interaction |
| N | Floating-point edge cases |
| O | Post-trade invariants (120 parametric checks) |
| P | Dead-zone sweep (E=301..399 flip rejection) |
| Q | MIN boundary — ADD orders at 99/100/101 |
| R | MIN boundary — REDUCE with A at 99/100/101 |
| S | MIN boundary — headroom trimming at H=99/100/101 |
| T | MIN boundary — flip add legs at 99/100/101 |
| U | Exact sizing verification |
| V | Permitted size range sweeps |
| W | MAX_POS breach states at 0.5x / 1x / 2x / 4x |

## API

```python
from headroom import compute_order, OrderResult

r = compute_order(exposure=500, side="sell", desired=400)
# OrderResult(allowed=True, total=400, reduce_leg=400, add_leg=0, reason='ok')

r = compute_order(exposure=300, side="sell", desired=400)
# OrderResult(allowed=True, total=400, reduce_leg=300, add_leg=100, reason='ok')

r = compute_order(exposure=1150, side="buy", desired=400)
# OrderResult(allowed=False, total=0, reduce_leg=0, add_leg=0, reason='insufficient_headroom')
```
