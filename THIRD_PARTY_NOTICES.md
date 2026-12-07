# 第三者のライセンス

このリポジトリには、ほかのリポジトリから取り込んだファイルがあります。取り込んだファイルのあるフォルダには、元のライセンスの全文を `LICENSE` として置いています。

| 場所 | 元のリポジトリ | ライセンス | 著作権者 | 変更 |
|---|---|---|---|---|
| `.claude/skills/impeccable/` | [pbakaus/impeccable](https://github.com/pbakaus/impeccable)（`.claude/skills/impeccable/`、コミット `2fc5e14`） | Apache-2.0 | Paul Bakaus | なし |
| `.claude/skills/impeccable/scripts/modern-screenshot.umd.js` | [qq15725/modern-screenshot](https://github.com/qq15725/modern-screenshot)（npm の 4.7.0 の `dist/index.js`） | MIT | wxm | なし |
| `.claude/skills/impeccable/reference/ios.md`、`reference/android.md` | [ehmo/platform-design-skills](https://github.com/ehmo/platform-design-skills) | MIT | ehmo | なし |
| `.claude/skills/html/` | [mathbullet/skills](https://github.com/mathbullet/skills)（`plugins/html/skills/html/`） | MIT | mathbullet | あり |
| `.claude/skills/ja-text-communication/` | [mathbullet/skills](https://github.com/mathbullet/skills)（`plugins/ja-text-communication/skills/ja-text-communication/`） | MIT | mathbullet | なし |
| `.claude/skills/stop-ai-slop-jp/` | [iKora128/stop-ai-slop-jp](https://github.com/iKora128/stop-ai-slop-jp) | MIT | Daichi Nagashima | なし |

- 「変更」が「あり」のフォルダのファイルは、元のファイルをこのリポジトリに合わせて書き換えたものです。`theme.js` は元のリポジトリにはないファイルです。
- `.claude/skills/impeccable/` には、元のリポジトリの `LICENSE` と `NOTICE.md` を置いています。`NOTICE.md` は、この skill の一部が [ehmo/platform-design-skills](https://github.com/ehmo/platform-design-skills)（MIT）をもとにしていることを示します。
- `.claude/skills/impeccable/` は、表にある modern-screenshot と platform-design-skills のファイルを含みます。impeccable の上流が同梱しているもので、ライセンスの全文は取り込んだファイルの隣に置いています。
  - `scripts/modern-screenshot.umd.js` は、npm の modern-screenshot 4.7.0 の `dist/index.js` そのものです。ライセンスの全文は `scripts/modern-screenshot.LICENSE` にあります。
  - `reference/ios.md` と `reference/android.md` は、impeccable の上流が platform-design-skills をもとに書き直したものです。ライセンスの全文は `reference/platform-design-skills.LICENSE` にあります。
- [kayac/ecspresso](https://github.com/kayac/ecspresso)（MIT、KAYAC Inc.）は CI とデプロイでコマンドとして使い、ファイルはこのリポジトリに含めていません。
- [suzuki-shunsuke/pinact](https://github.com/suzuki-shunsuke/pinact)（MIT、Shunsuke Suzuki）は CI でコマンドとして使い、ファイルはこのリポジトリに含めていません。
- [FFmpeg](https://ffmpeg.org/)（LGPL-3.0-or-later、the FFmpeg developers）は、動画のサムネイルの Lambda（`backend/ops/step-functions/thumbnail-video/`）でコマンドとして使い、ファイルはこのリポジトリに含めていません。コンテナイメージのビルドのときに公式のソースの tar を取ってきて（版とチェックサムは `Dockerfile` に固定）、GPL と nonfree の機能を付けずにビルドします。
  - 動画の圧縮の ECS のタスク（`backend/ops/step-functions/compress-video/`）でも、同じようにビルドしてコマンドとして使います。こちらは OpenSSL を使わず、`--enable-version3` を付けないので、LGPL-2.1-or-later のビルドになります。H.264 のエンコーダーは、GPL の libx264 ではなく、下の OpenH264 を組み込みます。
- [OpenH264](https://github.com/cisco/openh264)（BSD-2-Clause、Cisco Systems, Inc.）は、動画の圧縮の ECS のタスク（`backend/ops/step-functions/compress-video/`）の ffmpeg に、H.264 のエンコーダーとして静的にリンクします。ファイルはこのリポジトリに含めていません。コンテナイメージのビルドのときに GitHub のリポジトリのタグを取ってきて（版とコミットの SHA は `Dockerfile` に固定）、ソースからビルドします。
  - ソースからビルドした OpenH264 は、Cisco が配るバイナリと違い、Cisco が費用を負担する H.264 の特許のライセンスの対象になりません。特許のライセンスが要るかどうかは、使い方と配り方によるので、利用者が判断します。
- [pypdfium2](https://github.com/pypdfium2-team/pypdfium2)（Apache-2.0 か BSD-3-Clause。中の PDFium は BSD-3-Clause と Apache-2.0）は、PDF のサムネイルの Lambda（`backend/ops/step-functions/thumbnail-pdf/`）の Python の依存として、イメージのビルドのときに PyPI から入れます。ファイルはこのリポジトリに含めていません。
