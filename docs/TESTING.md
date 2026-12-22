# Testing and release gates

Tests run through the Factory pipe (heavyq + pytest from `APP` with `APP` on
the path). There is no local test-selection or batch runner in this
repository; the pipe chooses and runs the files.

## Install

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r APP/requirements/requirements-dev.txt
node --version
```

JavaScript syntax checks need Node on `PATH`. Browser tests need a local
Chromium/Playwright install; the pipe host provides it.

CAT1 provenance tests need pristine external inputs named by
`CAT1_OVERLAY_ROOT`, `CAT1_AUTHORITY_ROOT`, and `CAT1_BASELINE_ROOT`; the
conftest explicitly skips those checks when the inputs are absent.

## CI gates

- `ci-fast` (`.github/workflows/ci-fast.yml`) runs source verification,
  JavaScript syntax and JSON schema validation via `ci/run_tier.py`. It runs no pytest.
- The public test mirror (`.github/workflows/test-shards.yml`) runs the
  qualified `APP/tests/` files in shards planned by `ci/public_test_plan.py`.
- The CI contract tests that used to live in `ci/tests/` now live in
  `APP/tests/` as `test_ci_*.py` and run with the rest of the suite.
- Every test file needs one row in `APP/tests/WHY.tsv`: the file, what it guards, and the rule or code it comes from. CI refuses a test file without one.
