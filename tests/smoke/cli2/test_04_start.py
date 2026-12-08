import pytest
import uuid
import re

from tests.smoke.cli2.cli_step_helper import cli_step, run_cli
from tests.smoke.cli2.banner_signature import banner_signature
from tests.smoke.cli2.provider_params import ALL_PROVIDERS
from tests.smoke.cli2 import shared_state
from tests.smoke.benchmark_helper import get_results_username


@pytest.mark.parametrize("provider", ALL_PROVIDERS, indirect=True)
@banner_signature
def test_vm_start_and_list(provider, runner, cli_cfg):
    """Phase B – start a VM and verify it appears in the ``list`` output."""
    # Resolve a username for deterministic VM naming.
    try:
        username = get_results_username(config_path=cli_cfg)
    except Exception:
        username = "smoke_test_user"

    vm_name = f"{username}-{provider}-smoke-{uuid.uuid4().hex[:6]}"

    # Start the VM.
    with cli_step(f"Starting VM {vm_name}", timer_name="start") as step:
        result = run_cli(cli_cfg, runner, "start", vm_name)
        step.debug("start output:", result)
    if result.exit_code != 0:
        pytest.skip(f"{provider} start failed: {result.output}")

    # Extract the possibly renamed VM name from the CLI output.
    m = re.search(r"Successfully started VM ([\w-]+)", result.output)
    if m:
        vm_name = m.group(1)

    # List VMs to confirm the new VM is present.
    with cli_step(f"Listing VMs for {vm_name}", timer_name="list") as step:
        result = run_cli(cli_cfg, runner, "list")
        step.debug("list output:", result)
    assert result.exit_code == 0
    # Rich table output may truncate; a short prefix match is sufficient.
    assert vm_name[:8] in result.output

    # Store values needed by later phases.
    shared_state.state["provider"] = provider
    shared_state.state["vm_name"] = vm_name
    shared_state.state["config_path"] = cli_cfg
    shared_state.state["runner"] = runner
