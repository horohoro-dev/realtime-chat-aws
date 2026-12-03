resource "terraform_data" "ci_failure_check" {
  input = local.undeclared_value_for_ci_failure_check
}
