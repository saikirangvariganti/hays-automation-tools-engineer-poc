resource "aws_instance" "node" {
  ami                    = var.ami_id
  instance_type          = var.instance_type
  subnet_id              = var.subnet_id
  vpc_security_group_ids = [var.security_group_id]
  iam_instance_profile   = var.instance_profile

  root_block_device {
    volume_type           = "gp3"
    volume_size           = 20
    delete_on_termination = true
    encrypted             = true
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"  # IMDSv2 enforced
    http_put_response_hop_limit = 1
  }

  tags = {
    Name              = var.node_name
    Environment       = var.environment
    AutomationManaged = "true"
    Role              = "compute"
  }
}

output "private_ip" {
  value = aws_instance.node.private_ip
}

output "instance_id" {
  value = aws_instance.node.id
}
