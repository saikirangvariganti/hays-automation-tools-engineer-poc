#!/usr/bin/env python3
"""
Dynamic Ansible inventory for hybrid estate.
Combines AWS EC2 instances (via boto3) with on-premises nodes
registered via Foreman API — simulates real hybrid fleet management.

Usage:
    ansible-playbook site.yml -i ansible/inventory/hybrid_inventory.py
"""
import argparse
import json
import os
import sys


def get_aws_nodes() -> list[dict]:
    """Return EC2 instances tagged with AutomationManaged=true."""
    try:
        import boto3
        ec2 = boto3.client("ec2", region_name=os.getenv("AWS_REGION", "eu-west-2"))
        response = ec2.describe_instances(
            Filters=[
                {"Name": "tag:AutomationManaged", "Values": ["true"]},
                {"Name": "instance-state-name", "Values": ["running"]},
            ]
        )
        nodes = []
        for reservation in response["Reservations"]:
            for instance in reservation["Instances"]:
                tags = {t["Key"]: t["Value"] for t in instance.get("Tags", [])}
                nodes.append(
                    {
                        "hostname": instance.get("PrivateIpAddress", instance["InstanceId"]),
                        "vars": {
                            "ansible_host": instance.get("PrivateIpAddress"),
                            "instance_id": instance["InstanceId"],
                            "environment": tags.get("Environment", "unknown"),
                            "role": tags.get("Role", "generic"),
                            "source": "aws",
                        },
                    }
                )
        return nodes
    except Exception as exc:
        # Graceful degradation — return empty if AWS not available
        print(f"[inventory] AWS discovery skipped: {exc}", file=sys.stderr)
        return []


def get_foreman_nodes() -> list[dict]:
    """
    Return nodes from Foreman API.
    Simulates real Foreman integration for bare-metal node inventory.
    """
    foreman_url = os.getenv("FOREMAN_URL", "")
    foreman_user = os.getenv("FOREMAN_USER", "")
    foreman_pass = os.getenv("FOREMAN_PASSWORD", "")

    if not foreman_url:
        # Return static sample data when Foreman not configured (demo mode)
        return [
            {
                "hostname": "compute-node-01.internal",
                "vars": {
                    "ansible_host": "10.10.0.11",
                    "environment": "production",
                    "role": "compute",
                    "source": "foreman",
                    "os_version": "RHEL 8.9",
                },
            },
            {
                "hostname": "compute-node-02.internal",
                "vars": {
                    "ansible_host": "10.10.0.12",
                    "environment": "production",
                    "role": "compute",
                    "source": "foreman",
                    "os_version": "RHEL 8.9",
                },
            },
        ]

    try:
        import urllib.request
        import base64

        credentials = base64.b64encode(f"{foreman_user}:{foreman_pass}".encode()).decode()
        req = urllib.request.Request(
            f"{foreman_url}/api/v2/hosts?per_page=1000",
            headers={"Authorization": f"Basic {credentials}", "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())

        return [
            {
                "hostname": host["name"],
                "vars": {
                    "ansible_host": host.get("ip", host["name"]),
                    "environment": host.get("environment_name", "unknown"),
                    "role": host.get("hostgroup_name", "generic"),
                    "source": "foreman",
                    "os_version": host.get("operatingsystem_name", "unknown"),
                },
            }
            for host in data.get("results", [])
            if host.get("managed", True)
        ]
    except Exception as exc:
        print(f"[inventory] Foreman discovery failed: {exc}", file=sys.stderr)
        return []


def build_inventory() -> dict:
    """Build Ansible inventory dict combining AWS + Foreman nodes."""
    aws_nodes = get_aws_nodes()
    foreman_nodes = get_foreman_nodes()
    all_nodes = aws_nodes + foreman_nodes

    inventory = {
        "all": {"hosts": [], "vars": {"ansible_user": "ansible", "ansible_become": True}},
        "aws": {"hosts": []},
        "on_prem": {"hosts": []},
        "production": {"hosts": []},
        "staging": {"hosts": []},
        "_meta": {"hostvars": {}},
    }

    for node in all_nodes:
        hostname = node["hostname"]
        vars_ = node["vars"]
        inventory["all"]["hosts"].append(hostname)
        inventory["_meta"]["hostvars"][hostname] = vars_

        if vars_.get("source") == "aws":
            inventory["aws"]["hosts"].append(hostname)
        else:
            inventory["on_prem"]["hosts"].append(hostname)

        if vars_.get("environment") == "production":
            inventory["production"]["hosts"].append(hostname)
        elif vars_.get("environment") in ("staging", "dev"):
            inventory["staging"]["hosts"].append(hostname)

    return inventory


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--host", type=str)
    args = parser.parse_args()

    if args.list:
        print(json.dumps(build_inventory(), indent=2))
    elif args.host:
        inv = build_inventory()
        print(json.dumps(inv["_meta"]["hostvars"].get(args.host, {}), indent=2))
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
