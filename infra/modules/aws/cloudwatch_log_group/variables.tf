variable "env" {
  type = string
}

variable "ecs_retention_in_days" {
  type        = number
  description = "ECS のタスクのログを残す日数"
}
