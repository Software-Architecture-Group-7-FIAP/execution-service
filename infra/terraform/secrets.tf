# Segredos no SSM (SecureString, gratis). Os pods leem pela role da EC2 (IMDS).
locals {
  prefix = "/auto-shop/execution-service"
}

resource "random_password" "internal_token" {
  for_each = toset(var.environments)

  length  = 40
  special = false
}

resource "aws_ssm_parameter" "internal_token" {
  for_each = random_password.internal_token

  name  = "${local.prefix}/${each.key}/internal-token"
  type  = "SecureString"
  value = each.value.result
}

resource "aws_ssm_parameter" "table_name" {
  for_each = aws_dynamodb_table.this

  name  = "${local.prefix}/${each.key}/table-name"
  type  = "String"
  value = each.value.name
}
