# AI Assistance Audit Log

No implementation incidents yet. Entries will record only bugs found and fixed in earlier AI output.

## 2026-12-04 — Runtime lockfile transitively required pip

**What was wrong:** P0 included `pip-tools` in `requirements.in`, so the generated lockfile left an undeclared `pip>=26.2.2` dependency required by pip-tools. Docker's `--require-hashes` mode rejected this because it was not explicitly pinned and hashed.

**How detected:** The first Docker build failed during `pip install --require-hashes -r requirements.lock` with the message `In --require-hashes mode, all requirements must have their versions pinned with ==`.

**Fix:** Removed pip-tools from runtime dependencies. It remains available in the Linux lock-generation container only and is not needed by the built image or application runtime.

## 2026-12-04 — P0 test used the wrong QuantLib version attribute

**What was wrong:** The scaffold test assumed `ql.Version` existed, but the pinned QuantLib 1.44 package does not expose that attribute.

**How detected:** The P0 container test failed with `AttributeError: module 'QuantLib' has no attribute 'Version'`. Container `help()` output and `dir(ql)` showed `ql.__version__ == "1.44"` instead.

**Fix:** Changed the test to verify `ql.__version__ == "1.44"`, matching the installed API.

## 2026-12-04 — ACT_ACT_ISDA whole-year segment calculation was incorrect

**What was wrong:** An initial implementation of `ACT_ACT_ISDA` incorrectly added whole-year terms using a fixed denominator and did not preserve each intervening year's exact 365/366 denominator.

**How detected:** The leap-year and cross-year unit test for `2023-12-31` to `2024-01-02` produced `0.005471966464555731` instead of the expected `1/365 + 1/366`. QuantLib differential tests also exposed the segment-rule issue as a potential mismatch.

**Fix:** Replaced the whole-year calculation with a cursor loop that adds each touched year segment and uses that year's actual 365/366 denominator, with `math.fsum` for summation.

## 2026-12-04 — P1 validation corrections

**What was wrong:** Unknown day-count conventions bypassed validation when start and end were identical, and `add_business_days` accepted booleans and raised raw `TypeError` for non-integers.

**How detected:** The P1 code-level audit and direct probes identified both validation defects.

**Fix:** Validate day-count names before date-equality handling. Reject boolean and non-integer business-day offsets with structured `E_VALIDATION` `ValidationError`.


## 2026-12-04 — ACT_ACT_ICMA schedule differential harness and stub reference periods

**What was wrong:** QuantLib `ActualActual(ActualActual.ISMA, schedule)` fails with `RuntimeError: full interface (end of month) not available` if `ql.Schedule` is built from a bare `DateVector` without `endOfMonth` metadata. In `tests/differential/test_quantlib_icma.py`, short first-stub tests passed actual stub periods instead of notional regular reference periods (300/300 mismatches), short final-stub tests used `DateGeneration.Backward` with `nextToLastDate` creating a >1-year long stub (`RuntimeError: Dates out of range of schedule`), and `tests/unit/test_day_count.py` also passed raw short-stub boundaries instead of notional regular periods.

**How detected:** Direct QuantLib 1.44 `Schedule` constructor probes and baseline Docker pytest execution.

**Fix:** Used the full `ql.Schedule` constructor with explicit `endOfMonth`, generated genuine short first stubs (`Backward`, verified with `not schedule.isRegular(1)`) and genuine short final stubs (`Forward`, verified with `not schedule.isRegular(N)`), and derived notional reference periods by stepping one tenor from the adjacent regular coupon boundary with EOM handling.

## 2026-12-04 — ICMA reference-period validation and explicit CSV calendar range

**What was wrong:** `year_fraction("ACT_ACT_ICMA", ...)` skipped `freq` and `ref_periods` validation when `start == end`, and did not reject zero-length non-overlapping periods, out-of-order periods, overlaps, gaps, or incomplete coverage of `[start, end]`. `CSVHolidayCalendar` silently fell back to `min(holidays)` / `max(holidays)` when `# supported_range=YYYY-MM-DD:YYYY-MM-DD` was missing.

**How detected:** P1 code audit and validation unit tests.

**Fix:** Added full `_validate_icma_inputs` checks before the equal-date early return in `day_count.py`, and made `# supported_range=YYYY-MM-DD:YYYY-MM-DD` mandatory in `calendars.py`.
