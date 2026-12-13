
resource "aws_cloudwatch_query_definition" "daily" {
  name            = "${var.name}/daily"
  log_group_names = [aws_cloudwatch_log_group.lambda.name]

  query_string = <<-EOT
    filter event = "ask"
    | stats count(*) as questions,
            avg(cached) * 100 as cache_hit_pct,
            avg(dont_know) * 100 as dont_know_pct,
            avg(degraded) * 100 as degraded_pct,
            pct(uncached_ms, 50) as p50_uncached_ms,
            pct(uncached_ms, 95) as p95_uncached_ms
  EOT
}
