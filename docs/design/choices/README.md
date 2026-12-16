# 技術の選択の理由

作成日：2026-12-16

このフォルダには、構成に取り入れたサービスや道具ごとに、取り入れた理由、メリット、デメリットをまとめます。構成を初めて見る人が「なぜこの形なのか」を1つのファイルで追えるようにするためのものです。

[ADR](../../adr/README.md)との違いは次のとおりです。

| | ADR | このフォルダ |
|---|---|---|
| 単位 | 1件の判断 | 1つのサービスや道具 |
| 書くこと | 背景、決定、検討した案、結果 | 取り入れた理由、メリット、デメリット（引き換えにしたこと） |
| 決めたことを変えるとき | 新しいADRを作り、元のADRを置き換える | ファイルを書き直す |

決めた経緯と比べた案の細部はADRに書きます。このフォルダのファイルは、冒頭の「元にした文書」にそのADRと設計文書を挙げます。

## 一覧

| ファイル | 内容 |
|---|---|
| [ecspresso-lambroll.md](ecspresso-lambroll.md) | ECSのデプロイにecspresso、Lambdaのデプロイにlambrollを使う理由と、それで良くなったこと |
| [attachments-step-functions.md](attachments-step-functions.md) | 添付ファイルの処理を、アプリのあるECSではなくStep FunctionsとLambdaで行うメリットとデメリット |
| [cognito.md](cognito.md) | ログインにCognitoを使うメリットとデメリット |
| [elasticache.md](elasticache.md) | ElastiCacheを置くメリットと、このアプリでElastiCacheがしていること |
| [ecs.md](ecs.md) | アプリ本体をECS（Fargate）で動かす理由 |
| [cloudfront.md](cloudfront.md) | このアプリでのCloudFrontの役割 |
| [cicd.md](cicd.md) | CI/CDのワークフローがそれぞれ何をしているかと、関係のある変更のときだけ動かす仕組み |

## 書き方

- ファイル名は、サービスや道具の英語の短い名前にします。
- 見出しは、少なくとも「理由（またはメリット）」と「デメリット（または引き換えにしたこと）」を置きます。
- 冒頭に「元にした文書」を書きます。元になるADRがないときは、そのことを書きます。
