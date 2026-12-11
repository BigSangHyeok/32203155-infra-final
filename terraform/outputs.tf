output "database_resource_id" {
  description = "Identifies the DB generation for migration verification."
  value       = aws_db_instance.events.resource_id
}

output "service_url" {
  description = "Public HTTPS URL; ready after service deployment."
  value       = aws_apigatewayv2_api.web.api_endpoint
}
output "repository_url" {
  description = "Destination for the immutable application image."
  value       = aws_ecr_repository.web.repository_url
}
output "migration_request" {
  description = "AWS CLI run-task input for the reviewed migration revision."
  value = var.stage == "foundation" ? null : {
    cluster         = aws_ecs_cluster.lab.arn
    taskDefinition  = aws_ecs_task_definition.task["migration"].arn
    launchType      = "FARGATE"
    platformVersion = "1.4.0"
    networkConfiguration = { awsvpcConfiguration = {
      subnets = local.app_subnets, securityGroups = [aws_security_group.tier["app"].id], assignPublicIp = "DISABLED"
    } }
  }
}
