"""
Unit tests for Ansible role logic and inventory reconciliation.
Tests cover: inventory build, reconciliation drift detection, health check parsing.
"""
import json
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


class TestHybridInventory(unittest.TestCase):
    """Tests for hybrid_inventory.py dynamic inventory script."""

    def test_inventory_list_structure(self):
        """Inventory output must contain _meta, all, aws, on_prem groups."""
        from ansible.inventory.hybrid_inventory import build_inventory

        inv = build_inventory()
        self.assertIn("all", inv)
        self.assertIn("aws", inv)
        self.assertIn("on_prem", inv)
        self.assertIn("_meta", inv)
        self.assertIn("hostvars", inv["_meta"])

    def test_foreman_demo_nodes_returned_when_no_url(self):
        """When FOREMAN_URL not set, demo nodes should be returned."""
        os.environ.pop("FOREMAN_URL", None)
        from ansible.inventory.hybrid_inventory import get_foreman_nodes

        nodes = get_foreman_nodes()
        self.assertGreater(len(nodes), 0)
        sources = [n["vars"]["source"] for n in nodes]
        self.assertTrue(all(s == "foreman" for s in sources))

    @patch("ansible.inventory.hybrid_inventory.boto3")
    def test_aws_nodes_graceful_degradation(self, mock_boto3):
        """AWS discovery failure should return empty list, not raise."""
        mock_boto3.client.side_effect = Exception("No AWS credentials")
        from ansible.inventory.hybrid_inventory import get_aws_nodes

        result = get_aws_nodes()
        self.assertEqual(result, [])


class TestInventoryReconcile(unittest.TestCase):
    """Tests for inventory_reconcile.py drift detection."""

    def _make_nodes(self, names_ips: dict, source: str):
        from scripts.inventory_reconcile import Node
        return {
            name: Node(hostname=name, source=source, ip=ip, environment="production")
            for name, ip in names_ips.items()
        }

    def test_clean_nodes_no_drift(self):
        from scripts.inventory_reconcile import reconcile

        tf = self._make_nodes({"node-01": "10.0.0.1"}, "terraform")
        ans = self._make_nodes({"node-01": "10.0.0.1"}, "ansible")
        results = reconcile(tf, ans)
        self.assertEqual(len(results), 1)
        self.assertFalse(results[0].drift_detected)

    def test_ip_mismatch_triggers_drift(self):
        from scripts.inventory_reconcile import reconcile

        tf = self._make_nodes({"node-02": "10.0.0.2"}, "terraform")
        ans = self._make_nodes({"node-02": "10.0.0.99"}, "ansible")
        results = reconcile(tf, ans)
        self.assertTrue(results[0].drift_detected)
        self.assertTrue(any("IP mismatch" in r for r in results[0].drift_reasons))

    def test_orphaned_ansible_node_flagged(self):
        from scripts.inventory_reconcile import reconcile

        tf = {}
        ans = self._make_nodes({"orphan-node": "10.0.1.5"}, "ansible")
        results = reconcile(tf, ans)
        self.assertTrue(results[0].drift_detected)
        self.assertTrue(any("NOT in Terraform" in r for r in results[0].drift_reasons))

    def test_unmanaged_terraform_node_flagged(self):
        from scripts.inventory_reconcile import reconcile

        tf = self._make_nodes({"ghost-node": "10.0.1.6"}, "terraform")
        ans = {}
        results = reconcile(tf, ans)
        self.assertTrue(results[0].drift_detected)
        self.assertTrue(any("NOT in Ansible" in r for r in results[0].drift_reasons))

    def test_environment_mismatch_triggers_drift(self):
        from scripts.inventory_reconcile import Node, reconcile

        tf = {"node-03": Node("node-03", "terraform", "10.0.0.3", "production")}
        ans = {"node-03": Node("node-03", "ansible", "10.0.0.3", "staging")}
        results = reconcile(tf, ans)
        self.assertTrue(results[0].drift_detected)
        self.assertTrue(any("Environment mismatch" in r for r in results[0].drift_reasons))


if __name__ == "__main__":
    unittest.main()
