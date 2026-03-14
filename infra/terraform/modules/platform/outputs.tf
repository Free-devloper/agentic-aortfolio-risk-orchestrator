output "artifact_bucket_name" {
  value = aws_s3_bucket.artifacts.bucket
}

output "cloudwatch_log_group" {
  value = aws_cloudwatch_log_group.application.name
}

output "openrouter_secret_arn" {
  value = aws_secretsmanager_secret.openrouter.arn
}
