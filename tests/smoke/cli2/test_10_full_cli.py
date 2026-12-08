"""Driver module that imports all numbered phase files in order.

Running this file (`pytest -q -vv -s tests/smoke/cli2/test_10_full_cli.py`) will
execute the complete CLI smoke‑test lifecycle for each provider, respecting the
desired ordering (provider list → images → flavors → start → key‑mgmt →
security‑group → ssh‑config → shelve → cleanup).
"""

import importlib

_MODULES_IN_ORDER = [
    "tests.smoke.cli2.test_01_provider",
    # Images and flavors no longer depend on the VM being started, so they can run
    # before the start phase.  Ordering them earlier also mirrors a more natural
    # provider‑capability check (list images → list flavors) prior to VM lifecycle.
    "tests.smoke.cli2.test_02_images",
    "tests.smoke.cli2.test_03_flavors",
    "tests.smoke.cli2.test_04_start",
    "tests.smoke.cli2.test_05_key_mgmt",
    "tests.smoke.cli2.test_06_security_group",
    "tests.smoke.cli2.test_07_ssh_config",
    "tests.smoke.cli2.test_08_shelve",
    "tests.smoke.cli2.test_09_cleanup",
]

for _mod in _MODULES_IN_ORDER:
    importlib.import_module(_mod)
