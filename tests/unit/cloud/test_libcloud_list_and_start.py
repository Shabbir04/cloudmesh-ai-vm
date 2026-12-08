"""``cmx vm list`` and ``cmx vm start`` on libcloud clouds (AWS, Azure, Google).

* ``list_instances`` returns the lowercase keys (``name``, ``status``, ``ip``)
  that ``cmx vm list`` reads, so the table shows the VMs instead of ``None``.
* Deleted nodes are left out of ``list_instances`` and ``get_vm``. EC2 keeps a
  deleted instance for about an hour, first as "shutting-down" (libcloud state
  "unknown") and then as "terminated".
* ``start`` returns the VM name, as the other providers do. On AWS it also waits
  until the instance is running (EC2 refuses to stop it before that).
"""

import copy
import uuid
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from cloudmesh.ai.vm.LibcloudManager import LibcloudManager
from cloudmesh.ai.vm.aws.AwsManager import Provider as AwsProvider
from tests.utils.ip_synthetic import synthetic_ip_pair

CONFIG = {
    "clouds": {
        "aws": {
            "access_key": "test-access",
            "secret_key": "test-secret",  # pragma: allowlist secret
            "region": "us-east-1",
        },
    }
}

# EC2 instance status -> the libcloud node state it is reported as.
EC2_STATE = {
    "pending": "pending",
    "running": "running",
    "shutting-down": "unknown",
    "terminated": "terminated",
}


def _vm_name():
    return f"vm-{uuid.uuid4().hex[:8]}"


def _node(name, ec2_status="running"):
    """A fake EC2 node with the attributes libcloud's ``Node`` has."""
    node = MagicMock(spec=["name", "id", "state", "public_ips", "extra"])
    node.name = name
    node.id = f"i-{uuid.uuid4().hex[:12]}"
    node.state = EC2_STATE[ec2_status]
    node.public_ips = [synthetic_ip_pair("testnet")[1]] if ec2_status == "running" else []
    node.extra = {"status": ec2_status}
    return node


@pytest.fixture
def aws():
    driver = MagicMock()
    with patch(
        "cloudmesh.ai.vm.aws.AwsManager.get_driver",
        return_value=MagicMock(return_value=driver),
    ):
        provider = AwsProvider(copy.deepcopy(CONFIG))
    assert provider.driver is driver
    return provider


def test_list_uses_the_keys_cmx_vm_list_reads(aws):
    node = _node(_vm_name())
    aws.driver.list_nodes.return_value = [node]

    assert aws.list_instances() == [{"name": node.name, "ip": node.public_ips[0], "status": "running"}]


@pytest.mark.parametrize("ec2_status", ["shutting-down", "terminated"])
def test_list_leaves_out_deleted_instances(aws, ec2_status):
    running, deleted = _node(_vm_name()), _node(_vm_name(), ec2_status)
    aws.driver.list_nodes.return_value = [running, deleted]

    assert [vm["name"] for vm in aws.list_instances()] == [running.name]


def test_lookup_skips_a_deleted_instance_with_the_same_name(aws):
    name = _vm_name()
    deleted, running = _node(name, "terminated"), _node(name)
    aws.driver.list_nodes.return_value = [deleted, running]

    assert aws.get_vm(name) is running
    aws.stop(name)
    aws.driver.stop_node.assert_called_once_with(running)


def test_a_deleted_instance_does_not_exist(aws):
    node = _node(_vm_name(), "shutting-down")
    aws.driver.list_nodes.return_value = [node]

    assert aws.get_vm(node.name) is None
    assert aws.get_vm(node.id) is None
    assert aws.exists(node.name) is False


@pytest.mark.parametrize(
    "assign_public_ip, address",
    [(True, "public_ips"), (False, "private_ips")],
)
def test_aws_start_waits_until_running_and_returns_the_name(aws, assign_public_ip, address):
    """EC2 refuses to stop an instance that has not reached "running" yet."""
    name = _vm_name()
    image, size = MagicMock(id="ami-123"), MagicMock(id="t3.micro")
    size.name = "t3.micro"
    aws.config["clouds"]["aws"].update({"image": image.id, "size": size.id, "assign_public_ip": assign_public_ip})
    aws.driver.list_nodes.return_value = []
    aws.driver.list_images.return_value = [image]
    aws.driver.list_sizes.return_value = [size]
    node = _node(name, "pending")
    aws.driver.create_node.return_value = node

    assert aws.start(name=name) == name
    aws.driver.wait_until_running.assert_called_once_with([node], wait_period=5, timeout=300, ssh_interface=address)


def _generic_cloud(driver):
    """A LibcloudManager with only the base class code, which Azure and Google use."""

    class GenericCloud(LibcloudManager):
        def _get_driver(self):
            return driver

    config = {"clouds": {"generic": {"image": "test-image", "size": "test-size"}}}
    return GenericCloud(config, cloud_name="generic")


def test_libcloud_start_returns_the_name():
    name = _vm_name()
    image, size = MagicMock(), MagicMock()
    image.name, size.name = "test-image", "test-size"
    driver = MagicMock()
    driver.list_images.return_value = [image]
    driver.list_sizes.return_value = [size]
    driver.create_node.return_value = MagicMock(id=f"node-{uuid.uuid4().hex[:8]}")

    assert _generic_cloud(driver).start(name=name) == name
    driver.create_node.assert_called_once_with(name=name, image=image, size=size)


def test_libcloud_list_leaves_out_terminated_nodes():
    running, terminated = MagicMock(public_ips=[]), MagicMock(public_ips=[])
    running.name, running.state = _vm_name(), "running"
    terminated.name, terminated.state = _vm_name(), "terminated"
    driver = MagicMock()
    driver.list_nodes.return_value = [running, terminated]

    assert [vm["name"] for vm in _generic_cloud(driver).list_instances()] == [running.name]


def test_cmx_vm_list_shows_the_aws_vms(aws):
    """``cmx vm list`` on AWS used to print one row of ``None``."""
    from cloudmesh.ai.command.vm import cmx

    running, deleted = _node(_vm_name()), _node(_vm_name(), "terminated")
    aws.driver.list_nodes.return_value = [running, deleted]
    with patch("cloudmesh.ai.command.vm.list.get_active_provider", return_value=aws):
        result = CliRunner().invoke(cmx, ["vm", "list"])

    assert result.exit_code == 0, result.output
    assert running.name in result.output
    assert running.public_ips[0] in result.output
    assert "running" in result.output
    assert deleted.name not in result.output
