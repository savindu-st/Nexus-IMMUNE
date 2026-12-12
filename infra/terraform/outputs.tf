output "ec2_instance_id" {
  description = "EC2 instance ID used by SSM and CI/CD."
  value       = aws_instance.app.id
}

output "public_ip" {
  description = "Elastic IP attached to the EC2 host."
  value       = aws_eip.app.public_ip
}

output "app_url" {
  description = "Public URL for the IMMUNE console."
  value       = var.site_address == ":80" ? "http://${aws_eip.app.public_ip}" : "https://${var.site_address}"
}

output "sslip_https_hint" {
  description = "Zero-cost automatic HTTPS hostname using sslip.io (pass as site_address)."
  value       = "${replace(aws_eip.app.public_ip, ".", "-")}.sslip.io"
}

output "ecr_repository_url" {
  description = "Amazon ECR repository URL for IMMUNE images."
  value       = aws_ecr_repository.immune.repository_url
}

output "backup_s3_bucket" {
  description = "S3 bucket storing daily PostgreSQL backups."
  value       = aws_s3_bucket.backups.bucket
}

output "github_actions_role_arn" {
  description = "IAM Role ARN to store in GitHub Actions secret AWS_DEPLOY_ROLE_ARN."
  value       = aws_iam_role.github_deploy.arn
}

output "ssm_parameter_prefix" {
  description = "SSM Parameter Store prefix for runtime configuration and secrets."
  value       = "/${var.project_name}/${var.environment}"
}

output "ssm_session_command" {
  description = "Keyless shell command into the EC2 host."
  value       = "aws ssm start-session --target ${aws_instance.app.id} --region ${var.aws_region}"
}

output "grafana_tunnel_command" {
  description = "SSM port-forward command to access Grafana locally if enable_observability=true."
  value       = "aws ssm start-session --target ${aws_instance.app.id} --region ${var.aws_region} --document-name AWS-StartPortForwardingSession --parameters '{\"portNumber\":[\"3000\"],\"localPortNumber\":[\"3000\"]}'"
}
