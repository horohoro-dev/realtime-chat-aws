# Step 1のアプリの設計

作成日：2026-11-25

[作業計画](../roadmap.md)のStep 1（アプリの最小限）で作るものの仕様です。ローカルで2つのブラウザから同じルームにメッセージを送り合えるところまでを作ります。

この文書はStep 1の時点の仕様で、後のStepで次のように変わっています。今の振る舞いはそれぞれの文書を見てください。

- メッセージの受信：3秒ごとのポーリングからWebSocketに変わりました（Step 5。[構成の全体像](architecture.md)の3.1）。
- ログイン：stgとprdはCognitoで、ログインのボタンは`/api/login/`に飛びます。初めてログインした利用者は利用者名を決めます（Step 3。[構成の全体像](architecture.md)の3.7）。`User`に`cognito_sub`と`username_chosen`が増えました。
- 添付ファイル：メッセージに画像、動画、PDFを付けられます（Step 6。[Step 6の添付ファイルの設計](step6-attachments.md)）。
- 利用者の名前：利用者名はサーバーが振るIDと、変えられる表示名に分かれ、`username_chosen`はなくなりました。APIの利用者の形は`{ id, public_id, display_name }`になり、招待は`public_id`で行います（[IDと表示名の設計](user-id.md)）。

## 1. 範囲

作るもの：

- 仮のログイン（Djangoのユーザーとセッション）
- ルームの作成と一覧
- ルームへのメンバーの招待
- ルームの中でのメッセージの送受信。新しいメッセージは3秒ごとのポーリングで取ります
- 画面は3つ：ルームの一覧、ルームの作成、チャット

作らないもの：

- 画面の装飾、検索、既読、通知、メッセージの編集と削除
- ルームからの退出、メンバーの削除、ルームの削除
- 添付ファイル（Step 6）、WebSocket（Step 5）、Cognito（Step 3）
- 古いメッセージを遡って読むこと。チャット画面には最新の50件だけを出します

## 2. 仮のログイン

Step 3でCognitoに置き換えるまでの仮の仕組みです。画面は作らず、Djangoにある部品で済ませます。

- ログインの画面はDRFのログインの画面（`rest_framework.urls`）を`/api/auth/`に置いて使います。URLは`/api/auth/login/`と`/api/auth/logout/`です。`/api/`の下に置くので、Viteの開発サーバーのプロキシの設定（`/api`）をそのまま使えます。
- ログインするとセッションのCookieが付きます。APIの認証はDRFの`SessionAuthentication`だけにし、既定で全APIにログインを求めます（`IsAuthenticated`）。
- 書き込みのAPI（POST）にはCSRFトークンが要ります。フロントエンドはCookieの`csrftoken`を読み、`X-CSRFToken`のヘッダーで送ります。この処理は`src/api/client.ts`に置きます。
- 利用者は`make -C backend createsuperuser`と管理画面（`/admin/`）で作ります。
- 仮のログイン（`/api/auth/`）と管理画面（`/admin/`）は、`local`、`test`、`e2e`の設定でだけ使えます。AWSの環境の設定（`config.settings.deployed`）ではURLに含めず、404を返します（[構成の全体像](architecture.md)の3.7）。
- 未ログインでAPIを呼ぶと403が返ります。フロントエンドは`GET /api/me/`が403のとき、ログインの画面へのリンクを`Alert`で出します。

利用者のモデルは最初から独自のもの（`accounts.User`。`AbstractUser`を継承し、項目は足さない）にします。Djangoの公式の文書が、プロジェクトの開始時に独自の利用者のモデルにすることを勧めているためです。あとから変えると、マイグレーションの作り直しが要ります。Step 3でCognitoの利用者のIDを持たせるときもこのモデルに項目を足します。

すでにマイグレーションを実行したローカルのDBにはDjangoの標準の利用者のモデルを前提にしたマイグレーション（`admin`、`auth`など）が適用されています。独自の利用者のモデルに切り替えたあとにこのDBでマイグレーションを実行すると、Djangoが`InconsistentMigrationHistory`で止まります。ローカルのDBには残すべきデータがないので、切り替えるときはDBを作り直します（リポジトリの直下で`docker compose down -v`を実行してPostgreSQLのボリュームを消してから、`make db-up`と`make -C backend migrate`）。`POSTGRES_PORT`でポートを変えている場合は、`make db-up`にも同じ`POSTGRES_PORT`を付け、`DATABASE_URL`を同じポートに合わせます（[ローカルでの動かし方](../development/local-setup.md)の手順3）。この手順は`docs/development/local-setup.md`にも書きます。

## 3. モデル

Djangoのアプリは`backend/apps/`の下に置きます。

| アプリ | モデル | 内容 |
|---|---|---|
| `apps.accounts` | `User` | 利用者。`AbstractUser`のまま |
| `apps.rooms` | `Room` | ルーム |
| `apps.rooms` | `Membership` | ルームとメンバーの組 |
| `apps.rooms` | `Message` | メッセージ |

### 3.1 Room

| 項目 | 型 | 決まり |
|---|---|---|
| `id` | BigAutoField | |
| `name` | CharField | 1〜50文字。前後の空白は除く。同じ名前のルームがあってもよい |
| `created_by` | ForeignKey(User) | 作った人。`on_delete=PROTECT` |
| `created_at` | DateTimeField | 作った日時（`auto_now_add`） |

### 3.2 Membership

| 項目 | 型 | 決まり |
|---|---|---|
| `id` | BigAutoField | |
| `room` | ForeignKey(Room) | `on_delete=CASCADE` |
| `user` | ForeignKey(User) | `on_delete=CASCADE` |
| `joined_at` | DateTimeField | 加わった日時（`auto_now_add`） |

- `room`と`user`の組は一意にします（`UniqueConstraint`）。
- ルームを作った人は作ると同時にメンバーになります。ルームの作成とメンバーの登録は1つのトランザクションで行います。
- メンバーに役割（管理者など）はありません。メンバーならだれでも招待できます。

### 3.3 Message

| 項目 | 型 | 決まり |
|---|---|---|
| `id` | BigAutoField | |
| `room` | ForeignKey(Room) | `on_delete=CASCADE` |
| `sender` | ForeignKey(User) | 送った人。`on_delete=PROTECT` |
| `body` | TextField | 1〜2000文字。前後の空白は除く |
| `created_at` | DateTimeField | 送った日時（`auto_now_add`） |

- `room`と`id`の組に索引を張ります。ルームの最新のメッセージを取る問い合わせに使います。

## 4. API

すべて`/api/`の下に置き、ログインを求めます。応答はJSONです。スキーマはdrf-spectacularで`api/openapi.yaml`に出し、フロントエンドの型（`src/api/schema.d.ts`）を生成します（`make api`）。

| メソッドとURL | 内容 | 成功 |
|---|---|---|
| `GET /api/me/` | ログイン中の利用者 | 200 |
| `GET /api/rooms/` | 自分がメンバーのルームの一覧。新しく作られた順 | 200 |
| `POST /api/rooms/` | ルームを作る。作った人がメンバーになる | 201 |
| `GET /api/rooms/{room_id}/` | ルームの詳細 | 200 |
| `GET /api/rooms/{room_id}/members/` | メンバーの一覧。加わった順 | 200 |
| `POST /api/rooms/{room_id}/members/` | 利用者名でメンバーを招待する | 201 |
| `GET /api/rooms/{room_id}/messages/` | 最新の50件のメッセージ。古い順に並べる | 200 |
| `POST /api/rooms/{room_id}/messages/` | メッセージを送る | 201 |

### 4.1 本文と応答の形

```text
User       { id, username }
Room       { id, name, created_by: User, created_at }
RoomRequest    { name }
Member     { user: User, joined_at }
MemberRequest  { username }
Message    { id, sender: User, body, created_at }
MessageRequest { body }
```

一覧はページ分けをせず、配列で返します。日時はISO 8601の文字列です。

### 4.2 失敗のときの応答

| 場合 | 状態コード |
|---|---|
| 未ログイン | 403 |
| ルームがない。または自分がそのルームのメンバーでない | 404 |
| 入力の誤り（名前や本文が空、長すぎる） | 400 |
| 招待する利用者がいない | 400（`username`の項目の誤り） |
| 招待する利用者がすでにメンバー | 400（`username`の項目の誤り） |

メンバーでないルームに403ではなく404を返すのは、ルームがあるかどうかをメンバーでない人に知らせないためです。

本文の形はDRFの既定のまま（`{"detail": "..."}`、または`{"項目名": ["..."]}`）にします。

## 5. 画面

React Routerでルートを分けます。部品はReact Aria ComponentsとTailwind CSSで作り、通知はトーストではなくインラインの`Alert`で出します。

| URL | 画面 | 内容 |
|---|---|---|
| `/rooms/:roomId` | チャット | メッセージの一覧と送信の欄。メンバーの一覧は見出しのボタンからダイアログで開く。招待も見出しのボタンから開くダイアログ |

`/`は画面を持たず、チャットの画面へ移るための入口です（ログインの直後や、上のバーの「チャット」のロゴを押したときに開きます）。

- 最後に開いたルームの`/rooms/:roomId`へ、履歴を置き換えて移ります（`/`を履歴に残しません）。
- 最後に開いたルームは、チャットの画面でルームを開くたびに、ブラウザの`localStorage`に利用者ごとのキー（`rc:last-room:<public_id>`）で保存します。`localStorage`が使えない（例外が出る）ときは、保存も読み出しもしません。
- 保存したルームがないとき、または`GET /api/rooms/`の一覧にそのルームがない（もうメンバーでない）ときは、一覧の先頭のルームを開きます。
- ルームに1つも入っていないときは、`/`のままチャットの画面の形（サイドバーと右の欄）を出し、右の欄に「まだルームがありません」、「新しいルーム」のボタン、招待してもらうための自分のIDとコピーのボタンを出します。

画面の幅が1024px未満のときは、サイドバーを隠し、上のバーの左に「ルームの一覧」のボタンを出します。

- 押すと、サイドバーが左から出て、上のバーの下の欄をすべて覆います。上のバーは覆いません。中身は広い画面のサイドバーと同じ（ルームの一覧と「新しいルーム」）です。
- 上のバーのボタンは押すたびに開閉します（`aria-expanded`で開いているかを伝えます）。ほかに、右上の「×」を押す、ルームを選ぶ、Escを押す、画面の幅が1024px以上になると閉じます。
- 開くとフォーカスをサイドバーに移し、閉じたら上のバーのボタンに戻します。開いている間は、覆われた下の欄に`inert`を付け、押せず、フォーカスも読み上げも届かないようにします。上のバーは開いている間も操作できます。
- 出るときだけ左から滑り込む動きを付け、閉じるときはすぐに消します。`prefers-reduced-motion`のときは、動きを付けません。

ルームは、画面を移らずにダイアログで作ります。

- サイドバー（広い画面のものと、引き出したもの）と、ルームがないときの案内の「新しいルーム」のボタンで、題が「新しいルーム」のダイアログを開きます。
- 名前を入れて作ると、ダイアログを閉じ、作ったルームの`/rooms/:roomId`へ移ります。引き出したサイドバーから開いたときは、サイドバーも閉じます。
- 作っている間は、作成のボタンを押せません。入力の誤り（400）は入力欄の下に、そのほかの失敗はダイアログを閉じずにインラインの`Alert`で出します。
- ダイアログの外側を押すか、Escを押すと、作らずに閉じ、開いたボタンにフォーカスを戻します。
- `/rooms/new`を開いたときは、`/`へ履歴を置き換えて移ります。

- どの画面でも、まず`GET /api/me/`でログインを確かめます。403なら、ログインの画面（`/api/auth/login/?next=`に今のURLを付けたもの）へのリンクを`Alert`で出します。
- チャットの画面はメッセージの一覧のクエリを3秒ごとに取り直します（TanStack Queryの`refetchInterval`）。送信が成功したら、そのクエリを無効にして取り直します。
- ルームがない、またはメンバーでない（404）ときは、「ルームが見つかりません」と一覧へのリンクを出します。
- 入力の誤り（400）は、該当する入力欄の下にメッセージを出します。

APIの呼び出しは`src/api/client.ts`（openapi-fetch）にまとめ、クエリとミューテーションは`src/api/queries/`に機能ごとのフックとして書きます（[フロントエンドの書き方の決まり](../development/frontend-rules.md)の3章）。

## 6. テスト

| 対象 | 道具 | 確かめること |
|---|---|---|
| API | pytestとpytest-django | 各APIの成功の応答。未ログインで403。メンバーでないと404。入力の誤りで400 |
| 画面 | Vitest、Testing Library、MSW | 各画面の表示、送信、エラーのときの`Alert` |
| 全体 | Playwright | 2人の利用者が別々のブラウザのコンテキストから同じルームにメッセージを送り合える |

Playwrightの全体のテストはバックエンドとPostgreSQLを動かして行います。CIでも動かすため、ワークフローのe2eのジョブにPostgreSQLのサービスコンテナとDjangoの起動を足します。

## 7. 作業の分け方

1つのPRで終わる大きさに分けた案です。issueにするときは`/tasks-to-issues`を使います。

| # | 作業 | 依存 |
|---|---|---|
| 1 | 独自の利用者のモデル（`apps.accounts`）、`/api/auth/`のログイン、`GET /api/me/`、認証と権限の既定値、ローカルのDBを作り直す手順 | なし |
| 2 | `apps.rooms`の3つのモデル、マイグレーション、管理画面への登録 | 1 |
| 3 | ルームのAPI（一覧、作成、詳細） | 2 |
| 4 | メンバーのAPI（一覧、招待） | 3 |
| 5 | メッセージのAPI（最新の50件、送信） | 3 |
| 6 | フロントエンドの足場：`src/api/client.ts`（CSRFトークン）、QueryClient、React Router、ログインの確認と未ログインの`Alert` | 1 |
| 7 | ルームの一覧と作成の画面 | 3、6 |
| 8 | チャットの画面（メッセージの一覧のポーリングと送信） | 5、6 |
| 9 | チャットの画面のメンバーの一覧と招待 | 4、8 |
| 10 | Playwrightの2人のやり取りのテストと、CIのe2eのジョブへのバックエンドの追加 | 7、8、9 |

APIのissue（3〜5）では、`make api`で`api/openapi.yaml`と`src/api/schema.d.ts`も更新します。
