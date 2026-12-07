data "aws_region" "current" {}

# ゲートウェイエンドポイントは料金がかからない。
# 付けたルートテーブルのサブネットから S3 への通信は、NAT インスタンスを通らずにこのエンドポイントを通る
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = var.vpc_id
  service_name      = "com.amazonaws.${data.aws_region.current.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = var.s3_route_table_ids

  tags = {
    Name = "rc-vpce-s3-${var.env}"
  }
}
