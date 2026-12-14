locals {
  params_prefix = "/${var.name}/"
  secret_names  = ["ANTHROPIC_API_KEY", "RECRUITER_TOKEN", "QDRANT_URL", "QDRANT_API_KEY", "META_CAPI_TOKEN"]
}

resource "aws_ssm_parameter" "secret" {
  for_each = toset(local.secret_names)
  name     = "${local.params_prefix}${each.key}"
  type     = "SecureString"
  value    = "CHANGE_ME"

  lifecycle {
    ignore_changes = [value]
  }
}

resource "random_password" "ip_salt" {
  length  = 32
  special = false
}

resource "aws_ssm_parameter" "ip_salt" {
  name  = "${local.params_prefix}IP_SALT"
  type  = "SecureString"
  value = random_password.ip_salt.result
}

locals {
  param_arns = concat(
    [for p in aws_ssm_parameter.secret : p.arn],
    [aws_ssm_parameter.ip_salt.arn],
  )
}