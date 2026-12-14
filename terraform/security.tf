resource "aws_security_group" "app" {
  name        = "${local.name_prefix}-sg"
  description = "Security group for InfraWatch EC2 application host"
  vpc_id      = aws_vpc.main.id

  tags = {
    Name = "${local.name_prefix}-sg"
  }
}

resource "aws_vpc_security_group_ingress_rule" "ssh" {
  security_group_id = aws_security_group.app.id
  description       = "SSH access restricted to configured operator IP"
  from_port         = 22
  to_port           = 22
  ip_protocol       = "tcp"
  cidr_ipv4         = var.allowed_ssh_cidr
}

resource "aws_vpc_security_group_ingress_rule" "http" {
  security_group_id = aws_security_group.app.id
  description       = "Public HTTP traffic"
  from_port         = 80
  to_port           = 80
  ip_protocol       = "tcp"
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "https" {
  security_group_id = aws_security_group.app.id
  description       = "Public HTTPS traffic"
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "fastapi_api" {
  security_group_id = aws_security_group.app.id
  description       = "FastAPI port 8000 (public only when enable_api_public_access is true; otherwise operator IP)"
  from_port         = 8000
  to_port           = 8000
  ip_protocol       = "tcp"
  cidr_ipv4         = var.enable_api_public_access ? "0.0.0.0/0" : var.allowed_ssh_cidr
}

# Monitoring (3000, 9090, 9100) and Jenkins (8080) are intentionally omitted
# so they are never exposed publicly by default.

resource "aws_vpc_security_group_egress_rule" "outbound_all" {
  security_group_id = aws_security_group.app.id
  description       = "Allow outbound traffic for OS packages, container pulls, and app connectivity"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}
