variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "app_name" {
  type    = string
  default = "apro-risk-orchestrator"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "artifact_bucket_name" {
  type    = string
  default = "apro-risk-orchestrator-dev-artifacts"
}

variable "openrouter_secret_name" {
  type    = string
  default = "apro/dev/openrouter"
}

variable "tags" {
  type = map(string)
  default = {
    project = "apro"
    owner   = "risk-platform"
  }
}
