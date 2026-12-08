import shutil
import subprocess
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
import yaml
from cloudmesh.ai.common.dotdict import DotDict
from cloudmesh.ai.common.stopwatch import StopWatch
from cloudmesh.ai.common.io import banner
from pprint import pprint
from cloudmesh.ai.common.util import path_expand

from cloudmesh.ai.vm.factory import factory
from cloudmesh.ai.vm.state_manager import StateManager
from src.cloudmesh.ai.vm.local.LimaManager import Provider as LimaProvider
from src.cloudmesh.ai.vm.local.MultipassManager import Provider as MultipassProvider
from src.cloudmesh.ai.vm.local.VBoxManager import Provider as VBoxProvider
from src.cloudmesh.ai.vm.local.Wsl2Manager import Provider as Wsl2Provider

# Import Providers for registration
from src.cloudmesh.ai.vm.openstack.ChameleonManager import Provider as ChameleonProvider
from src.cloudmesh.ai.vm.openstack.OpenstackManager import OpenstackManager
from tests.smoke.benchmark_helper import save_benchmark


@dataclass
class ProviderTestConfig:
    name: str
    provider_class: Any
    cloud_config: dict[str, Any]
    running_status: str = "Running"
    stopped_status: str = "Stopped"
    connectivity_strategy: str = "run_command"  # run_command, ssh_execute, multipass_exec
    has_shelve: bool = False
    skip_condition: Callable[[], bool] | None = None
    # Custom hooks for provider-specific verification
    custom_verify_key: Callable[[Any, str, str, str], bool] | None = None


# --- Connectivity & Key Verification Strategies ---


def verify_connectivity_run_command(provider, vm_name):
    hostname = provider.run_command(vm_name, "hostname")
    return hostname is not None and "Error" not in hostname


def verify_connectivity_ssh_execute(provider, vm_name, priv_key_path, retries=12, delay=10):
    info = provider.info(vm_name)
    ip = info.get("FloatingIP") or info.get("ip") or info.get("address")
    if not ip:
        return False

    # Retrieve the SSH username (default to ``ubuntu``). This mirrors the original
    # implementation that attempted a few retries before giving up.
    user = provider.get_cloud_config(provider.cloud_name).get("user", "ubuntu")
    for attempt in range(retries):
        hostname = provider._execute_ssh_command(
            ip,
            user,
            priv_key_path,
            "hostname",
        )
        if "SSH Error" not in hostname:
            return True
        if attempt < retries - 1:
            time.sleep(delay)
    return False


# ---------------------------------------------------------------------
# Helper to pretty‑print tables of dictionaries (used for images and flavors)
# ---------------------------------------------------------------------
def _pretty_print_items(
    provider_name: str,
    items: list[dict],
    title_suffix: str,
    explicit_columns: list[str] | None = None,
) -> None:
    """Render ``items`` (a list of dicts) as a Rich table.

    Parameters
    ----------
    provider_name: str
        Name of the provider (e.g. ``multipass``). Used to build the table title.
    items: list[dict]
        The data to display. Each dict represents a row.
    title_suffix: str
        Human readable suffix for the title (e.g. ``"Images"`` or ``"Flavors"``).
    explicit_columns: list[str] | None, optional
        If supplied, these column titles are used verbatim. The corresponding
        dict keys are derived by lower‑casing the titles. When ``None`` the
        function determines the column order automatically: ``name`` first (if
        present) and the rest alphabetically.
    """
    try:
        from cloudmesh.ai.command._shared.ui import render_table

        if not items:
            # Preserve original behaviour of a simple print when no results.
            print(f"No {title_suffix.lower()} returned by provider.get_{title_suffix.lower()}()")
            return

        if explicit_columns:
            # Use the provided column order; map displayed titles to dict keys.
            keys = [col.lower() for col in explicit_columns]
            columns_display = explicit_columns
        else:
            # Determine column order dynamically.
            all_keys: set[str] = set()
            for it in items:
                if isinstance(it, dict):
                    all_keys.update(it.keys())
            ordered_keys: list[str] = []
            if "name" in all_keys:
                ordered_keys.append("name")
                all_keys.remove("name")
            ordered_keys.extend(sorted(all_keys))
            keys = ordered_keys
            columns_display = [col.capitalize() for col in ordered_keys]

        # Build rows respecting the chosen column order.
        rows: list[list] = []
        for it in items:
            row = []
            for key in keys:
                value = it.get(key, "")
                # Render list values as a comma‑separated string for readability.
                if isinstance(value, list):
                    value = ", ".join(str(v) for v in value)
                row.append(value)
            rows.append(row)

        render_table(
            title=f"{provider_name.capitalize()} Provider {title_suffix}",
            columns=columns_display,
            rows=rows,
        )
    except Exception as e:
        # Fallback: raw pprint of the data for debugging.
        print(f"Error rendering {title_suffix.lower()} table: {e}")
        # ``pprint`` is imported at the top of the file, so we can use it directly.
        # This avoids the previous indentation bug where the local alias ``_pprint``
        # was defined inside the ``except`` block but referenced outside of it,
        # leading to an ``UnboundLocalError``.
        pprint(items)


def verify_connectivity_multipass_exec(provider, vm_name):
    # Multipass uses a specific CLI execution
    result = subprocess.run(
        ["multipass", "exec", vm_name, "--", "hostname"],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def verify_key_presence(
    provider,
    vm_name,
    pub_key_path,
    priv_key_path,
    strategy,
    key_name: str | None = None,
) -> bool:
    """Verify that an SSH public key (or its identifying comment) is present.

    Parameters
    ----------
    provider: Any
        The cloud provider instance.
    vm_name: str
        Name of the VM to inspect.
    pub_key_path: str
        Path to the public key file (used when ``key_name`` is ``None``).
    priv_key_path: str
        Path to the private key (unused for the ``multipass_exec`` strategy but required for ``ssh_execute``).
    strategy: str
        One of ``run_command``, ``ssh_execute`` or ``multipass_exec`` determining how the check is performed.
    key_name: str | None, optional
        If provided, the verification searches for the comment ``# <key_name>`` in the ``authorized_keys`` file. This is useful for providers (e.g., ``multipass``) that may already have the same public key uploaded automatically under a different comment.

    Returns
    -------
    bool
        ``True`` if the key (or comment) is detected, ``False`` otherwise.
    """

    # When a specific ``key_name`` is supplied we only need to look for its comment.
    if key_name:
        # Search for the comment that identifies the uploaded key.
        # Using single quotes around the pattern ensures the shell interprets it correctly.
        verify_cmd = f"grep -q '# {key_name}' ~/.ssh/authorized_keys"
    else:
        # Fallback to checking the public key content directly.
        with open(pub_key_path, "r") as f:
            pub_key_content = f.read().strip()
        escaped_key = pub_key_content.replace("'", "'\\''")
        verify_cmd = f"grep -q '{escaped_key}' ~/.ssh/authorized_keys"

    if strategy == "run_command":
        # ``run_command`` returns stdout; ``grep -q`` produces no output on success.
        result = provider.run_command(vm_name, verify_cmd)
        return "Error" not in result

    elif strategy == "ssh_execute":
        info = provider.info(vm_name)
        ip = info.get("FloatingIP") or info.get("ip") or info.get("address")
        user = provider.get_cloud_config(provider.cloud_name).get("user", "ubuntu")
        result = provider._execute_ssh_command(ip, user, priv_key_path, verify_cmd)
        return "SSH Error" not in result

    elif strategy == "multipass_exec":
        result = subprocess.run(
            ["multipass", "exec", vm_name, "--", "bash", "-c", verify_cmd],
            check=False,
            capture_output=True,
        )
        return result.returncode == 0

    return False


# Open the file normally, then pass it to yaml.load with the Loader argument
with open(path_expand("~/.config/cloudmesh/clouds.yaml"), "r", encoding="utf-8") as file:
    data = yaml.load(file, Loader=yaml.FullLoader)

# Now 'data' is a standard Python dictionary
pprint(data)

config = DotDict(data)


def _cloud_value(cloud: str, key: str, default: Any = None) -> Any:
    """Return a value from clouds.yaml, or ``default`` if the cloud or the key is missing.

    ``PROVIDER_CONFIGS`` is built when this module is imported, and ``conftest.py``
    imports it, so a missing field here stopped every smoke test at collection
    (``'DotDict' object has no attribute 'username'``), not only the provider
    that uses it.
    """
    return (config.get("clouds") or {}).get(cloud, {}).get(key, default)


PROVIDER_CONFIGS = [
    ProviderTestConfig(
        name="chameleon",
        provider_class=ChameleonProvider,
        cloud_config={
            "image": _cloud_value("chameleon", "image"),
            "flavor": _cloud_value("chameleon", "flavor"),
            "username": _cloud_value("chameleon", "username", "smoke_test_user"),
            "key_name": _cloud_value("chameleon", "key_name"),
            "key_path": _cloud_value("chameleon", "key_path"),
        },
        running_status="active",
        stopped_status="stopped",
        connectivity_strategy="ssh_execute",
    ),
    ProviderTestConfig(
        name="jetstream",
        provider_class=OpenstackManager,
        cloud_config={
            "image": "Featured-Ubuntu22",
            "flavor": _cloud_value("jetstream", "flavor"),
        },
        running_status="active",
        stopped_status="Stopped",
        connectivity_strategy="run_command",
        skip_condition=lambda: not shutil.which("openstack"),
    ),
    ProviderTestConfig(
        name="lima",
        provider_class=LimaProvider,
        cloud_config={"image": "ubuntu-22.04"},
        running_status="Running",
        stopped_status="Stopped",
        connectivity_strategy="run_command",
    ),
    ProviderTestConfig(
        name="multipass",
        provider_class=MultipassProvider,
        cloud_config={"image": "22.04"},
        running_status="Running",
        stopped_status="Stopped",
        connectivity_strategy="multipass_exec",
        has_shelve=True,
    ),
    ProviderTestConfig(
        name="vbox",
        provider_class=VBoxProvider,
        cloud_config={"image": "ubuntu-22.04"},
        running_status="Running",
        stopped_status="Stopped",
        connectivity_strategy="run_command",
    ),
    ProviderTestConfig(
        name="wsl2",
        provider_class=Wsl2Provider,
        cloud_config={
            "rootfs": "C:\\path\\to\\rootfs.tar",
            "install_dir": "C:\\WSL_Smoke",
            "wsl_username": "smoke_user",
            "host_username": "smoke_host",
        },
        running_status="Running",
        stopped_status="Stopped",
        connectivity_strategy="run_command",
        skip_condition=lambda: not (shutil.which("wsl.exe") or shutil.which("wsl")),
    ),
]

# --- Fixtures ---


def create_temp_config(tmp_path, provider_cfg, pub_key_path=None):
    config_dir = tmp_path / ".config" / "cloudmesh"
    config_dir.mkdir(parents=True)
    config_file = config_dir / "clouds.yaml"
    cloud_config = dict(provider_cfg.cloud_config)
    cloud_config.setdefault("username", "smoke_test_user")

    # If a temporary public key is provided for the test we inject its path
    # into the provider configuration. For Chameleon we also need to set the
    # appropriate username (``user``) used by the provider; other providers do
    # not require a custom username.
    if pub_key_path:
        cloud_config["key_path"] = pub_key_path
        if provider_cfg.name == "chameleon":
            cloud_config["user"] = "cc"

    config_data = {"clouds": {provider_cfg.name: cloud_config}}

    with open(config_file, "w") as f:
        yaml.dump(config_data, f)

    return str(config_file)


# --- Helper function used by both the parametrized test and the Multipass specific test ---
def run_provider_lifecycle(provider_cfg, tmp_path, ssh_key):
    """Execute the full provider lifecycle test for a given ``provider_cfg``.

    This function contains the original body of ``test_provider_lifecycle``.
    It is factored out so that other test modules (e.g. ``tests/smoke/multipass``)
    can invoke the same logic without triggering the ``@pytest.mark.parametrize``
    collection on the imported function.
    """

    banner(f"Running provider lifecycle for {provider_cfg.name}")
    # Clear previous timers to prevent cross-provider pollution
    StopWatch.clear()

    if provider_cfg.skip_condition and provider_cfg.skip_condition():
        pytest.skip(f"Skip condition met for {provider_cfg.name}")

    priv_key_path, pub_key_path = ssh_key

    # Use the helper function to create config instead of a fixture
    temp_config = create_temp_config(tmp_path, provider_cfg, pub_key_path)
    state = StateManager(temp_config)

    # Register and create provider
    factory.register(provider_cfg.name, provider_cfg.provider_class)
    provider = factory.create(provider_cfg.name, state.config)

    # 1. Provider Level Checks
    if hasattr(provider, "check_requirements"):
        with StopWatch.timer(f"{provider_cfg.name}_check_reqs"):
            assert provider.check_requirements() is True

    banner(f"Provider {provider_cfg.name} requirements check completed")

    banner(f"Provider {provider_cfg.name} images")
    with StopWatch.timer(f"{provider_cfg.name}_get_images"):
        images = provider.get_images()
        _pretty_print_items(
            provider_name=provider_cfg.name,
            items=images,
            title_suffix="Images",
            explicit_columns=["Name", "Aliases", "OS", "Release", "Version"],
        )
        assert isinstance(images, list)

    banner(f"Provider {provider_cfg.name} flavors")
    with StopWatch.timer(f"{provider_cfg.name}_get_flavors"):
        flavors = provider.get_flavors()
        _pretty_print_items(
            provider_name=provider_cfg.name,
            items=flavors,
            title_suffix="Flavors",
        )
        assert isinstance(flavors, list)
        assert len(flavors) > 0

    # VM Name generation
    cloud_config = provider.get_cloud_config(provider_cfg.name)
    raw_username = cloud_config.get("username", "user")
    username = raw_username.replace("_", "-")
    vm_name = f"test-{username}-smoke-{uuid.uuid4().hex[:6]}"

    try:
        # 0. Cleanup any stale VM from previous runs
        banner(f"Provider {provider_cfg.name} cleanup of stale VM {vm_name}")
        try:
            provider.delete(vm_name)
        except Exception:
            pass

        # 1. Start VM
        banner(f"Provider {provider_cfg.name} starting VM {vm_name}")
        with StopWatch.timer(f"{provider_cfg.name}_start"):
            print(f"\nStarting VM {vm_name}...")
            provider.start(name=vm_name)

        # Wait for running status
        banner(f"Provider {provider_cfg.name} waiting for VM {vm_name} to reach running status")
        with StopWatch.timer(f"{provider_cfg.name}_wait_running"):
            assert provider.wait_for_status(vm_name, provider_cfg.running_status, timeout=600) is True

        # 2. Connectivity Check
        banner(f"Provider {provider_cfg.name} connectivity check for VM {vm_name}")
        with StopWatch.timer(f"{provider_cfg.name}_connectivity"):
            if provider_cfg.connectivity_strategy == "run_command":
                assert verify_connectivity_run_command(provider, vm_name)
            elif provider_cfg.connectivity_strategy == "ssh_execute":
                assert verify_connectivity_ssh_execute(provider, vm_name, priv_key_path)
            elif provider_cfg.connectivity_strategy == "multipass_exec":
                assert verify_connectivity_multipass_exec(provider, vm_name)
            else:
                pytest.fail(f"Unknown connectivity strategy: {provider_cfg.connectivity_strategy}")

        banner(f"Provider {provider_cfg.name} SSH key management for VM {vm_name}")
        banner(f"Provider {provider_cfg.name} uploading SSH key for VM {vm_name}")
        # 3. SSH Key Management
        with StopWatch.timer(f"{provider_cfg.name}_upload_key"):
            assert provider.upload_key(pub_key_path, "smoke-key", vm_name) is True

        banner(f"Provider {provider_cfg.name} verifying SSH key presence for VM {vm_name}")
        with StopWatch.timer(f"{provider_cfg.name}_verify_key"):
            assert (
                verify_key_presence(
                    provider,
                    vm_name,
                    pub_key_path,
                    priv_key_path,
                    provider_cfg.connectivity_strategy,
                )
                is True
            )

        banner(f"Provider {provider_cfg.name} deleting SSH key for VM {vm_name}")
        with StopWatch.timer(f"{provider_cfg.name}_delete_key"):
            assert provider.delete_key("smoke-key", vm_name) is True

        banner(f"Provider {provider_cfg.name} verifying SSH key deletion for VM {vm_name}")
        with StopWatch.timer(f"{provider_cfg.name}_verify_key_deleted"):
            # We check that the key is NOT present
            assert not verify_key_presence(
                provider,
                vm_name,
                pub_key_path,
                priv_key_path,
                provider_cfg.connectivity_strategy,
            )

        # 4. Provider-specific features (e.g. Shelve)
        banner(f"Provider {provider_cfg.name} testing provider-specific features for VM {vm_name}")
        if provider_cfg.has_shelve:
            with StopWatch.timer(f"{provider_cfg.name}_shelve"):
                assert provider.shelve(vm_name) is True
                assert provider.wait_for_status(vm_name, provider_cfg.stopped_status, timeout=60) is True
            with StopWatch.timer(f"{provider_cfg.name}_unshelve"):
                assert provider.unshelve(vm_name) is True
                assert provider.wait_for_status(vm_name, provider_cfg.running_status, timeout=60) is True

        # 5. Info and List
        banner(f"Provider {provider_cfg.name} retrieving VM info for VM {vm_name}")
        with StopWatch.timer(f"{provider_cfg.name}_info"):
            info = provider.info(vm_name)
            assert info is not None
        banner(f"Provider {provider_cfg.name} listing VMs")
        with StopWatch.timer(f"{provider_cfg.name}_list"):
            vms = provider.list()
            assert any(vm.get("name") == vm_name for vm in vms)

        # 6. Stop and Delete
        with StopWatch.timer(f"{provider_cfg.name}_stop"):
            assert provider.stop(vm_name) is True
            assert provider.wait_for_status(vm_name, provider_cfg.stopped_status, timeout=600) is True

        banner(f"Provider {provider_cfg.name} deleting VM {vm_name}")
        with StopWatch.timer(f"{provider_cfg.name}_delete"):
            assert provider.delete(vm_name) is True
            vms = provider.list()
            assert not any(vm.get("name") == vm_name for vm in vms)

        print(f"\nSmoke test for {provider_cfg.name} passed successfully!")

        # Print benchmark results to console
        banner(f"BENCHMARK RESULTS: {provider_cfg.name}")
        for timer_name in StopWatch.keys():
            if timer_name.startswith(provider_cfg.name):
                print(f"{timer_name}: {StopWatch.get(timer_name)}")
        print()

        # Verify that all timers recorded during the test have a defined value.
        # The StopWatch class returns the string "undefined" for timers that were
        # never stopped or whose elapsed time could not be calculated. If any such
        # timers exist we report them and fail the test, because missing timer values
        # indicate that parts of the benchmark were not measured correctly.
        banner(f"Provider {provider_cfg.name} checking for undefined timers")
        missing_timers = [t for t in StopWatch.keys() if StopWatch.get(t) == "undefined"]
        if missing_timers:
            # Print a warning with the list of timers that failed to record a value.
            print("\nWARNING: The following timers have undefined values:")
            for tm in missing_timers:
                print(f" - {tm}")
            # Fail the test to surface the issue.
            assert False, f"Timers missing values: {missing_timers}"

        banner(f"Provider {provider_cfg.name} performing cleanup for VM {vm_name}")
    finally:
        save_benchmark(tag=f"{provider_cfg.name}-smoke", config_path=temp_config)
        try:
            if provider.exists(vm_name):
                provider.delete(vm_name)
        except Exception:
            pass
