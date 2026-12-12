variable "project" {
  description = "Unique prefix for this disposable lab."
  type        = string
  default     = "dku-events"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,19}$", var.project)) && !endswith(var.project, "-") && !strcontains(var.project, "--")
    error_message = "Use 3-20 lowercase letters, numbers or single hyphens."
  }
}
variable "account_id" {
  description = "Expected AWS account. Offline CI uses the documented placeholder."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Provide a 12-digit account ID."
  }
}
variable "az_ids" {
  description = "Two Sydney availability zone IDs supported by HTTP API VPC Link."
  type        = list(string)
  default     = ["apse2-az1", "apse2-az2"]
  validation {
    condition     = length(distinct(var.az_ids)) == 2 && length(var.az_ids) == 2 && alltrue([for az in var.az_ids : contains(["apse2-az1", "apse2-az2", "apse2-az3"], az)])
    error_message = "Choose two distinct VPC Link-compatible Sydney AZ IDs."
  }
}
variable "stage" {
  description = "Advance from foundation to migration, then service after the migration succeeds."
  type        = string
  default     = "foundation"
  validation {
    condition     = contains(["foundation", "migration", "service"], var.stage)
    error_message = "Use foundation, migration or service."
  }
}
variable "s1_monitoring" {
  description = "Capture per-task CPU in a short-lived Container Insights log group for the S1 exercise."
  type        = bool
  default     = false
}
variable "web_min_tasks" {
  description = "Web capacity floor. Use 2 normally or 3 for the pre-scaled course experiments."
  type        = number
  default     = 2
  validation {
    condition     = contains([2, 3], var.web_min_tasks)
    error_message = "Use 2 for the baseline or 3 for the pre-scaled experiment."
  }
}
variable "image_digest" {
  description = "Digest of the image pushed to this project's ECR repository."
  type        = string
  default     = ""
  validation {
    condition     = var.stage == "foundation" || can(regex("^sha256:[0-9a-f]{64}$", var.image_digest))
    error_message = "Migration and service require an immutable ECR digest."
  }
}
variable "offline_plan" {
  description = "CI-only initial plan without contacting STS. Never apply this plan."
  type        = bool
  default     = false
}
variable "budget_email" {
  type        = string
  description = "Recipient of the lab budget alert; use a local tfvars file."
  sensitive   = true
  validation {
    condition     = can(regex("^[^@ ]+@[^@ ]+\\.[^@ ]+$", var.budget_email))
    error_message = "Provide a budget notification address."
  }
}
variable "free_plan_lab" {
  description = "Use the one-day RDS backup window for this free-plan lab. Other deployments retain seven days."
  type        = bool
  default     = true
}
variable "budget_usd" {
  type        = number
  description = "Monthly account-wide budget alert threshold in USD (not a spending cap)."
  validation {
    condition     = var.budget_usd > 0
    error_message = "Choose a positive monthly alert amount."
  }
}
