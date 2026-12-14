resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${var.name}"
  retention_in_days = 14
}

resource "aws_lambda_function" "app" {
  function_name = var.name
  role          = aws_iam_role.lambda.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.app.repository_url}:${var.image_tag}"
  architectures = ["arm64"]
  memory_size   = 3008
  timeout       = 30

  reserved_concurrent_executions = var.reserved_concurrency

  environment {
    variables = {
      STORE                     = "dynamo"
      LIMITS_TABLE              = aws_dynamodb_table.limits.name
      PARAMS_PREFIX             = local.params_prefix
      AWS_LWA_PASS_THROUGH_PATH = "/health"
      MODEL_THREADS             = "2"
      META_PIXEL_ID             = var.meta_pixel_id
      META_TEST_EVENT_CODE      = var.meta_test_event_code
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.lambda.name
  }

  depends_on = [aws_iam_role_policy.lambda]

  lifecycle {
    ignore_changes = [image_uri]
  }
}

resource "aws_lambda_function_url" "app" {
  function_name      = aws_lambda_function.app.function_name
  authorization_type = "NONE"
  invoke_mode        = "RESPONSE_STREAM"
  cors {
    allow_origins = var.cors_origins
    allow_methods = ["GET", "POST"]
    allow_headers = ["content-type", "x-recruiter-token", "x-skip-cache", "x-client-id"]
    max_age       = 86400
  }
}

# A public function URL needs both permissions (AWS rule since October 2025).
resource "aws_lambda_permission" "url" {
  statement_id           = "FunctionURLAllowPublicAccess"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = aws_lambda_function.app.function_name
  principal              = "*"
  function_url_auth_type = "NONE"
}

resource "aws_lambda_permission" "url_invoke" {
  statement_id             = "FunctionURLInvokeAllowPublicAccess"
  action                   = "lambda:InvokeFunction"
  function_name            = aws_lambda_function.app.function_name
  principal                = "*"
  invoked_via_function_url = true
}