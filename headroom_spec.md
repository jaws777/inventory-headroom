# Inventory Headroom Policy

This document defines the reference decision logic and its boundary-test matrix. The constants are illustrative defaults, not exchange, broker, or portfolio limits.

## Reference policy

Constants:

* `MIN = spot_min_notional = 100`
* `MAX_TRADE = max_trade_size_usd = 400`
* `MAX_POS = max_spot_position_usd = 1200`

State:

* `E = current signed spot position notional (USD)` (long +, short -)
* `A = abs(E)`
* `H = MAX_POS - A`  (position headroom, can be 0)

Inputs per order request:

* `side ∈ {buy, sell}`
* `desired_notional` (USD, positive)
* `reduce_only` boolean (or infer intent by side vs position sign)

### Step 0 — classify intent vs exposure

Define “increases abs exposure”:

* If `E == 0`: any order is **ADD**
* If `E > 0` (long):

  * `buy` = **ADD**
  * `sell` = **REDUCE** until it reaches 0, then would become **ADD** (flip)
* If `E < 0` (short):

  * `sell` = **ADD**
  * `buy` = **REDUCE** until 0, then **ADD** (flip)

### Step 1 — hard reject below MIN (except reduce-to-zero)

Constraint #2:

* If `desired_notional < MIN`:

  * allow **only** if it is a **reduce** and `A < MIN` and order reduces to zero (`desired_notional == A` or requested >= A and you clamp to A)
  * otherwise **REJECT**

### Step 2 — cap per order at MAX_TRADE

* `N = min(desired_notional, MAX_TRADE)` (before position trimming)

### Step 3 — apply MAX_POS trimming for ADD components

Constraint #3:

* For any **ADD component**, you must trim so post-trade `abs(E_new) <= MAX_POS`
* That implies `ADD_notional <= H` (computed at current exposure; for flips recompute after reduce leg)

Also: trimmed order must still satisfy `>= MIN` (constraint #3)

So:

* `ADD_cap = min(MAX_TRADE, H)`
* If `ADD_cap < MIN`: **REJECT** ADD (cannot place any new exposure legally)

Allowed ADD notional:

* `N_add = min(N, ADD_cap)` but must also be `>= MIN` (and will be if `ADD_cap>=MIN` and `N>=MIN`)

### Step 4 — REDUCE rules (including reduce-to-zero exception)

Constraint #1:

* If this order is **pure reduce** (won’t cross zero):

  * if `A >= MIN`: allowed reduce notional must be `>= MIN` and `<= min(MAX_TRADE, A)`
  * if `A < MIN`: allow **reduce-to-zero exception**:

    * only allowed reduce notional is `A` (exactly flatten)
* For reduce orders, you *don’t* need headroom; they decrease risk.

### Step 5 — flips must split (reduce leg + add leg)

If requested notional crosses zero:

* `reduce_leg = min(N, A)` (this is reducing)
* `remaining = N - reduce_leg` (this would be an add on the opposite side)
* Apply reduce rules to `reduce_leg`
* Then recompute exposure after reduce: `E_after = 0` (if fully reduced), so headroom resets to `MAX_POS`
* Apply ADD rules to `remaining` using new headroom (often large)

Important: if `remaining > 0` but `< MIN`, then per constraint #2 it’s **REJECT** (unless you choose to drop the remaining leg and treat as pure reduce; but that’s a design choice—tests should lock it down).

---

# Unit tests you need (focused on your constraints)

Assume helper:
`allowed_notional(E, side, desired, reduce_only=False) -> (allowed, reason, components?)`

You can test with either:

* a single returned notional + reason, **or**
* explicit `{reduce_leg, add_leg}` breakdown for flips (preferred)

## A) Below-min rejection (constraint #2)

1. **Add from flat below min rejects**

   * `E=0, buy, desired=99` → REJECT (below MIN)
2. **Add same side below min rejects**

   * `E=+500, buy, desired=50` → REJECT
   * `E=-500, sell, desired=50` → REJECT
3. **Reduce with A >= MIN below min rejects**

   * `E=+500, sell, desired=50` → REJECT (because reduce requires ≥ MIN when A≥MIN)
   * `E=-500, buy, desired=50` → REJECT

## B) Reduce-to-zero exception (constraint #1)

4. **Allow reduce-to-zero when A < MIN**

   * `E=+60, sell, desired=60` → ALLOW 60 (exception)
   * `E=-60, buy, desired=60` → ALLOW 60 (exception)
5. **If A < MIN, but desired < A**

   * `E=+60, sell, desired=50` → REJECT (can’t reduce partially because would be < MIN and not flatten)
6. **If A < MIN, but desired > A**

   * `E=+60, sell, desired=200` → ALLOW 60 (clamp to A, flatten)
   * (same for short)

## C) Per-order max trade size

7. **Clip desired to MAX_TRADE**

   * `E=0, buy, desired=1000` → ALLOW 400
8. **Reduce clipped**

   * `E=+2000 (or +800 if you don’t allow >MAX_POS), sell, desired=900` → reduce allowed is min(400, A) (plus handle breach state if applicable)

## D) Position cap trimming + min requirement (constraint #3)

These are the “headroom interacts with MIN” tests.

9. **Headroom >= 400 → full MAX_TRADE allowed**

   * `E=+700 (A=700, H=500), buy desired=400` → ALLOW 400
10. **Headroom between MIN and MAX_TRADE → trimmed to H**

* `E=+850 (H=350), buy desired=400` → ALLOW 350 (>=MIN)

11. **Headroom exactly MIN → trimmed to 100 allowed**

* `E=+1100 (H=100), buy desired=400` → ALLOW 100

12. **Headroom below MIN → reject add**

* `E=+1150 (H=50), buy desired=400` → REJECT (cannot trim to >=MIN)
* `E=-1150 (H=50), sell desired=400` → REJECT (short-side floor applies too)

## E) Reduce orders near/at cap still allowed

13. **At cap, reduce is allowed**

* `E=+1200 (H=0), sell desired=400` → ALLOW 400

14. **At cap, add is rejected**

* `E=+1200, buy desired=100` → REJECT

15. **Over cap (if possible due to price move) reduces still allowed**

* `E=+1250, sell desired=400` → ALLOW 400 (bring back under cap)
* `E=+1250, buy desired=400` → REJECT

## F) Flip behavior (split legs)

16. **Flip where add leg is >= MIN**

* `E=+300, sell desired=400`

  * reduce_leg=300
  * add_leg=100 (short)
  * Expect ALLOW with both legs valid

17. **Flip where add leg would be < MIN**

* `E=+350, sell desired=400`

  * reduce_leg=350
  * add_leg=50 (<MIN)
  * Expect: REJECT (or “allow reduce only and drop add” if you choose that behavior—pick one and test it)

18. **Flip from tiny position A<MIN**

* `E=+60, sell desired=400`

  * reduce_leg=60 (exception flatten)
  * add_leg=340 (>=MIN) allowed

19. **Flip constrained by add headroom after reduce (usually resets)**

* `E=+1100, sell desired=400`

  * reduce_leg=400, no flip, just reduce (since A>desired)

20. **Flip from short**

* `E=-300, buy desired=400` → reduce 300 + add 100 long

## G) “Short side floor applies” explicitly

21. `E=-900, sell desired=400` (add short) allowed 300? wait H=300 so trimmed 300 (>=MIN) → ALLOW 300
22. `E=-1150, sell desired=400` (add short) H=50 (<MIN) → REJECT

---

# One-liner summary of the interaction

* **Adds**: `allowed = min(desired, MAX_TRADE, headroom)` **but only if** that result is `>= MIN`, otherwise reject.
* **Reduces**: require `>= MIN` **unless** `abs(E) < MIN`, then allow only **reduce-to-zero**.

---

If you want, paste your function signature (or the class method you’re testing) and I’ll convert the above into a ready-to-run `pytest` file with parametrized cases and expected `(allowed, reason)` outputs (including flip leg expectations).
