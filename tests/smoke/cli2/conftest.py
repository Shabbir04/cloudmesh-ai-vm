"""Common fixtures for the ``cli2`` smoke‑test suite.

The fixtures defined here are used by every phase file.  ``runner`` provides a
``CliRunner`` instance, and ``cli_cfg`` creates a temporary ``clouds.yaml`` that
contains only the minimal configuration for the provider being exercised.
"""

import os
import pytest
from click.testing import CliRunner

from .cli_step_helper import setup_cli_config
from .provider_params import PROVIDER_DEFAULTS, provider_config

# ---------------------------------------------------------------------------
# Global test environment – make output deterministic for CI.
# ---------------------------------------------------------------------------
os.environ["TERM"] = "dumb"

# Export a convenient list of all providers for parametrization.
ALL_PROVIDERS = list(PROVIDER_DEFAULTS.keys())


@pytest.fixture
def runner():
    """Provide a fresh :class:`click.testing.CliRunner` for each test."""
    return CliRunner()


@pytest.fixture
def provider(request):
    """Indirect fixture that simply returns the provider name supplied by the param.

    Test modules use ``@pytest.mark.parametrize("provider", ALL_PROVIDERS, indirect=True)``
    and then request the ``provider`` fixture to obtain the string value.
    """
    return request.param


def _provider_config_or_skip(provider):
    """Return ``provider_config(provider)``, or skip if its clouds.yaml entry is missing."""
    cfg = provider_config(provider)
    if cfg is None:
        pytest.skip(f"{provider}: no '{provider}' entry in ~/.config/cloudmesh/clouds.yaml")
    return cfg


@pytest.fixture
def cli_cfg(tmp_path_factory, provider):
    """Create a temporary ``clouds.yaml`` for the given ``provider``.

    The fixture removes internal ``has_*`` flags before writing the yaml file.
    The session scope ensures the temporary config persists across all phase
    tests for a particular provider.
    """
    cfg = _provider_config_or_skip(provider)
    yaml_cfg = {k: v for k, v in cfg.items() if not k.startswith("has_")}
    temp_dir = tmp_path_factory.mktemp(f"cli2_{provider}")
    return setup_cli_config(temp_dir, provider, yaml_cfg)


@pytest.fixture
def provider_info(provider):
    """Expose the full configuration dictionary for the given provider."""
    return _provider_config_or_skip(provider)
