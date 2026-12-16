# 第三者のライセンス

このリポジトリには、ほかのリポジトリから取り込んだファイルがあります。取り込んだファイルのあるフォルダには、元のライセンスの全文を`LICENSE`として置いています。

| 場所 | 元のリポジトリ | ライセンス | 著作権者 | 変更 |
|---|---|---|---|---|
| `.claude/skills/impeccable/` | [pbakaus/impeccable](https://github.com/pbakaus/impeccable)（`.claude/skills/impeccable/`、コミット`2fc5e14`） | Apache-2.0 | Paul Bakaus | なし |
| `.claude/skills/impeccable/scripts/modern-screenshot.umd.js` | [qq15725/modern-screenshot](https://github.com/qq15725/modern-screenshot)（npmの4.7.0の`dist/index.js`） | MIT | wxm | なし |
| `.claude/skills/impeccable/reference/ios.md`、`reference/android.md` | [ehmo/platform-design-skills](https://github.com/ehmo/platform-design-skills) | MIT | ehmo | なし |
| `.claude/skills/html/` | [mathbullet/skills](https://github.com/mathbullet/skills)（`plugins/html/skills/html/`） | MIT | mathbullet | あり |
| `.claude/skills/ja-text-communication/` | [mathbullet/skills](https://github.com/mathbullet/skills)（`plugins/ja-text-communication/skills/ja-text-communication/`） | MIT | mathbullet | あり |
| `.claude/skills/stop-ai-slop-jp/` | [iKora128/stop-ai-slop-jp](https://github.com/iKora128/stop-ai-slop-jp) | MIT | Daichi Nagashima | あり |

- 「変更」が「あり」のフォルダのファイルは、元のファイルをこのリポジトリに合わせて書き換えたものです。`theme.js`は元のリポジトリにはないファイルです。
- `.claude/skills/ja-text-communication/SKILL.md`には、読点と半角スペースの決まり（I節）を足し、本文の英数字と日本語の間の半角スペースを除いています。
- `.claude/skills/stop-ai-slop-jp/`には、`SKILL.md`のルールとクイックチェック、`references/phrases.md`の「機械的なアーティファクト」に、英数字と日本語の間の半角スペースと、打ちすぎた読点の項目を足しています。`SKILL.md`の本文の英数字と日本語の間の半角スペースも除いています。
- `.claude/skills/impeccable/`には、元のリポジトリの`LICENSE`と`NOTICE.md`を置いています。`NOTICE.md`は、このskillの一部が[ehmo/platform-design-skills](https://github.com/ehmo/platform-design-skills)（MIT）をもとにしていることを示します。
- `.claude/skills/impeccable/`は、表にあるmodern-screenshotとplatform-design-skillsのファイルを含みます。impeccableの上流が同梱しているもので、ライセンスの全文は取り込んだファイルの隣に置いています。
  - `scripts/modern-screenshot.umd.js`は、npmのmodern-screenshot 4.7.0の`dist/index.js`そのものです。ライセンスの全文は`scripts/modern-screenshot.LICENSE`にあります。
  - `reference/ios.md`と`reference/android.md`は、impeccableの上流がplatform-design-skillsをもとに書き直したものです。ライセンスの全文は`reference/platform-design-skills.LICENSE`にあります。
- [kayac/ecspresso](https://github.com/kayac/ecspresso)（MIT、KAYAC Inc.）はCIとデプロイでコマンドとして使い、ファイルはこのリポジトリに含めていません。
- [fujiwara/lambroll](https://github.com/fujiwara/lambroll)（MIT、FUJIWARA Shunichiro）はデプロイでコマンドとして使い、ファイルはこのリポジトリに含めていません。
- [suzuki-shunsuke/pinact](https://github.com/suzuki-shunsuke/pinact)（MIT、Shunsuke Suzuki）はCIでコマンドとして使い、ファイルはこのリポジトリに含めていません。
- [FFmpeg](https://ffmpeg.org/)（LGPL-2.1-or-later、the FFmpeg developers）は、動画の圧縮とサムネイルのLambda（`backend/ops/step-functions/compress-video/`）でコマンドとして使い、ファイルはこのリポジトリに含めていません。コンテナイメージのビルドのときに公式のソースのtarを取ってきて（版とチェックサムは`Dockerfile`に固定）、GPLとnonfreeの機能を付けずにビルドします。OpenSSLを使わず、`--enable-version3`を付けないので、LGPL-2.1-or-laterのビルドになります。H.264のエンコーダーは、GPLのlibx264ではなく、下のOpenH264を組み込みます。
- [OpenH264](https://github.com/cisco/openh264)（BSD-2-Clause、Cisco Systems, Inc.）は、動画の圧縮とサムネイルのLambda（`backend/ops/step-functions/compress-video/`）のffmpegに、H.264のエンコーダーとして静的にリンクします。ファイルはこのリポジトリに含めていません。コンテナイメージのビルドのときにGitHubのリポジトリのタグを取ってきて（版とコミットのSHAは`Dockerfile`に固定）、ソースからビルドします。
  - ソースからビルドしたOpenH264は、Ciscoが配るバイナリと違い、Ciscoが費用を負担するH.264の特許のライセンスの対象になりません。特許のライセンスが要るかどうかは使い方と配り方によるので、利用者が判断します。
- [pypdfium2](https://github.com/pypdfium2-team/pypdfium2)（Apache-2.0かBSD-3-Clause。中のPDFiumはBSD-3-ClauseとApache-2.0）は、PDFのサムネイルのLambda（`backend/ops/step-functions/thumbnail-pdf/`）のPythonの依存として、イメージのビルドのときにPyPIから入れます。ファイルはこのリポジトリに含めていません。
