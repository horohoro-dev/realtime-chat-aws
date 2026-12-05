# リポジトリの名前は rc-<サービス>-<env>。mk/aws.mk の IMAGE_REPOSITORY_URI と合わせる
module "backend" {
  source                    = "../ecr_unit"
  name                      = "rc-backend-${var.env}"
  keep_image_count          = var.keep_image_count
  keep_deployed_image_count = var.keep_deployed_image_count
}
