# Opt-in drill. The live service never points at this instance.
variable "recovery" {
  type = object({
    restore_time = string
    run          = string
    event        = number
    confirmed    = number
  })
  description = "Frozen UTC recovery point and synthetic ledger identifiers. Null outside the drill."
  default     = null
  validation {
    condition = var.recovery == null ? true : (
      var.stage == "service" && can(formatdate("YYYY", var.recovery.restore_time)) &&
      endswith(var.recovery.restore_time, "Z") && can(regex("^[a-f0-9]{12}$", var.recovery.run)) &&
      var.recovery.event > 0 && floor(var.recovery.event) == var.recovery.event &&
      var.recovery.confirmed >= 1 && var.recovery.confirmed <= 120 &&
      floor(var.recovery.confirmed) == var.recovery.confirmed
    )
    error_message = "Recovery requires a service, fixed UTC time, run label, event ID and 1..120 acknowledged reservations."
  }
}

locals {
  recovering = var.recovery != null
}

resource "aws_security_group" "recovery" {
  for_each    = local.recovering ? toset(["probe", "copy"]) : toset([])
  name_prefix = "${var.project}-restore-${each.key}-"
  description = "Isolated restoration ${each.key}"
  vpc_id      = aws_vpc.lab.id
}

# No incoming connections to the probe. Only it can reach the restored DB.
resource "aws_vpc_security_group_ingress_rule" "recovery" {
  for_each                     = local.recovering ? { copy = 5432, endpoint = 443 } : {}
  security_group_id            = each.key == "copy" ? aws_security_group.recovery["copy"].id : aws_security_group.tier["endpoint"].id
  referenced_security_group_id = aws_security_group.recovery["probe"].id
  ip_protocol                  = "tcp"
  from_port                    = each.value
  to_port                      = each.value
}

resource "aws_vpc_security_group_egress_rule" "recovery" {
  for_each                     = local.recovering ? { copy = 5432, endpoint = 443 } : {}
  security_group_id            = aws_security_group.recovery["probe"].id
  referenced_security_group_id = each.key == "copy" ? aws_security_group.recovery["copy"].id : aws_security_group.tier["endpoint"].id
  ip_protocol                  = "tcp"
  from_port                    = each.value
  to_port                      = each.value
}

resource "aws_vpc_security_group_egress_rule" "recovery_layers" {
  count             = local.recovering ? 1 : 0
  security_group_id = aws_security_group.recovery["probe"].id
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_db_instance" "recovery" {
  count                    = local.recovering ? 1 : 0
  identifier               = "${var.project}-recovery"
  instance_class           = aws_db_instance.events.instance_class
  db_subnet_group_name     = aws_db_subnet_group.lab.name
  vpc_security_group_ids   = [aws_security_group.recovery["copy"].id]
  publicly_accessible      = false
  multi_az                 = true
  storage_encrypted        = true
  storage_type             = "gp3"
  backup_retention_period  = var.free_plan_lab ? 1 : 7
  skip_final_snapshot      = true
  delete_automated_backups = true
  restore_to_point_in_time {
    source_db_instance_identifier = aws_db_instance.events.identifier
    restore_time                  = var.recovery.restore_time
  }
}

resource "aws_ecs_task_definition" "recovery" {
  count                    = local.recovering ? 1 : 0
  family                   = "${var.project}-recovery"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  execution_role_arn       = aws_iam_role.execution["web"].arn
  task_role_arn            = aws_iam_role.runtime.arn
  container_definitions = jsonencode([{
    name      = "recovery"
    image     = "${aws_ecr_repository.web.repository_url}@${var.image_digest}"
    essential = true
    command   = ["python", "-u", "-c", file("${path.module}/../scripts/recovery_probe.py")]
    environment = [
      { name = "PGHOST", value = aws_db_instance.recovery[0].address },
      { name = "PGDATABASE", value = "events" }, { name = "PGUSER", value = "booking" },
      { name = "PGSSLMODE", value = "verify-full" }, { name = "PGSSLROOTCERT", value = "/srv/rds.pem" },
      { name = "DRILL_RUN", value = var.recovery.run },
      { name = "DRILL_EVENT", value = tostring(var.recovery.event) },
      { name = "DRILL_TOTAL", value = tostring(var.recovery.confirmed) }
    ]
    secrets = [
      { name = "PGPASSWORD", valueFrom = aws_secretsmanager_secret.demo["booking"].arn },
      { name = "ORGANIZER_PASSWORD", valueFrom = aws_secretsmanager_secret.demo["organizer"].arn }
    ]
    logConfiguration = { logDriver = "awslogs", options = {
      awslogs-group = aws_cloudwatch_log_group.app.name, awslogs-region = "ap-southeast-2", awslogs-stream-prefix = "restore"
    } }
  }])
}

output "recovery_request" {
  description = "One-off drill task on the private app subnets. No public IP or load balancer."
  value = local.recovering ? {
    cluster         = aws_ecs_cluster.lab.arn
    taskDefinition  = aws_ecs_task_definition.recovery[0].arn
    launchType      = "FARGATE"
    platformVersion = "1.4.0"
    networkConfiguration = { awsvpcConfiguration = {
      subnets = local.app_subnets, securityGroups = [aws_security_group.recovery["probe"].id], assignPublicIp = "DISABLED"
    } }
  } : null
}
