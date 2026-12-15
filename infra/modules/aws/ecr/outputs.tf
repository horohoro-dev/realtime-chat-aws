output "arn_backend" {
  value = module.backend.arn
}

output "repository_url_backend" {
  value = module.backend.repository_url
}

# キーは backend/ops/step-functions/ のフォルダの名前
output "arns_step_functions" {
  value = { for name, repository in module.step_functions : name => repository.arn }
}

output "repository_urls_step_functions" {
  value = { for name, repository in module.step_functions : name => repository.repository_url }
}

output "names_step_functions" {
  value = { for name, repository in module.step_functions : name => repository.name }
}

# キーは backend/ops/avatar/ のフォルダの名前
output "arns_avatar" {
  value = { for name, repository in module.avatar : name => repository.arn }
}

output "repository_urls_avatar" {
  value = { for name, repository in module.avatar : name => repository.repository_url }
}

output "names_avatar" {
  value = { for name, repository in module.avatar : name => repository.name }
}
