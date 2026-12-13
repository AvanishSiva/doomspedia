resource "aws_cloudwatch_event_rule" "health" {
  name                = "${var.name}-health-ping"
  schedule_expression = "rate(5 minutes)"
}

resource "aws_cloudwatch_event_target" "health" {
  rule  = aws_cloudwatch_event_rule.health.name
  arn   = aws_lambda_function.app.arn
  input = jsonencode({ source = "health-ping" })
}

resource "aws_lambda_permission" "health" {
  statement_id  = "AllowHealthPing"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.app.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.health.arn
}