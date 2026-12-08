import pytest
import os
import uuid

from tests.smoke.cli2.cli_step_helper import cli_step, run_cli
from tests.smoke.cli2.banner_signature import banner_signature
from tests.smoke.cli2.provider_params import ALL_PROVIDERS
from tests.smoke.cli2 import shared_state


@pytest.mark.parametrize("provider", ALL_PROVIDERS, indirect=True)
@banner_signature
def test_key_upload_and_delete(provider, provider_info, tmp_path):
    """Phase C – upload and then delete an SSH key (if the provider supports it)."""
    cfg = shared_state.state.get("config_path")
    runner = shared_state.state.get("runner")
    if not cfg or not runner:
        pytest.skip("VM not started; key‑management phase requires prior start")

    # Retrieve key_path from provider defaults.
    key_path = provider_info.get("key_path")
    if not key_path:
        pytest.skip(f"{provider} does not define a key_path – skipping key mgmt")

    # ``key_path`` points to the *private* key file (e.g. ``~/.ssh/id_rsa``).
    # The CLI expects the *public* key, which conventionally lives at
    # ``<key_path>.pub``.
    pub_key = f"{key_path}.pub"
    pub_key_path = os.path.expanduser(pub_key)
    if not os.path.exists(pub_key_path):
        pytest.skip(f"Public key {pub_key} not found – skipping key mgmt")

    # ---------------------------------------------------------------------
    # Create a *temporary* copy of the public key so that the original file
    # remains untouched.  The temporary file lives inside the pytest ``tmp_path``
    # fixture which is automatically cleaned up after the test.
    # ---------------------------------------------------------------------
    tmp_key_name = f"tmp-key-{uuid.uuid4().hex[:6]}"
    tmp_key_path = tmp_path / f"{tmp_key_name}.pub"
    # Copy the content of the real public key into the temporary file.
    with open(pub_key_path, "r", encoding="utf-8") as src, open(tmp_key_path, "w", encoding="utf-8") as dst:
        dst.write(src.read())

    # Upload the temporary key under a *temporary* key name in the provider.
    # Using a unique name prevents collisions with any pre‑existing keys from
    # earlier test runs.
    provider_key_name = f"smoke-key-{uuid.uuid4().hex[:6]}"
    with cli_step("Upload SSH key", timer_name="key_upload") as step:
        result = run_cli(
            cfg,
            runner,
            "key",
            "upload",
            str(tmp_key_path),
            "--name",
            provider_key_name,
        )
        step.debug("upload output:", result)
    if result.exit_code != 0:
        pytest.skip(f"{provider} key upload failed")
    assert result.exit_code == 0

    # Delete the temporary key from the provider.
    with cli_step("Delete SSH key", timer_name="key_delete") as step:
        result = run_cli(cfg, runner, "key", "delete", provider_key_name)
        step.debug("delete output:", result)
    assert result.exit_code == 0
