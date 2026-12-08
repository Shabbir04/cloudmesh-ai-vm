"""SSH key commands on libcloud providers (``cmx vm key list/upload/delete``).

libcloud's key API is ``list_key_pairs``, ``import_key_pair_from_file``,
``get_key_pair`` and ``delete_key_pair``. EC2 implements it; drivers without
key pairs (GCE, Azure ARM) inherit ``NodeDriver``'s versions, which raise
``NotImplementedError``.

The fake drivers below have *only* those methods (``MagicMock(spec=...)``), so
calls to method names libcloud does not have fail the same way they do on a
real driver.
"""

import hashlib
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from cloudmesh.ai.vm.aws.AwsManager import Provider as AwsProvider
from cloudmesh.ai.vm.azure.AzureManager import Provider as AzureProvider
from cloudmesh.ai.vm.exceptions import ProviderFeatureNotSupported
from cloudmesh.ai.vm.google.GoogleManager import Provider as GoogleProvider

KEY_PAIR_API = [
    "list_key_pairs",
    "get_key_pair",
    "import_key_pair_from_file",
    "delete_key_pair",
]

CONFIG = {
    "clouds": {
        "aws": {
            "access_key": "test-access",
            "secret_key": "test-secret",
            "region": "us-east-1",
        },
        "azure": {
            "tenant_id": "test-tenant",
            "subscription_id": "test-sub",
            "client_id": "test-client",
            "client_secret": "test-secret",
        },
        "google": {
            "project_id": "test-project",
            "service_account_email": "test@example.iam.gserviceaccount.com",
            "private_key": "/path/to/key.json",
        },
    }
}


def _key_name():
    return f"test-key-{uuid.uuid4().hex[:8]}"


def _fingerprint(name):
    digest = hashlib.md5(name.encode()).hexdigest()
    return ":".join(digest[i : i + 2] for i in range(0, len(digest), 2))


def _key_pair(name, fingerprint=None):
    return SimpleNamespace(name=name, fingerprint=fingerprint)


def _driver():
    return MagicMock(spec=KEY_PAIR_API)


def _unsupported_driver():
    """A driver like GCE or Azure ARM: the key-pair methods are not implemented."""
    driver = _driver()
    for method in KEY_PAIR_API:
        getattr(driver, method).side_effect = NotImplementedError(
            "key pairs are not supported by this driver"
        )
    return driver


@pytest.fixture
def aws():
    driver = _driver()
    with patch(
        "cloudmesh.ai.vm.aws.AwsManager.get_driver",
        return_value=MagicMock(return_value=driver),
    ):
        provider = AwsProvider(CONFIG)
    assert provider.driver is driver
    return provider


def test_get_keys_lists_key_pairs(aws):
    names = [_key_name(), _key_name()]
    aws.driver.list_key_pairs.return_value = [
        _key_pair(name, _fingerprint(name)) for name in names
    ]

    assert aws.get_keys() == [
        {"name": name, "fingerprint": _fingerprint(name)} for name in names
    ]


def test_get_keys_without_fingerprint(aws):
    name = _key_name()
    aws.driver.list_key_pairs.return_value = [_key_pair(name)]

    assert aws.get_keys() == [{"name": name, "fingerprint": "N/A"}]


def test_get_keys_error_returns_empty_list(aws):
    aws.driver.list_key_pairs.side_effect = Exception("request failed")

    assert aws.get_keys() == []


def test_upload_key_imports_the_public_key_file(aws, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".ssh").mkdir()
    (tmp_path / ".ssh" / "id_ed25519.pub").write_text("ssh-ed25519 AAAA test\n")
    name = _key_name()

    assert aws.upload_key("~/.ssh/id_ed25519.pub", name) is True
    aws.driver.import_key_pair_from_file.assert_called_once_with(
        name, str(tmp_path / ".ssh" / "id_ed25519.pub")
    )


def test_upload_key_error_returns_false(aws, tmp_path):
    public_key = tmp_path / "id_ed25519.pub"
    public_key.write_text("ssh-ed25519 AAAA test\n")
    aws.driver.import_key_pair_from_file.side_effect = Exception("duplicate key")

    assert aws.upload_key(str(public_key), _key_name()) is False


def test_delete_key_deletes_the_named_key_pair(aws):
    name = _key_name()
    pair = _key_pair(name, _fingerprint(name))
    aws.driver.get_key_pair.return_value = pair
    aws.driver.delete_key_pair.return_value = True

    assert aws.delete_key(name) is True
    aws.driver.get_key_pair.assert_called_once_with(name)
    aws.driver.delete_key_pair.assert_called_once_with(pair)


def test_delete_unknown_key_returns_false(aws):
    aws.driver.get_key_pair.side_effect = Exception("key pair does not exist")

    assert aws.delete_key(_key_name()) is False
    aws.driver.delete_key_pair.assert_not_called()


@pytest.mark.parametrize(
    "provider_class, driver_path",
    [
        (AzureProvider, "cloudmesh.ai.vm.azure.AzureManager.AzureDriver"),
        (GoogleProvider, "cloudmesh.ai.vm.google.GoogleManager.GCEDriver"),
    ],
    ids=["azure", "google"],
)
def test_driver_without_key_pairs_is_not_supported(
    provider_class, driver_path, tmp_path
):
    with patch(driver_path, return_value=_unsupported_driver()):
        provider = provider_class(CONFIG)
    public_key = tmp_path / "id_ed25519.pub"
    public_key.write_text("ssh-ed25519 AAAA test\n")

    with pytest.raises(ProviderFeatureNotSupported):
        provider.get_keys()
    with pytest.raises(ProviderFeatureNotSupported):
        provider.upload_key(str(public_key), _key_name())
    with pytest.raises(ProviderFeatureNotSupported):
        provider.delete_key(_key_name())


def test_cli_key_delete_failure_reports_the_error():
    """``cmx vm key delete`` prints why it failed (it used to hit a NameError)."""
    from click.testing import CliRunner

    from cloudmesh.ai.command.vm import cmx

    name = _key_name()
    provider = MagicMock()
    provider.delete_key.return_value = False
    with patch(
        "cloudmesh.ai.command.key.delete.get_active_provider", return_value=provider
    ):
        result = CliRunner().invoke(cmx, ["vm", "key", "delete", name])

    provider.delete_key.assert_called_once_with(name)
    assert f"Failed to delete key {name}" in result.output
    assert "Unexpected Error" not in result.output
