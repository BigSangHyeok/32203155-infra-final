resource "aws_ecr_repository" "web" {
  name                 = var.project
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true
  image_scanning_configuration {
    scan_on_push = true
  }
}
resource "aws_cloudwatch_log_group" "performance" {
  count             = var.s1_monitoring ? 1 : 0
  name              = "/aws/ecs/containerinsights/${var.project}/performance"
  retention_in_days = 1
}
resource "aws_ecs_cluster" "lab" {
  name = var.project
  setting {
    name  = "containerInsights"
    value = var.s1_monitoring ? "enabled" : "disabled"
  }
  depends_on = [aws_cloudwatch_log_group.performance]
}
resource "aws_cloudwatch_log_group" "app" {
  name              = "/ecs/${var.project}"
  retention_in_days = 7
}
locals {
  task_trust = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Condition = {
        StringEquals = { "aws:SourceAccount" = var.account_id }
        ArnLike      = { "aws:SourceArn" = "arn:aws:ecs:ap-southeast-2:${var.account_id}:*" }
      }
    }]
  })
  modes = var.stage == "foundation" ? toset([]) : (var.stage == "migration" ? toset(["migration"]) : toset(["migration", "web"]))
}
resource "aws_iam_role" "execution" {
  for_each           = toset(["migration", "web"])
  name_prefix        = "${var.project}-${each.key}-"
  assume_role_policy = local.task_trust
}
resource "aws_iam_role" "runtime" {
  name_prefix        = "${var.project}-runtime-"
  assume_role_policy = local.task_trust
}
resource "aws_iam_role_policy" "execution" {
  for_each = aws_iam_role.execution
  role     = each.value.id
  policy = jsonencode({
    Version = "2012-10-17", Statement = [
      { Effect = "Allow", Action = "ecr:GetAuthorizationToken", Resource = "*" },
      { Effect = "Allow", Action = ["ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage"], Resource = aws_ecr_repository.web.arn },
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.app.arn}:*" },
      { Effect = "Allow", Action = "secretsmanager:GetSecretValue", Resource = [
        aws_secretsmanager_secret.demo["booking"].arn,
        each.key == "migration" ? aws_db_instance.events.master_user_secret[0].secret_arn : aws_secretsmanager_secret.demo["organizer"].arn
      ] }
    ]
  })
}
resource "aws_ecs_task_definition" "task" {
  for_each                 = local.modes
  family                   = "${var.project}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  execution_role_arn       = aws_iam_role.execution[each.key].arn
  task_role_arn            = aws_iam_role.runtime.arn
  container_definitions = jsonencode([{
    name         = each.key, image = "${aws_ecr_repository.web.repository_url}@${var.image_digest}", essential = true,
    command      = each.key == "migration" ? ["python", "migrate.py"] : ["gunicorn", "--bind=0.0.0.0:8080", "--workers=1", "--threads=5", "server:app"]
    portMappings = each.key == "web" ? [{ containerPort = 8080, protocol = "tcp" }] : []
    environment = [
      { name = "PGHOST", value = aws_db_instance.events.address }, { name = "PGDATABASE", value = "events" },
      { name = "PGUSER", value = each.key == "migration" ? "bootstrap" : "booking" },
      { name = "PGSSLMODE", value = "verify-full" }, { name = "PGSSLROOTCERT", value = "/srv/rds.pem" }
    ]
    secrets = each.key == "migration" ? [
      { name = "PGPASSWORD", valueFrom = "${aws_db_instance.events.master_user_secret[0].secret_arn}:password::" },
      { name = "BOOKING_PASSWORD", valueFrom = aws_secretsmanager_secret.demo["booking"].arn }
      ] : [
      { name = "PGPASSWORD", valueFrom = aws_secretsmanager_secret.demo["booking"].arn },
      { name = "ORGANIZER_PASSWORD", valueFrom = aws_secretsmanager_secret.demo["organizer"].arn }
    ]
    logConfiguration = { logDriver = "awslogs", options = {
      awslogs-group = aws_cloudwatch_log_group.app.name, awslogs-region = "ap-southeast-2", awslogs-stream-prefix = each.key
    } }
  }])
}
resource "aws_ecs_service" "web" {
  count                              = var.stage == "service" ? 1 : 0
  name                               = "${var.project}-web"
  cluster                            = aws_ecs_cluster.lab.id
  task_definition                    = aws_ecs_task_definition.task["web"].arn
  desired_count                      = var.web_min_tasks
  launch_type                        = "FARGATE"
  platform_version                   = "1.4.0"
  availability_zone_rebalancing      = "ENABLED"
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
  health_check_grace_period_seconds  = 45
  wait_for_steady_state              = true
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = local.app_subnets
    security_groups  = [aws_security_group.tier["app"].id]
    assign_public_ip = false
  }
  load_balancer {
    target_group_arn = aws_lb_target_group.web.arn
    container_name   = "web"
    container_port   = 8080
  }
  depends_on = [aws_lb_listener.web, aws_iam_role_policy.execution, aws_vpc_endpoint.private, aws_vpc_security_group_egress_rule.image_layers, aws_secretsmanager_secret_version.demo]
  lifecycle {
    ignore_changes = [desired_count]
  }
}
resource "aws_appautoscaling_target" "web" {
  count              = length(aws_ecs_service.web)
  service_namespace  = "ecs"
  resource_id        = "service/${aws_ecs_cluster.lab.name}/${aws_ecs_service.web[0].name}"
  scalable_dimension = "ecs:service:DesiredCount"
  min_capacity       = var.web_min_tasks
  max_capacity       = 4
}
resource "aws_appautoscaling_policy" "cpu" {
  count              = length(aws_appautoscaling_target.web)
  name               = "${var.project}-cpu"
  policy_type        = "TargetTrackingScaling"
  resource_id        = aws_appautoscaling_target.web[0].resource_id
  scalable_dimension = aws_appautoscaling_target.web[0].scalable_dimension
  service_namespace  = aws_appautoscaling_target.web[0].service_namespace
  target_tracking_scaling_policy_configuration {
    target_value = 60
    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
  }
}
