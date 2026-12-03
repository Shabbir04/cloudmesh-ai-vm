"""cmx vm delete and cmx vm ip release must release the floating IP on OpenStack (Jetstream).

``release_floating_ip`` read ``node.public_ips``, a libcloud attribute that
openstacksdk servers do not have, and then called network methods that do not
exist in openstacksdk (``find_floating_ip``, ``delete_floating_ip``). So it
released nothing, and every deleted VM left its floating IP allocated in the
project. The floating IPs are now found through the server's ports. The tests
use TEST-NET addresses (RFC 5737), never a real IP.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest

from cloudmesh.ai.vm.openstack.OpenstackManager import OpenstackManager
from tests.utils.ip_synthetic import synthetic_ip

CONFIG = {"clouds": {"test-openstack": {"auth_url": "https://example.invalid/v3/"}}}


@pytest.fixture
def provider():
    return OpenstackManager(CONFIG, cloud_name="test-openstack")


def _cloud(ports_with_fips):
    """A mocked openstacksdk connection: a server whose ports carry the given floating IPs.

    ``ports_with_fips`` maps a port id to the floating IP addresses on that port.
    """
    conn = MagicMock()
    server = SimpleNamespace(id="server-1", name="vm1")
    ports = [SimpleNamespace(id=port_id) for port_id in ports_with_fips]
    fips = {
        port_id: [SimpleNamespace(id=f"fip-{address}", floating_ip_address=address) for address in addresses]
        for port_id, addresses in ports_with_fips.items()
    }
    conn.network.ports.side_effect = lambda device_id: ports if device_id == server.id else []
    conn.network.ips.side_effect = lambda port_id: fips.get(port_id, [])
    return conn, server, fips


def test_release_deletes_the_floating_ip_of_the_server(provider):
    address = synthetic_ip("testnet")
    conn, server, fips = _cloud({"port-1": [address]})

    with (
        patch.object(provider, "_get_sdk_conn", return_value=conn),
        patch.object(provider, "_find_node", return_value=server),
    ):
        assert provider.release_floating_ip("vm1") is True

    conn.network.delete_ip.assert_called_once_with(fips["port-1"][0])
    conn.network.update_ip.assert_not_called()


def test_release_finds_the_floating_ip_on_any_port(provider):
    address = synthetic_ip("testnet")
    conn, server, fips = _cloud({"port-1": [], "port-2": [address]})

    with (
        patch.object(provider, "_get_sdk_conn", return_value=conn),
        patch.object(provider, "_find_node", return_value=server),
    ):
        assert provider.release_floating_ip("vm1") is True

    conn.network.delete_ip.assert_called_once_with(fips["port-2"][0])


def test_release_without_releasing_the_allocation_only_detaches(provider):
    conn, server, fips = _cloud({"port-1": [synthetic_ip("testnet")]})

    with (
        patch.object(provider, "_get_sdk_conn", return_value=conn),
        patch.object(provider, "_find_node", return_value=server),
    ):
        assert provider.release_floating_ip("vm1", release_allocation=False) is True

    conn.network.update_ip.assert_called_once_with(fips["port-1"][0], port_id=None)
    conn.network.delete_ip.assert_not_called()


def test_release_without_a_floating_ip_releases_nothing(provider):
    conn, server, _ = _cloud({"port-1": []})

    with (
        patch.object(provider, "_get_sdk_conn", return_value=conn),
        patch.object(provider, "_find_node", return_value=server),
    ):
        assert provider.release_floating_ip("vm1") is False

    conn.network.delete_ip.assert_not_called()


def test_release_of_an_unknown_vm_releases_nothing(provider):
    conn = MagicMock()

    with (
        patch.object(provider, "_get_sdk_conn", return_value=conn),
        patch.object(provider, "_find_node", return_value=None),
    ):
        assert provider.release_floating_ip("missing-vm") is False

    conn.network.delete_ip.assert_not_called()


def test_delete_releases_the_floating_ip_before_deleting_the_server(provider):
    conn, server, fips = _cloud({"port-1": [synthetic_ip("testnet")]})

    with (
        patch.object(provider, "_get_sdk_conn", return_value=conn),
        patch.object(provider, "_find_node", return_value=server),
        patch.object(provider, "exists", return_value=True),
    ):
        assert provider.delete("vm1") is True

    # the IP is released while the server's port still exists, then the server is deleted
    order = [c for c in conn.mock_calls if c[0] in ("network.delete_ip", "compute.delete_server")]
    assert order == [call.network.delete_ip(fips["port-1"][0]), call.compute.delete_server(server)]
