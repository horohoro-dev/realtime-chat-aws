output "schedule_group_name" {
  value = aws_scheduler_schedule_group.main.name
}

output "schedule_names" {
  value = keys(aws_scheduler_schedule.main)
}
