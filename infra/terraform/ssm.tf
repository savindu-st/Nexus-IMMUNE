resource "random_password" "postgres" {
  length  = 24
  special = false
}

resource "random_password" "ui_csrf" {
  length  = 48
  special = false
}

resource "random_password" "edge" {
  length  = 20
  special = false
}

resource "random_password" "grafana" {
  length  = 20
  special = false
}

resource "aws_ssm_parameter" "postgres_password" {
  name        = "/${var.project_name}/${var.environment}/postgres_password"
  description = "PostgreSQL password for IMMUNE"
  type        = "SecureString"
  value       = random_password.postgres.result
}

resource "aws_ssm_parameter" "ui_csrf_secret" {
  name        = "/${var.project_name}/${var.environment}/ui_csrf_secret"
  description = "UI BFF CSRF secret"
  type        = "SecureString"
  value       = random_password.ui_csrf.result
}

resource "aws_ssm_parameter" "edge_password" {
  name        = "/${var.project_name}/${var.environment}/edge_password"
  description = "Edge Basic Auth password when running public demo mode"
  type        = "SecureString"
  value       = random_password.edge.result
}

resource "aws_ssm_parameter" "grafana_admin_password" {
  name        = "/${var.project_name}/${var.environment}/grafana_admin_password"
  description = "Grafana admin password"
  type        = "SecureString"
  value       = random_password.grafana.result
}

resource "aws_ssm_parameter" "ecr_repository_url" {
  name  = "/${var.project_name}/${var.environment}/ecr_repository_url"
  type  = "String"
  value = aws_ecr_repository.immune.repository_url
}

resource "aws_ssm_parameter" "backup_s3_bucket" {
  name  = "/${var.project_name}/${var.environment}/backup_s3_bucket"
  type  = "String"
  value = aws_s3_bucket.backups.bucket
}

resource "aws_ssm_parameter" "site_address" {
  name  = "/${var.project_name}/${var.environment}/site_address"
  type  = "String"
  value = var.site_address
}

resource "aws_ssm_parameter" "immune_env" {
  name  = "/${var.project_name}/${var.environment}/immune_env"
  type  = "String"
  value = var.immune_env
}

resource "aws_ssm_parameter" "immune_auth_mode" {
  name  = "/${var.project_name}/${var.environment}/immune_auth_mode"
  type  = "String"
  value = var.immune_auth_mode
}

resource "aws_ssm_parameter" "edge_protect" {
  name  = "/${var.project_name}/${var.environment}/edge_protect"
  type  = "String"
  value = tostring(var.edge_protect)
}

resource "aws_ssm_parameter" "edge_user" {
  name  = "/${var.project_name}/${var.environment}/edge_user"
  type  = "String"
  value = "operator"
}

resource "aws_ssm_parameter" "enable_observability" {
  name  = "/${var.project_name}/${var.environment}/enable_observability"
  type  = "String"
  value = tostring(var.enable_observability)
}
