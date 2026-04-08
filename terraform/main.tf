# Hybrid compute provisioning — AWS + simulated on-prem
# Demonstrates modular Terraform for Senior Automation Tools Engineer POC

terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# ── VPC for automation-managed compute ───────────────────────────────────────
resource "aws_vpc" "automation" {
  cidr_block           = "10.10.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true

  tags = {
    Name                = "automation-poc-vpc"
    AutomationManaged   = "true"
    Environment         = var.environment
  }
}

resource "aws_subnet" "compute" {
  vpc_id            = aws_vpc.automation.id
  cidr_block        = "10.10.1.0/24"
  availability_zone = "${var.aws_region}a"

  tags = {
    Name              = "compute-subnet"
    AutomationManaged = "true"
    Environment       = var.environment
  }
}

# ── Security group — SSH from automation controller only ──────────────────────
resource "aws_security_group" "compute_nodes" {
  name_prefix = "automation-compute-"
  vpc_id      = aws_vpc.automation.id
  description = "Security group for Ansible-managed compute nodes"

  ingress {
    description = "SSH from automation controller"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [var.automation_controller_cidr]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name              = "automation-compute-sg"
    AutomationManaged = "true"
    Environment       = var.environment
  }
}

# ── IAM instance profile for SSM (no SSH key needed) ─────────────────────────
resource "aws_iam_role" "compute_node" {
  name = "automation-compute-node-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })

  tags = {
    AutomationManaged = "true"
    Environment       = var.environment
  }
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.compute_node.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "compute_node" {
  name = "automation-compute-node-profile"
  role = aws_iam_role.compute_node.name
}

# ── Compute node module instances ─────────────────────────────────────────────
module "compute_staging" {
  source = "./modules/hybrid-compute"

  count             = var.staging_node_count
  node_name         = "staging-node-${count.index + 1}"
  subnet_id         = aws_subnet.compute.id
  security_group_id = aws_security_group.compute_nodes.id
  instance_profile  = aws_iam_instance_profile.compute_node.name
  instance_type     = var.instance_type
  environment       = "staging"
  ami_id            = var.ami_id
}

module "compute_production" {
  source = "./modules/hybrid-compute"

  count             = var.production_node_count
  node_name         = "prod-node-${count.index + 1}"
  subnet_id         = aws_subnet.compute.id
  security_group_id = aws_security_group.compute_nodes.id
  instance_profile  = aws_iam_instance_profile.compute_node.name
  instance_type     = var.instance_type
  environment       = "production"
  ami_id            = var.ami_id
}

# ── Outputs ───────────────────────────────────────────────────────────────────
output "staging_node_ips" {
  description = "Private IPs of staging compute nodes"
  value       = [for m in module.compute_staging : m.private_ip]
}

output "production_node_ips" {
  description = "Private IPs of production compute nodes"
  value       = [for m in module.compute_production : m.private_ip]
}
