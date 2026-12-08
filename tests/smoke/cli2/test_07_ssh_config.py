import pytest

from tests.smoke.cli2.cli_step_helper import cli_step, run_cli
from tests.smoke.cli2.banner_signature import banner_signature
from tests.smoke.cli2.provider_params import ALL_PROVIDERS
from tests.smoke.cli2 import shared_state


@pytest.mark.parametrize("provider", ALL_PROVIDERS, indirect=True)
@banner_signature
def test_ssh_config(provider):
    """CLI‑only phase – fetch the generated SSH config for the provider."""
    cfg = shared_state.state.get("config_path")
    runner = shared_state.state.get("runner")
    if not cfg or not runner:
        pytest.skip("VM not started; ssh‑config phase requires prior start")

    with cli_step("Fetch ssh-config", timer_name="ssh_config") as step:
        result = run_cli(cfg, runner, "ssh-config")
        step.debug("ssh-config output:", result)
    assert result.exit_code == 0
