variable "account_id" {
  description = "Owner of the private TF state bucket."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Provide your 12-digit AWS account ID."
  }
}
