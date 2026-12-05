resource "aws_ecr_repository" "main" {
  name                 = var.name
  image_tag_mutability = var.image_tag_mutability

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = {
    Name = var.name
  }
}

resource "aws_ecr_lifecycle_policy" "main" {
  repository = aws_ecr_repository.main.name
  policy = jsonencode({
    # 優先度の高いルールのタグの条件に合うイメージは、後のルールでは消えない。
    # デプロイしたイメージ（deployed- のタグ）は、ルール1で数を決めて残す。
    # ルール2はデプロイしたイメージも数に入れるので、デプロイしたイメージが新しいほうに多いと、それ以外のイメージは keep_image_count より少なく残る。
    # 数は push した日時の新しい順に数える。後からタグを足しても push の日時は変わらない
    rules = [
      {
        rulePriority = 1
        description  = "Keep the latest ${var.keep_deployed_image_count} deployed images"
        selection = {
          tagStatus     = "tagged"
          tagPrefixList = [var.deployed_tag_prefix]
          countType     = "imageCountMoreThan"
          countNumber   = var.keep_deployed_image_count
        }
        action = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "Keep the latest ${var.keep_image_count} images"
        selection = {
          tagStatus   = "any"
          countType   = "imageCountMoreThan"
          countNumber = var.keep_image_count
        }
        action = { type = "expire" }
      },
    ]
  })
}
