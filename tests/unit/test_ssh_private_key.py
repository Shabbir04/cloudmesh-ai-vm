"""Issue #131: every ``ssh -i`` that cmx runs or prints uses the private key.

``key_path`` in clouds.yaml usually names the public key (``id_ed25519.pub``).
Given that file, ``ssh -i`` refuses it ("bad permissions"), so the login worked
only when the key was also loaded in an ssh-agent. The tests use temporary key
paths and TEST-NET addresses (RFC 5737), never a real key or host.
"""

from unittest.mock import MagicMock, patch

import pytest

from cloudmesh.ai.vm.key_utils import private_key_path
from cloudmesh.ai.vm.openstack.OpenstackManager import OpenstackManager
from tests.utils.ip_synthetic import synthetic_ip


def _identity(ssh_cmd):
    """The file passed to ``ssh -i`` in an ssh command list."""
    return ssh_cmd[ssh_cmd.index("-i") + 1]


def _ok():
    return MagicMock(returncode=0, stdout="ok", stderr="")


# --- the helper -------------------------------------------------------------


def test_private_key_path_strips_pub(tmp_path):
    assert private_key_path(tmp_path / "id_ed25519.pub") == str(tmp_path / "id_ed25519")


def test_private_key_path_keeps_a_private_key(tmp_path):
    assert private_key_path(str(tmp_path / "id_ed25519")) == str(tmp_path / "id_ed25519")


def test_private_key_path_expands_home(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert private_key_path("~/.ssh/id_rsa.pub") == str(tmp_path / ".ssh" / "id_rsa")


# --- OpenStack (Jetstream): cmx vm run, the SSH wait in cmx vm start, login --


@pytest.fixture
def openstack(tmp_path):
    config = {
        "clouds": {
            "test-openstack": {
                "auth_url": "https://example.invalid/v3/",
                "key_path": str(tmp_path / "id_ed25519.pub"),
                "user": "ubuntu",
            }
        }
    }
    return OpenstackManager(config, cloud_name="test-openstack")


def _vm_with_ip(openstack, ip):
    """run_command finds the VM with exists() and its address with info()."""
    return (
        patch.object(openstack, "exists", return_value=True),
        patch.object(openstack, "info", return_value={"FloatingIP": ip}),
    )


def test_openstack_run_command_uses_the_private_key(openstack, tmp_path):
    ip = synthetic_ip("testnet")
    exists, info = _vm_with_ip(openstack, ip)
    with exists, info, patch("subprocess.run", return_value=_ok()) as run:
        assert openstack.run_command("vm1", "uptime") == "ok"

    ssh_cmd = run.call_args.args[0]
    assert _identity(ssh_cmd) == str(tmp_path / "id_ed25519")
    assert f"ubuntu@{ip}" in ssh_cmd


def test_openstack_wait_for_login_uses_the_private_key(openstack, tmp_path):
    """cmx vm start waits for SSH with run_command; with the .pub file it timed out."""
    exists, info = _vm_with_ip(openstack, synthetic_ip("testnet"))
    with exists, info, patch("subprocess.run", return_value=_ok()) as run:
        assert openstack.wait_for_login("vm1", timeout=5) is True

    assert _identity(run.call_args.args[0]) == str(tmp_path / "id_ed25519")


def test_openstack_login_prints_the_private_key(openstack, tmp_path):
    with (
        patch.object(openstack, "_get_floating_ip", return_value=synthetic_ip("testnet")),
        patch.object(openstack, "print") as printed,
    ):
        assert openstack.login("vm1") is True

    hint = printed.call_args.args[0]
    assert f"ssh -i {tmp_path / 'id_ed25519'} " in hint
    assert ".pub" not in hint


# --- libcloud providers (AWS, Azure, Google) and Oracle ---------------------


def test_execute_ssh_command_uses_the_private_key(openstack, tmp_path):
    """CloudBaseManager._execute_ssh_command runs cmx vm run for the libcloud providers and Oracle."""
    with patch("subprocess.run", return_value=_ok()) as run:
        result = openstack._execute_ssh_command(
            synthetic_ip("testnet"), "ubuntu", str(tmp_path / "id_ed25519.pub"), "uptime"
        )

    assert result == "ok"
    assert _identity(run.call_args.args[0]) == str(tmp_path / "id_ed25519")


# --- Chameleon: the hint that cmx vm login prints ---------------------------


def test_chameleon_login_prints_the_private_key(tmp_path):
    from cloudmesh.ai.vm.openstack.ChameleonManager import Provider

    config = {"clouds": {"chameleon": {"site": "kvm@tacc", "key_path": str(tmp_path / "id_ed25519.pub")}}}
    with (
        patch("cloudmesh.ai.vm.openstack.ChameleonManager.chi") as chi,
        patch("cloudmesh.ai.vm.openstack.ChameleonManager.authenticate_chi_from_cloud"),
    ):
        chi.server.get_server.return_value = MagicMock(image_name="CC-Ubuntu24.04")
        provider = Provider(config, cloud_name="chameleon")
        with (
            patch.object(provider, "_get_floating_ip", return_value=synthetic_ip("testnet")),
            patch.object(provider, "print") as printed,
        ):
            assert provider.login("vm1") is True

    hint = printed.call_args.args[0]
    assert f"ssh -i {tmp_path / 'id_ed25519'} " in hint
    assert ".pub" not in hint
