locals {
  common_tags = merge(
    var.tags,
    {
      application = var.app_name
      environment = var.environment
      managed_by  = "terraform"
    }
  )
}

resource "aws_s3_bucket" "artifacts" {
  bucket = var.artifact_bucket_name
  tags   = local.common_tags
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.bucket

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_cloudwatch_log_group" "application" {
  name              = "/aws/${var.app_name}/${var.environment}"
  retention_in_days = 30
  tags              = local.common_tags
}

resource "aws_secretsmanager_secret" "openrouter" {
  name                    = var.openrouter_secret_name
  recovery_window_in_days = 7
  tags                    = local.common_tags
}

resource "aws_secretsmanager_secret_version" "openrouter_placeholder" {
  secret_id     = aws_secretsmanager_secret.openrouter.id
  secret_string = jsonencode({ OPENROUTER_API_KEY = "replace-me" })

  lifecycle {
    ignore_changes = [secret_string]
  }
}
