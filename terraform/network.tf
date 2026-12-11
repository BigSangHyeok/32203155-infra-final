locals {
  subnets = merge([for tier, offset in { edge = 0, app = 2, db = 4 } : {
    for i, az in var.az_ids : "${tier}-${i}" => { az = az, cidr = cidrsubnet("10.42.0.0/16", 8, offset + i) }
  }]...)
  edge_subnets = [for i in range(2) : aws_subnet.lab["edge-${i}"].id]
  app_subnets  = [for i in range(2) : aws_subnet.lab["app-${i}"].id]
  db_subnets   = [for i in range(2) : aws_subnet.lab["db-${i}"].id]
  flows = {
    link_lb   = { from = "link", to = "lb", port = 80 }
    lb_app    = { from = "lb", to = "app", port = 8080 }
    app_db    = { from = "app", to = "db", port = 5432 }
    app_cloud = { from = "app", to = "endpoint", port = 443 }
  }
}
resource "aws_vpc" "lab" {
  cidr_block           = "10.42.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
}
resource "aws_subnet" "lab" {
  for_each                = local.subnets
  vpc_id                  = aws_vpc.lab.id
  availability_zone_id    = each.value.az
  cidr_block              = each.value.cidr
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.project}-${each.key}" }
}
resource "aws_route_table" "app" {
  vpc_id = aws_vpc.lab.id
}
resource "aws_route_table_association" "app" {
  count          = 2
  subnet_id      = local.app_subnets[count.index]
  route_table_id = aws_route_table.app.id
}
resource "aws_security_group" "tier" {
  for_each    = toset(["link", "lb", "app", "db", "endpoint"])
  name_prefix = "${var.project}-${each.key}-"
  description = "Restricted ${each.key} traffic"
  vpc_id      = aws_vpc.lab.id
}
resource "aws_vpc_security_group_ingress_rule" "flow" {
  for_each                     = local.flows
  security_group_id            = aws_security_group.tier[each.value.to].id
  referenced_security_group_id = aws_security_group.tier[each.value.from].id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
}
resource "aws_vpc_security_group_egress_rule" "flow" {
  for_each                     = local.flows
  security_group_id            = aws_security_group.tier[each.value.from].id
  referenced_security_group_id = aws_security_group.tier[each.value.to].id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
}
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.lab.id
  service_name      = "com.amazonaws.ap-southeast-2.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.app.id]
}
resource "aws_vpc_security_group_egress_rule" "image_layers" {
  security_group_id = aws_security_group.tier["app"].id
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
resource "aws_vpc_endpoint" "private" {
  depends_on          = [aws_db_instance.events]
  for_each            = toset(["ecr.api", "ecr.dkr", "logs", "secretsmanager"])
  vpc_id              = aws_vpc.lab.id
  service_name        = "com.amazonaws.ap-southeast-2.${each.key}"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = local.app_subnets
  security_group_ids  = [aws_security_group.tier["endpoint"].id]
}
