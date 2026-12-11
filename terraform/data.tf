resource "aws_budgets_budget" "lab" {
  account_id   = var.account_id
  name         = "${var.project}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  cost_types {
    include_credit = false
  }
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_email]
  }
}
resource "aws_db_subnet_group" "lab" {
  name       = var.project
  subnet_ids = local.db_subnets
}
resource "aws_db_instance" "events" {
  identifier                  = var.project
  engine                      = "postgres"
  engine_version              = "16"
  instance_class              = "db.t4g.micro"
  username                    = "bootstrap"
  db_name                     = "events"
  manage_master_user_password = true
  allocated_storage           = 20
  storage_type                = "gp3"
  storage_encrypted           = true
  publicly_accessible         = false
  multi_az                    = true
  backup_retention_period     = var.free_plan_lab ? 1 : 7
  db_subnet_group_name        = aws_db_subnet_group.lab.name
  vpc_security_group_ids      = [aws_security_group.tier["db"].id]
  # This disposable lab contains only synthetic booking records.
  skip_final_snapshot      = true
  delete_automated_backups = true
  depends_on               = [aws_budgets_budget.lab]
}
resource "random_password" "demo" {
  for_each = toset(["booking", "organizer"])
  length   = 32
  special  = false
}
resource "aws_secretsmanager_secret" "demo" {
  for_each                = random_password.demo
  name_prefix             = "${var.project}-${each.key}-"
  recovery_window_in_days = 0
}
resource "aws_secretsmanager_secret_version" "demo" {
  for_each      = aws_secretsmanager_secret.demo
  secret_id     = each.value.id
  secret_string = random_password.demo[each.key].result
}
