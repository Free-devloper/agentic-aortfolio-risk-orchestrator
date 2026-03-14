variable "app_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "aws_region" {
  type = string
}

variable "artifact_bucket_name" {
  type = string
}

variable "openrouter_secret_name" {
  type = string
}

variable "tags" {
  type    = map(string)
  default = {}
}
