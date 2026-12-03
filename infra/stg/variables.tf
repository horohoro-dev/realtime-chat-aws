locals {
  env = "stg"
    public_subnet_ids = [
    module.subnet.id_public_1a,
    module.subnet.id_public_1c,
  ]
  private_subnet_ids = [
    module.subnet.id_private_1a,
    module.subnet.id_private_1c,
  ]
}
