# Yubi High-Precision Bond Pricing Engine

## Project Overview

This project is a deterministic fixed-income pricing engine for fixed-rate bonds.
It provides yield-based and curve-based valuation, YTM solving, analytic and
curve-based risk measures, batch processing, scenario analysis, CLI workflows,
and independent P4 QuantLib differential validation.

Key capabilities:

- Coupon schedules and cashflows for regular, stub and zero-coupon bonds
- Periodic, continuous and simple yield compounding
- Clean/dirty price pricing and accrued interest
- YTM solving from clean or dirty market prices
- Macaulay duration, modified duration, convexity and DV01
- Zero-coupon curves with linear-zero and log-linear-discount-factor interpolation
- Parallel curve-shift pricing and risk
- Ordered batch pricing with structured fault isolation
- Yield, coupon, maturity and curve scenarios
- JSON and CSV batch exports
- P4 QuantLib differential validation kept separate from normal execution

## Repository Architecture

```text
yubi-challenge-bond-engine/
├── README.md
├── SUBMISSION.md
├── Dockerfile
├── src/
│   └── bond_engine/
│       ├── conventions/    Calendars and day-count conventions
│       ├── pricing/        Schedules, cashflows, yield, curves and YTM solver
│       ├── risk/           Analytic yield and curve risk
│       ├── batch/          Batch processing and JSON/CSV export
│       ├── benchmark/      100/200-bond benchmark runner
│       ├── demand/         P8 scenario and elasticity analysis
│       ├── validation/     P4 QuantLib differential validation
│       ├── application.py  Unified P9 workflow
│       ├── models.py       Pydantic input/result models
│       ├── errors.py       Structured exception types
│       └── cli.py          Command-line entry point
└── tests/
    ├── unit/
    ├── property/
    ├── differential/
    ├── integration/
    └── oracle/
```

Optional project directories include `config/`, `data/`, `docs/`, and `out/`.

## System Architecture and Execution Flow

1. A bond specification is parsed as `CouponScheduleSpec`.
2. `generate_coupon_schedule(...)` creates contractual accrual/payment periods.
3. `generate_cashflows(...)` creates coupon and principal cashflows per 100 and
   in actual currency amounts.
4. Settlement filtering removes cashflows at or before settlement and calculates
   accrued interest.
5. A yield, YTM-solving, or curve workflow applies the selected pricing convention.
6. The unified P9 application combines pricing, optional analytic risk, convention
   metadata and a detailed trace into a structured Pydantic result.
7. Batch requests preserve input order and isolate invalid requests in structured
   error records. Optional JSON/CSV exports write outside the normal demo flow.

The Docker demo uses [data/sample_workflow.json](data/sample_workflow.json)
conceptually, but it constructs the equivalent bond and workflow inline.

## Technology Stack

- **Python 3.11**: application and test runtime
- **Pydantic 2**: immutable input and result models
- **PyYAML**: configuration loading
- **QuantLib 1.44**: independent P4 differential reference calculations
- **NumPy**: pinned numerical dependency
- **psutil**: optional process/allocation measurements
- **pytest + Hypothesis**: unit, integration, property and P4 tests
- **pytest-cov**: coverage reporting
- **Ruff**: linting and formatting
- **Docker**: reproducible build and execution

## Prerequisites

The only software required to execute the project is:

- Docker Engine or Docker Desktop
- Network access during the first Docker build to download the base image and
  pinned Python packages

Python is not required on the host; it is installed inside the Docker image.

## One-Command Execution

From the repository root, run:

```bash
docker build --no-cache -t yubi-bond-engine . && docker run --rm yubi-bond-engine
```

This builds the image and runs the Docker `demo` command using the sample bond
input, with no P4 5,000-case validation.

The command was tested on Docker Desktop using this repository. The no-cache
build plus demo completed in **85.713 seconds** and exited with code 0.

## Expected Output

The demo prints structured JSON to standard output. Important fields include:

- `status`, `bond_id`, `task`, and `method`
- `settlement_date`
- `clean_per100`, `dirty_per100`, and `accrued_per100`
- `clean_amount`, `dirty_amount`, and `accrued_amount`
- `yield_data`, including the solved or input yield and compounding convention
- `risk`, including Macaulay duration, modified duration, convexity and DV01
- `trace`, containing live cashflows, times, discount factors and present values
- `conventions`
- `error`, which is `null` on success

For the sample 8% coupon bond priced at 10%, the engine returns:

- Dirty and clean per-100 price: approximately `95.026296`
- Dirty and clean actual amount for a face value of `1000`: approximately `950.263`
- Accrued interest: `0`

The default demo creates no host output file. Optional commands can write:

- Batch JSON/CSV: paths supplied by `--json-output` and `--csv-output`
- P4 reports: `out/differential_report.json` and `out/differential_report.txt`
- Unified workflow JSON: path supplied by `--json-output`

## Run the Unified Sample Workflow

The sample [data/sample_workflow.json](data/sample_workflow.json) can be processed
after building the image:

```bash
docker run --rm yubi-bond-engine python -m bond_engine.cli run \
  --input data/sample_workflow.json
```

## Testing and Validation

Run the normal unit, property, integration and differential smoke suite inside
Docker:

```bash
docker build -t yubi-bond-engine .
docker run --rm yubi-bond-engine python -m pytest --cov=src/bond_engine \
  --cov-report=term-missing
```

The repository currently contains 207 automated test cases. The latest complete
Docker run passed 207 tests with 86% total statement coverage.

Run Ruff without changing files:

```bash
docker run --rm yubi-bond-engine python -m ruff check .
docker run --rm yubi-bond-engine python -m ruff format --check .
```

P4 differential validation is separate and does not run during normal startup:

```bash
docker run --rm yubi-bond-engine python -m bond_engine.cli validate \
  --count 5000 --seed 42 --out-dir out
```

This is the full P4 report run. Normal `pytest` and Docker demo execution do not
invoke 5,000 generated differential records.

## Major CLI Commands

```text
demo      Run the sample yield-pricing and analytic-risk workflow
price     Price a bond at an explicit yield
solve     Solve yield-to-maturity from clean or dirty market price
curve     Price a bond with a supplied zero-coupon curve
batch     Process an array of yield or curve requests
bench     Run P7 benchmark sizes
run       Execute the unified P9 JSON workflow
validate  Run P4 QuantLib differential validation
elasticity Reserved P8 API entry; P8 scenarios are available through Python APIs
```

Run `python -m bond_engine.cli --help` inside the container for parser options.

## Known Limitations

- P4 preserves known QuantLib parity classifications and historical accepted
  mismatches; it does not force every convention to match QuantLib.
- Existing P4 reports document ACT_ACT_ICMA stub/reference-period differences,
  THIRTY_360 bond-basis differences, SIMPLE multi-cashflow discounting differences,
  and zero-coupon/ICMA limitations.
- P6 supports continuous, periodic and simple curves. Flat-forward extrapolation
  is not a separate bond-pricing formula and follows the stored curve
  representation.
- P7 uses sequential deterministic processing; no parallel batch engine is implemented.
- P8 scenario APIs are available in Python. A dedicated scenario/elasticity CLI
  workflow is not implemented.
- The `elasticity` CLI subcommand is currently reserved rather than a scenario runner.
- Curve key-rate DV01 is not implemented; P6 provides parallel-shift curve risk.
