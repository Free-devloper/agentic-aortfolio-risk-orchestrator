module "platform" {
  source = "../../modules/platform"

  app_name             = var.app_name
  environment          = var.environment
  aws_region           = var.aws_region
  artifact_bucket_name = var.artifact_bucket_name
  openrouter_secret_name = var.openrouter_secret_name
  tags                 = var.tags
}
