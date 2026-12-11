resource "aws_lb" "internal" {
  name                       = var.project
  internal                   = true
  load_balancer_type         = "application"
  security_groups            = [aws_security_group.tier["lb"].id]
  subnets                    = local.edge_subnets
  drop_invalid_header_fields = true
  depends_on                 = [aws_budgets_budget.lab]
}
resource "aws_lb_target_group" "web" {
  name                 = var.project
  port                 = 8080
  protocol             = "HTTP"
  target_type          = "ip"
  vpc_id               = aws_vpc.lab.id
  deregistration_delay = 15
  health_check {
    path                = "/ready"
    interval            = 5
    timeout             = 2
    healthy_threshold   = 2
    unhealthy_threshold = 2
    matcher             = "200"
  }
}
resource "aws_lb_listener" "web" {
  load_balancer_arn = aws_lb.internal.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.web.arn
  }
}
resource "aws_apigatewayv2_api" "web" {
  name          = var.project
  protocol_type = "HTTP"
}
resource "aws_apigatewayv2_vpc_link" "web" {
  name               = var.project
  subnet_ids         = local.edge_subnets
  security_group_ids = [aws_security_group.tier["link"].id]
}
resource "aws_apigatewayv2_integration" "web" {
  api_id                 = aws_apigatewayv2_api.web.id
  integration_type       = "HTTP_PROXY"
  integration_method     = "ANY"
  integration_uri        = aws_lb_listener.web.arn
  connection_type        = "VPC_LINK"
  connection_id          = aws_apigatewayv2_vpc_link.web.id
  payload_format_version = "1.0"
  request_parameters     = { "overwrite:path" = "$request.path" }
}
resource "aws_apigatewayv2_route" "web" {
  api_id    = aws_apigatewayv2_api.web.id
  route_key = "$default"
  target    = "integrations/${aws_apigatewayv2_integration.web.id}"
}
resource "aws_apigatewayv2_stage" "web" {
  api_id      = aws_apigatewayv2_api.web.id
  name        = "$default"
  auto_deploy = true
}
resource "aws_cloudwatch_metric_alarm" "healthy" {
  count               = length(aws_ecs_service.web)
  alarm_name          = "${var.project}-healthy"
  namespace           = "AWS/ApplicationELB"
  metric_name         = "HealthyHostCount"
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 1
  comparison_operator = "LessThanThreshold"
  threshold           = 2
  dimensions          = { LoadBalancer = aws_lb.internal.arn_suffix, TargetGroup = aws_lb_target_group.web.arn_suffix }
}
