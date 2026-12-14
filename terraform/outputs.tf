locals {
  effective_public_ip  = var.enable_elastic_ip ? aws_eip.app[0].public_ip : aws_instance.app.public_ip
  effective_public_dns = var.enable_elastic_ip ? aws_eip.app[0].public_dns : aws_instance.app.public_dns
}

output "vpc_id" {
  description = "ID of the custom InfraWatch VPC."
  value       = aws_vpc.main.id
}

output "public_subnet_id" {
  description = "ID of the public subnet hosting the EC2 instance."
  value       = aws_subnet.public.id
}

output "security_group_id" {
  description = "ID of the EC2 security group."
  value       = aws_security_group.app.id
}

output "ec2_instance_id" {
  description = "ID of the provisioned Ubuntu 24.04 EC2 instance."
  value       = aws_instance.app.id
}

output "ec2_public_ip" {
  description = "Public IPv4 address of the EC2 instance (Elastic IP if enabled)."
  value       = local.effective_public_ip
}

output "ec2_public_dns" {
  description = "Public DNS hostname of the EC2 instance."
  value       = local.effective_public_dns
}

output "ec2_private_ip" {
  description = "Private IPv4 address of the EC2 instance inside the VPC."
  value       = aws_instance.app.private_ip
}

output "ssh_connection_command" {
  description = "SSH command template to connect to the Ubuntu EC2 instance."
  value       = "ssh -i ~/.ssh/${var.key_name}.pem ubuntu@${local.effective_public_ip}"
}

output "iam_instance_profile_name" {
  description = "Name of the IAM instance profile attached to the EC2 instance."
  value       = aws_iam_instance_profile.ec2.name
}
