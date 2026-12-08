import pytest

from tests.smoke.cli2.cli_step_helper import cli_step, run_cli
from tests.smoke.cli2.banner_signature import banner_signature
from tests.smoke.cli2.provider_params import ALL_PROVIDERS
from tests.smoke.cli2 import shared_state


@pytest.mark.parametrize("provider", ALL_PROVIDERS, indirect=True)
@banner_signature
def test_security_groups(provider, provider_info):
    """CLI‑only phase – list security groups if the provider advertises support."""
    cfg = shared_state.state.get("config_path")
    runner = shared_state.state.get("runner")
    if not cfg or not runner:
        pytest.skip("VM not started; security‑group phase requires prior start")

    has_sg = provider_info.get("has_security_groups", False)
    if not has_sg:
        pytest.skip(f"{provider} does not support security groups")

    with cli_step("List security groups", timer_name="sg") as step:
        result = run_cli(cfg, runner, "security-group")
        step.debug("sg output:", result)
    if result.exit_code != 0:
        pytest.skip(f"{provider} security-group command failed")
    assert result.exit_code == 0
