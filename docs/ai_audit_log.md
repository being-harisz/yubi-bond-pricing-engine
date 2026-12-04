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

## 2026-12-04 — P2 forward next-to-last and QuantLib EOM setup

**What was wrong:** The initial P2 forward generator could reach maturity before inserting an explicit `next_to_last_coupon_date`. The first P2 QuantLib differential test also paired `eom=True` with maturities that were not calendar month ends, while P2 correctly activates the EOM anchor only for month-end maturities.

**How detected:** Focused P2 tests failed for forward explicit next-to-last generation, and 12 of 1000 QuantLib schedule comparisons differed only because the test requested contradictory EOM metadata.

**Fix:** P2 now inserts `next_to_last_coupon_date` before maturity is appended. The QuantLib differential setup now enables EOM only for actual maturity month ends and otherwise uses non-EOM cases.

## 2026-12-04 — P3 golden test and float-central-difference setup

**What was wrong:** The initial P3 golden test compared the full-precision float result to a four-decimal display value using a `1e-10` tolerance. The compounding derivative test also used a too-small second finite-difference step, causing float64 cancellation noise.

**How detected:** Golden output differed from the display value at the fifth decimal in the test oracle; second derivatives differed by `~1e-3` in central finite differences.

**Fix:** Golden and street prices are now compared against independent Decimal calculations in per-100 units. Second derivatives use a larger `h=1e-4` finite-difference step while first derivatives use `h=1e-6`.

## 2026-12-04 — P3 CLI rejected Windows UTF-8 BOM JSON

**What was wrong:** `bond_engine.cli price --bond-json` decoded JSON with plain UTF-8, but Windows-created JSON may include a UTF-8 BOM.

**How detected:** The P3 Docker CLI smoke test raised `JSONDecodeError: Unexpected UTF-8 BOM` before Pydantic parsed the bond specification.

**Fix:** Read CLI bond JSON with `encoding="utf-8-sig"`, preserving ordinary UTF-8 while accepting BOM-prefixed files.

## 2026-12-04 — P4 QuantLib frequency-to-tenor mapper used coupon count as months

**What was wrong:** The P4 QuantLib reference `_frequency()` mapped annual frequency 1 to a one-month QuantLib period instead of twelve months.

**How detected:** The P4 Appendix-style schedule test showed a monthly QuantLib schedule against P2's annual schedule.

**Fix:** `_frequency()` now derives months as `12 // frequency`, preserving 1/2/4/12 mappings and leaving only coupon frequency values that are valid.

## 2026-12-04 — P3 accrued interest used the wrong coupon-frequency rule

**What was wrong:** P3 `split_cashflows()` applied one coupon-frequency rule to every day-count convention. ACT_ACT_ICMA uses `100*c/f*yf`, while ACT_ACT_ISDA and other actual/360-style conventions use annual coupon fraction `100*c*yf` with the accrual convention's own period definition.

**How detected:** P4 QuantLib differential comparison isolated accrued-interest mismatch for quarterly ACT_ACT_ISDA and semiannual ACT/360 bonds.

**Fix:** All fixed-frequency bonds use `100*c/f*yf` for accrued interest; the coupon frequency is omitted for zero-coupon bonds and those remain accrued at zero.

## 2026-12-04 — P2 regular coupon rows used period day fractions instead of coupon frequency

**What was wrong:** P2 regular-period coupon rows multiplied annual coupon by the actual period year fraction for all day counts. QuantLib fixed-rate bonds use the contractual annual coupon divided by frequency for regular coupon periods.

**How detected:** P4 periodic differential testing showed systematic regular-period coupon mismatch for ACT_ACT_ISDA and other conventions.

**Fix:** P2 regular rows now use `100*c/f`; irregular stub rows continue to use their explicit day-count and reference-period fraction.

## 2026-12-04 — P3 second-derivative central-difference test used excessive cancellation step

**What was wrong:** The initial P3 derivative test used `h=1e-6` for both first and second finite differences. Float64 subtraction in the second-difference numerator amplified cancellation beyond the stated test tolerance.

**How detected:** Three compounding variants failed only the second-derivative central-difference comparison; analytic formulas differed from the numeric approximation by roughly `1e-3` to `2e-4` relative to rounding sensitivity.

**Fix:** Use `h=1e-6` for the first derivative and `h=1e-4` for the second derivative. The formulas themselves were retained and derivative tests now isolate numerical truncation/cancellation correctly.

## 2026-12-04 — P5 zero-coupon ICMA discount time

**What was wrong:** P3's `ACT_ACT_ICMA` discount code treated a zero-coupon bond's entire dated-to-maturity interval as a single coupon reference period with frequency 1. This produced an elapsed-time discount factor of 1.0 rather than the actual 3.0-year span, making zero-coupon Macaulay duration incorrect.

**How detected:** P5 zero-coupon analytic-duration testing showed duration 1.0 instead of 3.0 for a 2026-2029 maturity.

**Fix:** For zero-coupon bonds using `ACT_ACT_ICMA`, discounting now uses `ACT_ACT_ISDA` actual elapsed-year fractions, because a zero-coupon bond has no contractual coupon frequency.

## 2026-12-04 — P2 EOM stub reference-period coverage

**What was wrong:** An EOM-enabled monthly stub could derive a notional reference start after the actual stub accrual start (for example January 31 for a January 28-February 28 stub). P2 then violated ACT_ACT_ICMA's requirement that reference periods completely cover the accrual interval.

**How detected:** The P2 Hypothesis schedule/property suite generated the conflicting January 28/31 case and failed while creating cash flows.

**Fix:** Clamp a derived stub reference start to the actual stub start when EOM arithmetic would place it later. No P4 mismatch reports or P4 classifications were changed.

## 2026-12-04 — P7 batch schedule cache included bond identity

**What was wrong:** P7 initially cached generated schedules by the full bond specification JSON, including `bond_id`. Repeated synthetic maturities and coupons therefore generated duplicate schedules and made the 10,000-bond benchmark unnecessarily slow.

**How detected:** The 10,000-bond benchmark remained running for several minutes. The cache-key review showed that schedule-affecting values were unnecessarily combined with bond identity and face value.

**Fix:** Cache schedules by date, coupon, day-count and business-convention inputs. Cache cashflows separately by schedule key and face value, preserving face-specific currency scaling and schedule reuse.

## 2026-12-04 — P8 coupon scenario omitted explicit base-yield input

**What was wrong:** The initial coupon-sensitivity helper fixed the repricing yield at 8%. This would produce incorrect coupon scenarios for bonds valued at other yields and gave coupon sensitivity hidden coupling to a sample yield.

**How detected:** P8 test design required coupon scenarios to use a caller-specified base yield of 10%, and the helper produced results based on 8% instead.

**Fix:** Added `base_yield` and `compounding` parameters to coupon sensitivity and use them for both base and scenario repricing. Original bond specifications and schedules remain unchanged.

## 2026-12-04 — P9 CLI duplicate elasticity subparser

**What was wrong:** P9 added the unified `run` CLI while the existing P5/P7 parser also retained an `elasticity` subparser entry. The parser then registered `elasticity` twice and failed with `argparse.ArgumentError` during every CLI invocation.

**How detected:** The P9 JSON workflow smoke command failed before application loading with conflicting subparser `elasticity`.

**Fix:** Removed the stale reserved P5 entry and retained the P8-labelled `elasticity` subparser. P4 validation remains a separate `validate` workflow.
