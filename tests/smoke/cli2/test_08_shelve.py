import pytest

from tests.smoke.cli2.cli_step_helper import cli_step, run_cli
from tests.smoke.cli2.banner_signature import banner_signature
from tests.smoke.cli2.provider_params import ALL_PROVIDERS
from tests.smoke.cli2 import shared_state


@pytest.mark.parametrize("provider", ALL_PROVIDERS, indirect=True)
@banner_signature
def test_shelve_unshelve(provider, provider_info):
    """Phase D – shelve and unshelve the VM if the provider supports it."""
    cfg = shared_state.state.get("config_path")
    runner = shared_state.state.get("runner")
    vm_name = shared_state.state.get("vm_name")
    if not cfg or not runner or not vm_name:
        pytest.skip("VM not started; shelve phase requires a running VM")

    has_shelve = provider_info.get("has_shelve", False)
    if not has_shelve:
        pytest.skip(f"{provider} does not support shelve")

    # Shelve
    with cli_step("Shelve VM", timer_name="shelve") as step:
        result = run_cli(cfg, runner, "shelve", vm_name)
        step.debug("shelve output:", result)
    assert result.exit_code == 0

    # Unshelve
    with cli_step("Unshelve VM", timer_name="unshelve") as step:
        result = run_cli(cfg, runner, "unshelve", vm_name)
        step.debug("unshelve output:", result)
    assert result.exit_code == 0
