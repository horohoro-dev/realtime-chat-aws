# リポジトリの名前は rc-<サービス>-<env>。mk/aws.mk の IMAGE_REPOSITORY_URI と合わせる
module "backend" {
  source                    = "../ecr_unit"
  name                      = "rc-backend-${var.env}"
  keep_image_count          = var.keep_image_count
  keep_deployed_image_count = var.keep_deployed_image_count
}

module "step_functions" {
  source                    = "../ecr_unit"
  for_each                  = toset(var.step_functions)
  name                      = "rc-${each.key}-${var.env}"
  keep_image_count          = var.keep_image_count
  keep_deployed_image_count = var.keep_deployed_image_count
}

module "avatar" {
  source                    = "../ecr_unit"
  for_each                  = toset(var.avatar)
  name                      = "rc-${each.key}-${var.env}"
  keep_image_count          = var.keep_image_count
  keep_deployed_image_count = var.keep_deployed_image_count
}

# state の module.step_functions["avatar-image"] を、リポジトリを作り直さずに module.avatar["avatar-image"] に引き継ぐ。
# stg と prd の両方で apply し終えるまで消さない
moved {
  from = module.step_functions["avatar-image"]
  to   = module.avatar["avatar-image"]
}
