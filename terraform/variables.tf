variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "eu-west-2"
}

variable "environment" {
  description = "Base environment tag"
  type        = string
  default     = "poc"
}

variable "ami_id" {
  description = "AMI ID for RHEL 8 compute nodes"
  type        = string
  default     = "ami-035c5dc125955c534"  # RHEL 8 eu-west-2 placeholder
}

variable "instance_type" {
  description = "EC2 instance type for compute nodes"
  type        = string
  default     = "t3.small"
}

variable "staging_node_count" {
  description = "Number of staging compute nodes"
  type        = number
  default     = 2
}

variable "production_node_count" {
  description = "Number of production compute nodes"
  type        = number
  default     = 2
}

variable "automation_controller_cidr" {
  description = "CIDR block of the Ansible automation controller (restricts SSH)"
  type        = string
  default     = "10.0.0.0/8"
}
