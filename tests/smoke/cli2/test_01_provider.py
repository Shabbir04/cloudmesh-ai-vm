import os
import yaml

from tests.smoke.cli2.cli_step_helper import cli_step, run_cli
from tests.smoke.cli2.banner_signature import banner_signature


@banner_signature
def test_provider_list_and_set(runner, tmp_path):
    """Phase A – verify that the default provider can be listed and selected via CLI.

    The test now relies on the ``default_cloud`` entry from the user's real
    ``clouds.yaml`` configuration rather than parametrising over a static list of
    providers.  This ensures the behaviour matches the user's environment even
    when only a single default cloud is defined.
    """
    # Load the real Cloudmesh configuration to obtain the default cloud.
    real_cfg_path = os.path.expanduser("~/.config/cloudmesh/clouds.yaml")
    with open(real_cfg_path, "r") as f:
        cfg = yaml.safe_load(f) or {}

    default_cloud = cfg.get("default_cloud")
    assert default_cloud, "default_cloud not defined in the Cloudmesh config"

    # Create a temporary config that mirrors the real one but forces the default
    # cloud to the discovered value. This isolates the test from any stray
    # OS_CLOUD environment state.
    import shutil

    tmp_cfg_path = tmp_path / "clouds.yaml"
    shutil.copy(real_cfg_path, tmp_cfg_path)
    # Update the default_cloud field in the temporary file.
    with open(tmp_cfg_path, "r") as f:
        tmp_cfg = yaml.safe_load(f) or {}
    tmp_cfg["default_cloud"] = default_cloud
    with open(tmp_cfg_path, "w") as f:
        yaml.safe_dump(tmp_cfg, f)

    # Provider list – confirm the default provider appears in the output.
    with cli_step(f"Listing providers ({default_cloud})", timer_name="provider_list") as step:
        result = run_cli(str(tmp_cfg_path), runner, "provider", "list")
        step.debug("list output:", result)
    assert result.exit_code == 0
    assert default_cloud.lower() in result.output.lower()

    # Provider set – switch to the default provider.
    with cli_step(f"Setting provider {default_cloud}", timer_name="provider_set") as step:
        result = run_cli(str(tmp_cfg_path), runner, "provider", "set", default_cloud)
        step.debug("set output:", result)
    assert result.exit_code == 0
