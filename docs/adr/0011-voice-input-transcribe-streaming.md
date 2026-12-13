# ADR-0011 音声の入力を、Amazon Transcribe のストリーミングで文字にする

- 状態：提案
- 日付：2026-12-13

## 背景

チャットの入力欄で、話した言葉を文字にして入れられるようにします。文字にした内容は入力欄に入るだけで、送信は今までどおり利用者がボタンか Enter で行います。音声そのものは保存も送信もしません。

求めることは次のとおりです。

- 話している途中から、入力欄に文字が出る（話し終わるまで何も出ない形にしない）
- 日本語を文字にできる
- 主なブラウザ（Chrome、Safari、Firefox）で同じように動く
- 音声を AWS の外に出さない

前提は次のとおりです。

- API は ECS の Django で動き、夜間と休日（3:00〜12:00）は止めます（[構成の全体像](../design/architecture.md)の 4.1）。
- 利用者は Cognito でログインし、API は Cookie のセッションで認証します（[構成の全体像](../design/architecture.md)の 3.7）。
- API Gateway は使いません（[構成の全体像](../design/architecture.md)の 3.4）。
- Claude の API は音声を入力に受け取らないので、文字起こしには使えません。

## 決定

- 文字起こしは Amazon Transcribe のストリーミングを、東京リージョン（ap-northeast-1）で使います。言語は `ja-JP` に固定します。
- ブラウザは Transcribe の WebSocket（`wss://transcribestreaming.ap-northeast-1.amazonaws.com:8443/stream-transcription-websocket`）に直接つなぎます。音声は ECS を通りません。
- 接続に使う署名付きの URL（SigV4 のクエリの署名）は、ログインした利用者の求めに応じて API が作ります。署名には ECS のタスクロールの資格情報を使い、タスクロールには `transcribe:StartStreamTranscriptionWebSocket` だけを足します。
  - URL の有効期限は、Transcribe の上限の 300 秒にします。期限は接続を始めるまでのもので、つないだ後の文字起こしは続けられます。
  - 言語、音声の形式（`media-encoding=pcm`）、サンプルレート（16000）は署名に含めるので、ブラウザ側では変えられません。
  - URL を作る API は、利用者ごとの回数に上限を設けます。
- ブラウザは、マイクの音声を AudioWorklet で受け、16 kHz、16 ビット、リトルエンディアンの PCM に変え、イベントストリームの形にして送ります。途中の結果（`IsPartial` が true）は入力欄に仮に出し、確定した結果で置き換えます。
- 1回の録音は画面の側で 60 秒で止めます。

## 検討した案

### 文字起こしの仕組み

| 案 | よいところ | よくないところ |
|---|---|---|
| Amazon Transcribe のストリーミング（採用） | AWS の中で完結し、権限を IAM で絞れる。`ja-JP` のストリーミングが東京リージョンで使える。途中の結果が届く | ブラウザで音声の形式の変換とイベントストリームのエンコードを書く。従量で費用がかかる |
| ブラウザの Web Speech API（`SpeechRecognition`） | バックエンドもインフラも要らず、費用がかからない | Firefox で使えない。Chrome は音声をブラウザの提供元のサーバーに送るので、音声が AWS の外に出る。ブラウザごとに精度と挙動が違う |
| OpenAI の文字起こしの API | 精度が高い | API キーの管理が増え、音声が AWS の外に出る。途中の結果を受けるには別の仕組み（Realtime API）が要る |
| 録音を S3 に上げ、Step Functions から Transcribe のバッチを呼ぶ | Step 6 の仕組みを使える | 結果が出るまで数秒から数十秒かかり、入力の補助には遅い。音声を S3 に保存することになる |

### 接続の資格情報の渡し方

| 案 | よいところ | よくないところ |
|---|---|---|
| API が署名付きの URL を作る（採用） | 部品が増えない。言語や形式を署名で固定できる。URL を作る回数を API で制限できる | 夜間と休日に API を止めている間は使えない |
| Cognito の ID プールで、ブラウザに一時的な資格情報を渡す | API を通らない | ID プールと、認証済みの利用者のロールが増える。ブラウザが資格情報を持つので、言語や形式を利用者が自由に変えられる。回数を制限しにくい |
| 音声を ECS の WebSocket で受け、Django から Transcribe に送る | 資格情報がブラウザに出ない | 音声が ECS を通り、チャットの WebSocket と同じタスクに負荷がかかる。タスクの入れ替えで録音が切れる |

### 公式の文書で確かめたこと（2026-12-13）

- `ja-JP` は batch と streaming の両方に対応し、東京リージョンでのストリーミングの制限の対象外です（[Supported languages](https://docs.aws.amazon.com/transcribe/latest/dg/supported-languages.html)）。
- 東京リージョンのストリーミングのエンドポイントは `transcribestreaming.ap-northeast-1.amazonaws.com` です（[Amazon Transcribe endpoints and quotas](https://docs.aws.amazon.com/general/latest/gr/transcribe.html)）。
- 署名付き URL の `X-Amz-Expires` の上限は 300 秒、要る IAM のアクションは `transcribe:StartStreamTranscriptionWebSocket` です（[Setting up a WebSocket stream](https://docs.aws.amazon.com/transcribe/latest/dg/streaming-setting-up.html)）。
- 同時のストリームの数の既定のクォータは、リージョンごとに 25 です（[Amazon Transcribe endpoints and quotas](https://docs.aws.amazon.com/general/latest/gr/transcribe.html)）。
- 料金は秒単位で、最小の課金はありません。無料利用枠は、最初の 12 か月に月 60 分です（[Amazon Transcribe Pricing](https://aws.amazon.com/transcribe/pricing/)）。東京リージョンの1分あたりの単価は、料金のページでリージョンを選ぶ形になっていて、まだ確かめていません。

## 結果

- バックエンドに署名付きの URL を作る API が、フロントエンドに録音と送信の処理とマイクのボタンが増えます。インフラの変化は、API のタスクロールの権限だけです。
- 夜間と休日に API を止めている間は、音声の入力も使えません。チャット自体が使えない時間なので、受け入れます。
- 受け入れること：署名付きの URL は、有効期限の 300 秒の間なら、受け取った利用者が画面の外から使えます。1つの接続は最大 8 時間続けられるので、画面の 60 秒の上限は守らせられません。費用の上限は、URL を作る回数の制限と、Step 7 の請求のアラームで抑えます。
- Transcribe は、既定では処理した音声をサービスの改善に使うことがあります（[Amazon Transcribe FAQs](https://aws.amazon.com/transcribe/faqs/)）。使わせないには、AWS Organizations の AI サービスのオプトアウトのポリシーを、管理アカウントで有効にします。これは人の作業にします。
- 今の CloudFront の応答ヘッダーには Content-Security-Policy がないので、接続先の追加は要りません。CSP を足すときは、`connect-src` に Transcribe のエンドポイントを入れます。
- この ADR が決定になったら、[構成の全体像](../design/architecture.md)の構成図と 3 章に、音声の入力の経路を足します。
