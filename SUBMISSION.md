# P9 – System Integration and End-to-End Verification

Candidate Name: Harish S

Institution & Roll Identifier: College of Engineering,Guindy | 2023103510

GitHub Repository Link: https://github.com/being-harisz/yubi-bond-pricing-engine

Target Commit Hash: 3166f378494f469af3ca484b817af8c88aa63de4

## 1. Problem Definition

The project implements a deterministic fixed-income engine spanning P0-P9. It models fixed-rate bonds, schedules, cashflows, yield/curve valuation, YTM solving, risk, batches, scenarios and a unified CLI/application workflow. It preserves prior behavior, rejects invalid inputs, exposes structured results/errors, runs reproducibly in Docker, and keeps P4 QuantLib validation separate from ordinary startup.

## 2. Solution Approach and Use Case

A user enters a `CouponScheduleSpec` through JSON or CLI. P1 calendar and day-count utilities plus P2 scheduling generate periods. P2 cashflows calculate coupon and principal values per 100 face and currency. P3 settlement filtering obtains live payments and accrued interest. P3-P6 pricing applies periodic, continuous or simple yields, or P6 curve discount factors.

P5 solves dirty or clean prices and computes duration, convexity and DV01. P7 processes mixed yield/curve requests in order, caches schedules/cashflows/curves, isolates failures and exports JSON/CSV. P8 creates independent coupon, maturity, yield and curve scenarios. P9 combines workflows through `run_pricing_workflow(...)` and `run`.

The design favors explicit validation, immutable Pydantic records, independent scenario objects and existing scalar pricers over duplicate formulas or premature parallelism.

## 3. User Interface

The Docker image exposes an 8% coupon, 10% yield demo. CLI commands are `demo`, `price`, `solve`, `curve`, `batch`, `bench`, `validate`, `run`, and `elasticity`. `demo` and `run` return per-100/currency prices, accrued interest, yield, risk, conventions, traces and serialized errors. `batch` accepts JSON/CSV output paths.

The sample workflow is `data/sample_workflow.json`. P4 validation is explicit; ordinary startup does not execute 5000 cases. The Docker demo creates no host file. Batch and P4 commands write only when output paths or directories are supplied.

## 4. System Architecture and Technical Approach

Production code is under `src/bond_engine/`: P1 conventions, P2 schedules/cashflows, P3/P5/P6 pricing/risk, P7 batch/benchmark modules, P8 scenarios, P9 integration, Pydantic models and exceptions.

P1 supports ACT/360, ACT/365F, 30/360 Bond Basis, 30E/360, ACT/ACT ISDA and ACT/ACT ICMA, holidays and business-day adjustments. P2 supports annual-monthly frequencies, forward/backward generation, coupon anchors, stubs, EOM dates and zero-coupon maturity rows.

P3/P5 use float64 and `math.fsum`; P5 uses safeguarded YTM convergence. P6 curves support linear-zero/log-linear interpolation and error, flat-zero or flat-forward extrapolation. P4 uses QuantLib 1.44. Pydantic validates/serializes state; P9 invokes underlying APIs without recalculating formulas.

## 5. Invariants, Concurrency and Edge Conditions

Key invariants are `dirty = clean + accrued`, maturity principal equals redemption once, actual amounts equal per-100 values times `face_value/100`, live flows occur after settlement, and batch records preserve input order. Duration/convexity units, decimal bumps and DV01 sign remain consistent.

Tests cover zero coupons, negative yields, leap days, month ends, stubs, settlement boundaries, invalid frequencies/nodes/dates, no-bracket/max-iteration solver failures, curve extrapolation, batch errors, malformed JSON and deterministic execution. Batch processing is sequential; P4 remains separate.

## 6. Empirical Benchmarks and Performance Metrics

Environment: Docker Desktop, Linux Python 3.11 container, Docker host, synthetic 100/200-bond annual/semiannual/quarterly/monthly cases.

P7: 100 bonds—19.54 bonds/s, 51.18 ms average, 2.83 MB traced peak; 200 bonds—23.60 bonds/s, 42.37 ms average, 2.95 MB peak. Sequential execution was also measured and did not outperform this synthetic batch/cache workload.

The suite has 207 passing tests and 86% statement coverage. P4: 5000 bonds, 4982/5000 schedule matches and 3238/3465 compared pricing matches within 1e-8, with 225 explained and 2 unexplained outside-tolerance cases. No-cache build plus demo: 85.713 seconds; cached build plus demo: 4.625 seconds.

## 7. Trade-Off Analysis and Scalability

Sequential batch processing favors correctness and deterministic IDs/results over throughput. Schedule/cashflow reuse helps, but 10× growth increases allocations, traces and discount-factor loops. Bottlenecks are schedule generation, Pydantic validation and repeated arithmetic. Proposed remediation includes stronger digest caches, streaming exports and array-oriented bulk discounting, with parallelism only after preserving deterministic ordering.

P4 mismatches include 30/360 Bond Basis fractions, ACT_ACT ICMA stub/reference behavior, zero-coupon ICMA discounting and SIMPLE multi-cashflow differences. These limitations remain documented rather than hidden.

## 8. AI Assistance Audit

Development used GitHub Copilot/Copilot Coding Agent and Copilot SDK tools for implementation, diagnosis and validation. One genuine flaw was P9 CLI integration: a reserved P5 `elasticity` subparser remained after P8/P9 added the same name. CLI startup raised `argparse.ArgumentError`. Inspection showed duplicate registration, and removing the stale entry restored `demo`, `price`, `solve`, `curve`, `batch`, `validate`, `bench`, `run`, and `elasticity`.
