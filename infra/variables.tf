variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Project name prefix for all resources"
  type        = string
  default     = "stock-agent"
}

variable "cognito_user_pool_name" {
  description = "Name for the Cognito user pool"
  type        = string
  default     = "stock-agent-users"
}
