output "function_url" {
  value = aws_lambda_function_url.app.function_url
}

output "ecr_repository_url" {
  value = aws_ecr_repository.app.repository_url
}

output "limits_table" {
  value = aws_dynamodb_table.limits.name
}