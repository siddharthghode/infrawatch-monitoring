variable "aws_region" {
  description = "AWS region where InfraWatch resources will be provisioned."
  type        = string
  default     = "ap-south-1"

  validation {
    condition     = length(trimspace(var.aws_region)) > 0
    error_message = "aws_region must not be empty."
  }
}

variable "project_name" {
  description = "Project identifier used for resource naming and tags."
  type        = string
  default     = "infrawatch"

  validation {
    condition     = can(regex("^[a-z0-9-]+$", var.project_name))
    error_message = "project_name must contain only lowercase letters, numbers, and hyphens."
  }
}

variable "environment" {
  description = "Deployment environment name (e.g., dev, staging, prod)."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be one of: dev, staging, prod."
  }
}

variable "vpc_cidr" {
  description = "CIDR block for the custom VPC."
  type        = string
  default     = "10.0.0.0/16"

  validation {
    condition     = can(cidrhost(var.vpc_cidr, 0))
    error_message = "vpc_cidr must be a valid IPv4 CIDR block."
  }
}

variable "public_subnet_cidr" {
  description = "CIDR block for the public subnet inside the VPC."
  type        = string
  default     = "10.0.1.0/24"

  validation {
    condition     = can(cidrhost(var.public_subnet_cidr, 0))
    error_message = "public_subnet_cidr must be a valid IPv4 CIDR block."
  }
}

variable "availability_zone" {
  description = "Optional AWS availability zone for the public subnet. Uses first available AZ in region if omitted."
  type        = string
  default     = null
}

variable "instance_type" {
  description = "EC2 instance type for the InfraWatch host (e.g., t3.small or t2.micro)."
  type        = string
  default     = "t3.small"

  validation {
    condition     = length(trimspace(var.instance_type)) > 0
    error_message = "instance_type must not be empty."
  }
}

variable "key_name" {
  description = "Name of an existing AWS EC2 key pair for SSH access."
  type        = string

  validation {
    condition     = length(trimspace(var.key_name)) > 0
    error_message = "key_name is required and must match an existing EC2 key pair in your AWS region."
  }
}

variable "allowed_ssh_cidr" {
  description = "Your public IP in CIDR notation (e.g., 203.0.113.10/32) allowed to access SSH (and restricted API port)."
  type        = string

  validation {
    condition = (
      can(cidrhost(var.allowed_ssh_cidr, 0)) &&
      var.allowed_ssh_cidr != "0.0.0.0/0"
    )
    error_message = "allowed_ssh_cidr must be a valid IPv4 CIDR block (e.g., 203.0.113.10/32) and must not be 0.0.0.0/0."
  }
}

variable "root_volume_size" {
  description = "Size of the encrypted gp3 root EBS volume in GiB."
  type        = number
  default     = 20

  validation {
    condition     = var.root_volume_size >= 8 && var.root_volume_size <= 500
    error_message = "root_volume_size must be between 8 and 500 GiB."
  }
}

variable "s3_bucket_name" {
  description = "Optional existing S3 bucket name to grant least-privilege access from EC2. Leave null to omit S3 IAM policy."
  type        = string
  default     = null

  validation {
    condition = (
      var.s3_bucket_name == null ? true :
      can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.s3_bucket_name))
    )
    error_message = "s3_bucket_name must be null or a valid lowercase S3 bucket name."
  }
}

variable "enable_elastic_ip" {
  description = "Whether to allocate and associate an Elastic IP with the EC2 instance."
  type        = bool
  default     = false
}

variable "enable_api_public_access" {
  description = "If true, expose FastAPI port 8000 to 0.0.0.0/0; if false, restrict port 8000 to allowed_ssh_cidr."
  type        = bool
  default     = false
}
