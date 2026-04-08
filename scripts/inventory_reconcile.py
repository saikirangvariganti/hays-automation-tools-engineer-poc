#!/usr/bin/env python3
"""
Cross-environment inventory reconciliation.
Compares Terraform state with live Ansible inventory to detect
configuration drift, orphaned nodes, and unmanaged instances.

Usage:
    python scripts/inventory_reconcile.py --tf-state terraform/terraform.tfstate
"""
import argparse
import json
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Node:
    hostname: str
    source: str  # "terraform" | "ansible" | "both"
    ip: Optional[str] = None
    environment: Optional[str] = None
    managed: bool = True
    drift_detected: bool = False
    drift_reasons: list[str] = field(default_factory=list)


def load_terraform_nodes(state_file: str) -> dict[str, Node]:
    """Parse Terraform state for managed EC2/compute resources."""
    nodes: dict[str, Node] = {}
    try:
        with open(state_file) as f:
            state = json.load(f)

        for resource in state.get("resources", []):
            if resource.get("type") not in ("aws_instance", "vsphere_virtual_machine"):
                continue
            for instance in resource.get("instances", []):
                attrs = instance.get("attributes", {})
                hostname = attrs.get("private_dns") or attrs.get("id", "unknown")
                ip = attrs.get("private_ip") or attrs.get("default_ip_address")
                env = next(
                    (t["value"] for t in attrs.get("tags", []) if t.get("key") == "Environment"),
                    "unknown",
                )
                nodes[hostname] = Node(
                    hostname=hostname,
                    source="terraform",
                    ip=ip,
                    environment=env,
                )
    except FileNotFoundError:
        print(f"[reconcile] WARNING: Terraform state file not found: {state_file}", file=sys.stderr)
    except json.JSONDecodeError as exc:
        print(f"[reconcile] ERROR: Failed to parse Terraform state: {exc}", file=sys.stderr)
    return nodes


def load_ansible_nodes(inventory_script: str) -> dict[str, Node]:
    """Load nodes from dynamic Ansible inventory."""
    nodes: dict[str, Node] = {}
    try:
        result = subprocess.run(
            ["python", inventory_script, "--list"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            print(f"[reconcile] Inventory script error: {result.stderr}", file=sys.stderr)
            return nodes

        inv = json.loads(result.stdout)
        hostvars = inv.get("_meta", {}).get("hostvars", {})

        for hostname, vars_ in hostvars.items():
            nodes[hostname] = Node(
                hostname=hostname,
                source="ansible",
                ip=vars_.get("ansible_host"),
                environment=vars_.get("environment"),
            )
    except Exception as exc:
        print(f"[reconcile] Ansible inventory load failed: {exc}", file=sys.stderr)
    return nodes


def reconcile(tf_nodes: dict[str, Node], ansible_nodes: dict[str, Node]) -> list[Node]:
    """
    Compare Terraform state vs Ansible inventory.
    Returns list of nodes with drift/orphan status.
    """
    all_hostnames = set(tf_nodes) | set(ansible_nodes)
    results = []

    for hostname in sorted(all_hostnames):
        in_tf = hostname in tf_nodes
        in_ansible = hostname in ansible_nodes

        if in_tf and in_ansible:
            node = tf_nodes[hostname]
            node.source = "both"
            ansible_node = ansible_nodes[hostname]

            # Check IP consistency
            if node.ip and ansible_node.ip and node.ip != ansible_node.ip:
                node.drift_detected = True
                node.drift_reasons.append(
                    f"IP mismatch: TF={node.ip} vs Ansible={ansible_node.ip}"
                )

            # Check environment tag consistency
            if node.environment and ansible_node.environment:
                if node.environment != ansible_node.environment:
                    node.drift_detected = True
                    node.drift_reasons.append(
                        f"Environment mismatch: TF={node.environment} vs Ansible={ansible_node.environment}"
                    )

        elif in_tf and not in_ansible:
            node = tf_nodes[hostname]
            node.drift_detected = True
            node.drift_reasons.append("Node in Terraform state but NOT in Ansible inventory — unmanaged")

        else:  # in_ansible and not in_tf
            node = ansible_nodes[hostname]
            node.drift_detected = True
            node.drift_reasons.append("Node in Ansible inventory but NOT in Terraform state — orphaned or untracked")

        results.append(node)

    return results


def print_report(nodes: list[Node]) -> int:
    """Print reconciliation report. Returns exit code (1 if drift found)."""
    clean = [n for n in nodes if not n.drift_detected]
    drifted = [n for n in nodes if n.drift_detected]

    print(f"\n{'='*60}")
    print(f"  INVENTORY RECONCILIATION REPORT")
    print(f"{'='*60}")
    print(f"  Total nodes:   {len(nodes)}")
    print(f"  Clean:         {len(clean)}")
    print(f"  Drift/Orphan:  {len(drifted)}")
    print(f"{'='*60}\n")

    if clean:
        print("✓ CLEAN NODES:")
        for node in clean:
            print(f"  {node.hostname} ({node.ip or 'no-ip'}) [{node.environment}]")

    if drifted:
        print("\n⚠ DRIFT / ORPHANED NODES:")
        for node in drifted:
            print(f"  {node.hostname} [{node.source}]")
            for reason in node.drift_reasons:
                print(f"    → {reason}")

    print()
    if drifted:
        print(f"ACTION REQUIRED: {len(drifted)} node(s) require remediation.")
        return 1
    print("All nodes are consistent between Terraform state and Ansible inventory.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Reconcile Terraform state vs Ansible inventory")
    parser.add_argument("--tf-state", default="terraform/terraform.tfstate",
                        help="Path to terraform.tfstate file")
    parser.add_argument("--inventory", default="ansible/inventory/hybrid_inventory.py",
                        help="Path to dynamic inventory script")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    args = parser.parse_args()

    tf_nodes = load_terraform_nodes(args.tf_state)
    ansible_nodes = load_ansible_nodes(args.inventory)
    results = reconcile(tf_nodes, ansible_nodes)

    if args.json:
        output = [
            {
                "hostname": n.hostname,
                "source": n.source,
                "ip": n.ip,
                "environment": n.environment,
                "drift_detected": n.drift_detected,
                "drift_reasons": n.drift_reasons,
            }
            for n in results
        ]
        print(json.dumps(output, indent=2))
        sys.exit(1 if any(n.drift_detected for n in results) else 0)

    sys.exit(print_report(results))


if __name__ == "__main__":
    main()
