# 音声の入力

- 状態：未定（作るかどうかを決めていない）
- 下調べの日付：2026-12-13

## 1. どんな機能か

チャットの入力欄で、話した言葉を文字にして入れられるようにします。文字にした内容は入力欄に入るだけで、送信は今までどおり利用者がボタンかEnterで行います。音声そのものは保存も送信もしません。

求めることは次のとおりです。

- 話している途中から、入力欄に文字が出る（話し終わるまで何も出ない形にしない）
- 日本語を文字にできる
- 主なブラウザ（Chrome、Safari、Firefox）で同じように動く
- 音声をAWSの外に出さない

## 2. 方式の案

### 2.1 文字起こしの仕組み

案：Amazon Transcribeのストリーミングを東京リージョン（ap-northeast-1）で使い、言語を`ja-JP`に固定します。

| 案 | よいところ | よくないところ |
|---|---|---|
| Amazon Transcribeのストリーミング（案） | AWSの中で完結し、権限をIAMで絞れる。`ja-JP`のストリーミングが東京リージョンで使える。途中の結果が届く | ブラウザで音声の形式の変換とイベントストリームのエンコードを書く。従量で費用がかかる |
| ブラウザのWeb Speech API（`SpeechRecognition`） | バックエンドもインフラも要らず、費用がかからない | Firefoxで使えない。Chromeは音声をブラウザの提供元のサーバーに送るので、音声がAWSの外に出る。ブラウザごとに精度と挙動が違う |
| OpenAIの文字起こしのAPI | 精度が高い | APIキーの管理が増え、音声がAWSの外に出る。途中の結果を受けるには別の仕組み（Realtime API）が要る |
| 録音をS3に上げ、Step FunctionsからTranscribeのバッチを呼ぶ | Step 6の仕組みを使える | 結果が出るまで数秒から数十秒かかり、入力の補助には遅い。音声をS3に保存することになる |

ClaudeのAPIは音声を入力に受け取らないので、文字起こしには使えません。

### 2.2 接続の資格情報の渡し方

案：ブラウザはTranscribeのWebSocket（`wss://transcribestreaming.ap-northeast-1.amazonaws.com:8443/stream-transcription-websocket`）に直接つなぎ、接続に使う署名付きのURL（SigV4のクエリの署名）をDjangoのAPIが作ります。音声はECSを通りません。

| 案 | よいところ | よくないところ |
|---|---|---|
| APIが署名付きのURLを作る（案） | 部品が増えない。言語や形式を署名で固定できる。URLを作る回数をAPIで制限できる | 夜間と休日にAPIを止めている間は使えない |
| CognitoのIDプールで、ブラウザに一時的な資格情報を渡す | APIを通らない | IDプールと、認証済みの利用者のロールが増える。ブラウザが資格情報を持つので、言語や形式を利用者が自由に変えられる。回数を制限しにくい |
| 音声をECSのWebSocketで受け、DjangoからTranscribeに送る | 資格情報がブラウザに出ない | 音声がECSを通り、チャットのWebSocketと同じタスクに負荷がかかる。タスクの入れ替えで録音が切れる |

## 3. 流れ

1. 利用者が入力欄のマイクのボタンを押す。
2. 画面がAPIを呼び、署名付きのURLをもらう。
3. 画面がマイクを開き、URLでTranscribeのWebSocketにつなぐ。
4. 画面はマイクの音声をAudioWorkletで受け、16 kHz、16ビット、リトルエンディアンのPCMに変え、イベントストリームの形にして送る。
5. Transcribeから届いた途中の結果（`IsPartial`がtrue）を入力欄に仮に出し、確定した結果で置き換える。
6. もう一度ボタンを押すか、60秒たつと、空の音声のイベントを送って最後の結果を待ち、接続を閉じる。

### 3.1 署名付きのURL

- 署名にはECSのタスクロールの資格情報を使います。タスクロールには`transcribe:StartStreamTranscriptionWebSocket`だけを足します。
- 言語（`language-code=ja-JP`）、音声の形式（`media-encoding=pcm`）、サンプルレート（`sample-rate=16000`）は署名に含めるので、画面の側からは変えられません。
- URLはマイクのボタンを押すたびに新しく作ります。前のURLは使い回しません。
- 有効期限（`X-Amz-Expires`）は、Transcribeの上限の300秒にします。300秒はAPIがURLを作った時刻から数えます。ログインした時刻とは関係ありません。
- 有効期限は接続を始めるまでの期限です。つないだ後は、300秒を過ぎても文字起こしが続きます。録音の長さを決めるのは画面の60秒の上限と、Transcribeの1つの接続の上限（8時間）です。
- URLを作るAPIは利用者ごとの回数に上限を設けます。

## 4. 受け入れること

- 署名付きのURLは有効期限の300秒の間なら、受け取った利用者が画面の外から使えます。1つの接続は最大8時間続けられるので、画面の60秒の上限は守らせられません。費用はURLを作る回数の制限と、Step 7の請求のアラームで抑えます。
- 夜間と休日にAPIを止めている間は、音声の入力も使えません。チャット自体が使えない時間なので、受け入れます。
- Transcribeは既定では処理した音声をサービスの改善に使うことがあります（[Amazon Transcribe FAQs](https://aws.amazon.com/transcribe/faqs/)）。使わせないには、AWS OrganizationsのAIサービスのオプトアウトのポリシーを管理アカウントで有効にします。これは人の作業です。
- 今のCloudFrontの応答ヘッダー（`Managed-SecurityHeadersPolicy`）にはContent-Security-Policyがないので、接続先の追加は要りません。CSPを足すときは、`connect-src`にTranscribeのエンドポイントを入れます。

## 5. 公式の文書で確かめたこと（2026-12-13）

- `ja-JP`はbatchとstreamingの両方に対応し、東京リージョンでのストリーミングの制限の対象外です（[Supported languages](https://docs.aws.amazon.com/transcribe/latest/dg/supported-languages.html)）。
- 東京リージョンのストリーミングのエンドポイントは`transcribestreaming.ap-northeast-1.amazonaws.com`です（[Amazon Transcribe endpoints and quotas](https://docs.aws.amazon.com/general/latest/gr/transcribe.html)）。
- 署名付きURLの`X-Amz-Expires`の上限は300秒、要るIAMのアクションは`transcribe:StartStreamTranscriptionWebSocket`です（[Setting up a WebSocket stream](https://docs.aws.amazon.com/transcribe/latest/dg/streaming-setting-up.html)）。
- 同時のストリームの数の既定のクォータはリージョンごとに25です（[Amazon Transcribe endpoints and quotas](https://docs.aws.amazon.com/general/latest/gr/transcribe.html)）。
- 1つの接続は最大8時間続けられます（[Amazon Transcribe FAQs](https://aws.amazon.com/transcribe/faqs/)）。
- 料金は秒単位で、最小の課金はありません。無料利用枠は最初の12か月に月60分です（[Amazon Transcribe Pricing](https://aws.amazon.com/transcribe/pricing/)）。

## 6. 決まっていないこと

- 東京リージョンの1分あたりの単価。料金のページでリージョンを選ぶ形になっていて、まだ確かめていません。
- URLを作る回数の上限の値（案は1時間に30回）と、数え方。今の設定には`CACHES`がないので、DRFのスロットリングはECSのタスクとワーカーごとに数えることになり、実際の上限は値にその数を掛けたものになります。これを受け入れるか、DBで数えるかを決めます。
- `transcribe:StartStreamTranscriptionWebSocket`でリソースを絞れるか。
- 作業計画のどこに入れるか。

## 7. 作るときの作業の分け方

作ると決めたら、次の5つのissueに分けます。AとBは並べて進められます。

| 順 | 作業 | 依存 |
|---|---|---|
| A | 署名付きのURLを作るAPI（`POST /api/transcription/stream-url/`）を足す。設定`TRANSCRIBE_REGION`が空なら503、回数の上限を超えたら429を返す | なし |
| B | stgとprdのAPIのタスクロールにTranscribeのストリーミングの権限を足し、タスク定義に`TRANSCRIBE_REGION`を足す | なし |
| C | ブラウザの音声をTranscribeに送り、結果を受け取るフックを`frontend/src/hooks/`に作る。イベントストリームは`@smithy/eventstream-codec`（Apache-2.0）で扱う | A |
| D | `MessageField`の送信のボタンの横にマイクのボタン（`ToggleButton`）を足し、途中と確定の文字を入力欄に入れる。エラーはインラインの`Alert`で出す | C |
| E | 人の作業：AIサービスのオプトアウトのポリシーを有効にし、stgとprdのChrome、Safari、Firefoxで確かめる。ADRを決定にし、[構成の全体像](../../design/architecture.md)に音声の入力の経路を足す | A, B, D |
