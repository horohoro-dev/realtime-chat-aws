locals {
  env       = "stg"
  region    = "ap-northeast-1"
  base_host = "stg.horohoro-dev-rc.com"
  public_subnet_ids = {
    "1a" = module.subnet.id_public_1a
    "1c" = module.subnet.id_public_1c
  }
  private_subnet_ids = {
    "1a" = module.subnet.id_private_1a
    "1c" = module.subnet.id_private_1c
  }
}
