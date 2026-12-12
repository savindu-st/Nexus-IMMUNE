variable "aws_region" {
  description = "AWS region to deploy IMMUNE into (us-east-1 is recommended for lowest cost)."
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Resource prefix."
  type        = string
  default     = "immune"
}

variable "environment" {
  description = "Deployment environment name (e.g., prod, staging)."
  type        = string
  default     = "prod"
}

variable "instance_type" {
  description = "EC2 instance type. t3.medium (4 GB RAM, ~$30/mo) fits full stack + observability; t3.small (2 GB RAM, ~$15/mo) maximizes credit runway."
  type        = string
  default     = "t3.small"
}

variable "ebs_volume_size_gb" {
  description = "Root gp3 EBS volume size in GB."
  type        = number
  default     = 30
}

variable "github_repository" {
  description = "GitHub repository in owner/repo format allowed to assume the OIDC deploy role."
  type        = string
  default     = "savindu-st/Nexus-IMMUNE"
}

variable "create_github_oidc_provider" {
  description = "Set false if this AWS account already has an IAM OIDC provider for token.actions.githubusercontent.com."
  type        = bool
  default     = true
}

variable "allowed_ssh_cidr" {
  description = "Optional CIDR allowed on port 22 (e.g. '1.2.3.4/32'). Leave empty to disable SSH port 22 and use AWS SSM Session Manager."
  type        = string
  default     = ""
}

variable "ssh_key_name" {
  description = "Optional EC2 key pair name for SSH fallback."
  type        = string
  default     = ""
}

variable "site_address" {
  description = "Caddy site address. Use ':80' for plain HTTP on IP, or a domain / '<ip>.sslip.io' for automatic Let's Encrypt HTTPS."
  type        = string
  default     = ":80"
}

variable "immune_env" {
  description = "Application mode: 'demo' (turnkey 7-day showcase) or 'pilot' (OIDC + external WMS)."
  type        = string
  default     = "demo"

  validation {
    condition     = contains(["demo", "pilot"], var.immune_env)
    error_message = "immune_env must be 'demo' or 'pilot'."
  }
}

variable "immune_auth_mode" {
  description = "API auth mode: 'demo' or 'oidc'. Must be 'oidc' when immune_env is 'pilot'."
  type        = string
  default     = "demo"

  validation {
    condition     = contains(["demo", "oidc"], var.immune_auth_mode)
    error_message = "immune_auth_mode must be 'demo' or 'oidc'."
  }
}

variable "edge_protect" {
  description = "Protect Caddy edge routes (/ and /ui-api/*, blocking raw /v1/*) with Basic Auth when running in demo mode."
  type        = bool
  default     = true
}

variable "enable_observability" {
  description = "Enable Prometheus and Grafana containers (accessible via SSM/SSH tunnel on localhost:3000/9090)."
  type        = bool
  default     = false
}

variable "alert_email" {
  description = "Optional email for AWS Budgets monthly spend alerts (at 50% and 80% of monthly_budget_limit_usd)."
  type        = string
  default     = ""
}

variable "monthly_budget_limit_usd" {
  description = "Monthly AWS budget threshold in USD to guard the $100 free credit allowance."
  type        = number
  default     = 80
}

variable "github_oidc_subject_prefix" {
  description = "OIDC sub-claim prefix. Immutable form: repo:OWNER@OWNER_ID/REPO@REPO_ID"
  type        = string
  default     = "repo:savindu-st@154537449/Nexus-IMMUNE@1479517469"
}
