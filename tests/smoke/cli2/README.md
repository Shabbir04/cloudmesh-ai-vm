# CLI2 Smoke‑Test Suite (Detailed README)

## Project Description
The `cli2` directory provides a lightweight smoke‑test suite that validates the
Cloudmesh AI VM command‑line interface (`cmx vm …`) using **only** CLI commands.
Each test module represents a lifecycle phase (A‑E) and is prefixed with a two‑digit
number to enforce execution order. The suite is intended for continuous‑integration
pipelines and quick sanity checks of cloud providers.

## Quick Start
Run the full CLI‑2 suite:

```bash
PYTHONPATH=. pytest -q -vv -s tests/smoke/cli2
```

Or execute the driver module that imports the numbered phases in the correct order:

```bash
PYTHONPATH=. pytest -q -vv -s tests/smoke/cli2/test_10_full_cli.py
```

## Prerequisites
* Python 3.12 (or the version specified in `pyproject.toml`).
* Install the package in editable mode: `pip install -e .`.
* `pytest` (installed via the repository `requirements.txt`).
* A valid `~/.config/cloudmesh/clouds.yaml`. The test suite creates a temporary
  configuration for each provider; the only required entry is the provider name.

## Overview of Test Phases
| Phase | File | Description |
|-------|------|-------------|
| **A** | `test_01_a_provider.py` | Verify `provider list` and `provider set`. |
| **B** | `test_02_b_start.py` | Start a VM, capture its name, and ensure it appears in `list`. |
| **C** | `test_05_c_key_mgmt.py` | Upload and delete an SSH key (if `has_key`). |
| **D** | `test_03_f_images.py` | List available images for the provider. |
| **E** | `test_04_g_flavors.py` | List available hardware flavors. |
| **F** | `test_06_h_security_group.py` | List security groups (if `has_security_groups`). |
| **G** | `test_07_i_ssh_config.py` | Generate the SSH config for the provider. |
| **H** | `test_08_d_shelve.py` | Shelve and unshelve the VM (if `has_shelve`). |
| **I** | `test_09_e_cleanup.py` | Stop and delete the VM, then write benchmark data. |
| **J** | `test_zz_benchmark.py` | Persist the final benchmark payload. |
 | **Driver** | `test_10_full_cli.py` | Imports the modules above in order; running this file executes the full lifecycle for each provider. |

## Running Individual Phases
Target a single phase file:

```bash
# Phase A – provider handling
pytest -q -vv -s tests/smoke/cli2/test_01_a_provider.py

# Phase B – start VM
pytest -q -vv -s tests/smoke/cli2/test_02_b_start.py
```

Or a specific test function (many tests are parametrised by provider):

```bash
# Run the “start” test for the `multipass` provider only
 pytest -q -vv -s tests/smoke/cli2/test_02_b_start.py::test_vm_start_and_list[multipass]
```

Filter by name pattern with `-k`:

```bash
# All key‑management tests (Phase C)
pytest -q -vv -s -k key_mgmt
```

## Appendix – Pytest command‑line options
The most common flag combination is `-q -vv -s`:

* `-q` – quiet mode, prints a single character per test.
* `-vv` – very verbose, shows the full test name, fixture setup/teardown and any `print` statements.
* `-s` – disables output capture so banners and debugging prints appear immediately.

## Verbose Output (`-vv`)
Adding `-vv` (in addition to `-q -s`) gives you:

* The banner printed by `@banner_signature` (file, line, test name).
* Full tracebacks on failures.
* Timing information from `StopWatch` (used by `cli_step`).
* Debug output from `CliStep` when a step fails.

## Adding a New Provider
1. Edit `tests/smoke/cli2/provider_params.py` and add an entry to `PROVIDER_DEFAULTS`
   with any required keys (e.g. `image`, `flavor`, `key_path`) and capability flags (`has_key`, `has_shelve`, `has_security_groups`).
2. The `ALL_PROVIDERS` list is derived automatically; no further changes are needed.
3. If the provider needs credentials or values that differ per user (for example
   AWS access keys and AMI ids), add its name to `FROM_CLOUDS_YAML` instead of
   putting them in `PROVIDER_DEFAULTS`. Its entry from `~/.config/cloudmesh/clouds.yaml`
   is then used, and its tests are skipped if that entry is missing.

## AWS
The AMI, instance type, region, key pair, network and access keys come from the
`aws` entry in `~/.config/cloudmesh/clouds.yaml`. The test starts one instance
of that type and deletes it at the end.

```bash
.venv/bin/pytest --import-mode=append --confcutdir=tests/smoke/cli2 -k aws tests/smoke/cli2
```

* `--import-mode=append`: the repository root contains a `libcloud/` stub package.
  With `PYTHONPATH=.` or `python -m pytest` it is imported instead of the real
  apache-libcloud, and AWS gets a dummy driver that never contacts EC2.
  `.venv/bin/pytest` with `--import-mode=append` puts the repository root last on
  `sys.path`, so the real library is used.
* `--confcutdir=tests/smoke/cli2`: loads only this directory's `conftest.py`. The
  parent `tests/smoke/conftest.py` deletes every VM named `*smoke-*` or `test-*`
  on all providers at the end of the session.

## Adding a New Phase
1. Create a new file named `<NN>_<description>.py` where `<NN>` is the next unused number (e.g., `11_test_new_feature.py`).
2. Implement one or more test functions using the existing fixtures (`provider`, `runner`, `cli_cfg`, `provider_info`, `shared_state`).
3. Import the module in `tests/smoke/cli2/10_test_full_cli.py` at the desired position in `_MODULES_IN_ORDER`.
4. Update the *Overview of Test Phases* table in this README.

## Adding New Tests Within an Existing Phase
When extending a phase file:

* Keep the `@banner_signature` decorator on each test function – it prints a helpful header.
* Use the `cli_step` context manager (or the `run_cli` helper) to execute a command and time it. Example:

```python
@banner_signature
def test_my_check(provider, runner, cli_cfg):
    with cli_step("My check", timer_name="my_check") as step:
        result = run_cli(cli_cfg, runner, "my", "command")
        step.debug("my command output:", result)
    assert result.exit_code == 0
```

* If a feature is optional, guard the test with the appropriate flag from `provider_info` and call `pytest.skip()` when not supported.

## Troubleshooting
* **Import errors** – Run pytest from the repository root (or add the root to `PYTHONPATH`).
* **Missing provider** – If a cloud is not listed in `clouds.yaml`, the parametrised tests will be skipped with a clear message.
* **Key‑management tests failing** – Ensure the provider’s `key_path` points to a valid private key and that the corresponding public key (`*.pub`) exists. Tests will skip automatically if the file is missing.
* **Shelve tests failing** – Only providers with `has_shelve=True` run the `shelve/unshelve` phase; others are skipped.
* **Banner not displayed** – The `-s` flag disables pytest’s stdout capture; omit it and the banner will not appear.
* **Environment variable `TERM`** – The `conftest.py` fixture forces a `dumb` terminal for CI stability. Override the variable locally if you need a real terminal width.

## Benchmark Output
Phase I (`test_zz_benchmark.py`) writes timing information collected by `StopWatch`
to JSON and human‑readable files via `tests/smoke/benchmark_helper.py`. The results
are stored in the `cloudmesh-ai-vm-results` repository.

## Coding Style
All strings use double quotes (`\"`). Run `black` and `ruff` before committing.

---

*This README mirrors the structure of `tests/smoke/api2/README.md` while reflecting the specifics of the CLI‑only smoke‑test suite.*
