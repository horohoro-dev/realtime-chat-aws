variable "env" {
  type = string
}

variable "container_insights" {
  type        = string
  description = "Container Insights。disabled、enabled、enhanced のどれか。有効にすると CloudWatch の料金がかかる"

  validation {
    condition     = contains(["disabled", "enabled", "enhanced"], var.container_insights)
    error_message = "disabled、enabled、enhanced のどれかにする"
  }
}
