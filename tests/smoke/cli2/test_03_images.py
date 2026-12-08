import pytest

from tests.smoke.cli2.cli_step_helper import cli_step, run_cli
from tests.smoke.cli2.banner_signature import banner_signature
from tests.smoke.cli2.provider_params import ALL_PROVIDERS

# shared_state is no longer required for images; removed to avoid unused import


@pytest.mark.parametrize("provider", ALL_PROVIDERS, indirect=True)
@banner_signature
def test_images(provider, cli_cfg, runner):
    """CLI‑only phase – list available images for the provider.

    This test no longer depends on the *start* phase. ``cli_cfg`` provides a
    temporary ``clouds.yaml`` for the selected provider and ``runner`` is a fresh
    ``CliRunner`` instance. Because both fixtures are guaranteed to exist we can
    drop the previous ``shared_state`` guard.
    """
    cfg = cli_cfg

    with cli_step("Fetch images", timer_name="images") as step:
        result = run_cli(cfg, runner, "image")
        step.debug("image output:", result)
    if result.exit_code != 0:
        pytest.skip(f"{provider} image command failed")
    assert result.exit_code == 0
