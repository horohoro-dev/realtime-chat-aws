# IDと表示名のissueの案

[IDと表示名](README.md)を作ると決めたときに登録するissueの案です。`.github/ISSUE_TEMPLATE/task.yml`の見出しに合わせてあり、`/tasks-to-issues`でそのまま登録できます。

登録の前に、[README.md](README.md)の内容を`docs/design/`の設計文書（例：`docs/design/user-id.md`）に移し、issueの「参照する設計文書」をその文書の章に書き換えます。

| 順 | 題名 | 依存 |
|---|---|---|
| A | IDと表示名をバックエンドに足し、招待をIDで行う | なし |
| B | 画面を表示名とIDに切り替える | A |

AとBは、同じ日に続けてdevelopにマージします。Aだけがdevelopに入ると、stgの画面が`username`を読めずに壊れるためです。issue-loopはPRをマージしないので、人がAとBのPRがそろってからマージします。

---

## A. IDと表示名をバックエンドに足し、招待をIDで行う

### 背景

利用者名は最初に1回だけ決め、後から変えられない。招待も利用者名で行っている。サーバーが振るIDと、変えられる表示名に分ける。

### 要件

- `backend/apps/accounts/models.py`：`User`に`display_name`（`CharField`、最大30文字、`blank=True`、既定は空）を足し、`username_chosen`を消す。
- IDを作る関数を`backend/apps/accounts/`に置く。8文字で、使う文字は`23456789abcdefghjkmnpqrstuvwxyz`（31文字）。`secrets.choice`で作る。
- `backend/apps/accounts/views.py`の`_user_for_cognito`：新しい利用者の`username`にIDを入れ、`display_name`は空にする。`IntegrityError`で重複したら作り直し、5回続けて重複したら例外にする。
- マイグレーション（スキーマとデータ）：
  - `display_name`を足す。
  - `username_chosen`がTrueの利用者は、`display_name`に今の`username`の先頭30文字を入れる。`cognito_sub`が空の利用者も同じにする。
  - `cognito_sub`が空でない利用者は、`username`に新しいIDを入れる。IDを作る処理はマイグレーションの中に写す（マイグレーションからアプリのコードを読み込まない）。
  - `username_chosen`を消す。
  - `RunPython`に逆向きの処理を渡さず、戻せないマイグレーションにする。
- 表示名の検査：前後の空白を除いて1〜30文字。Unicodeの一般カテゴリが`Cc`の文字を含むと400。重複は許す。
- `GET /api/me/`：`id`、`public_id`（`username`の値）、`display_name`（空なら`null`）、`attachments_enabled`を返す。
- `PATCH /api/me/`：`{"display_name": "…"}`を受け、200で`GET /api/me/`と同じ形を返す。決まりに合わなければ400で`{"display_name": [...]}`。
- `POST /api/me/username/`と、そのシリアライザー（`UsernameSerializer`、`UsernameErrorSerializer`）を消す。
- `UserSerializer`：`id`、`public_id`、`display_name`を返す。メッセージ、メンバー、ルーム、WebSocketの利用者はこの形になる。
- `HasChosenUsername`を、`display_name`が空でない利用者だけを通す権限に変え、名前を`HasDisplayName`にする。`backend/apps/rooms/consumers.py`の`username_chosen`の確認も同じ条件にする。
- 招待（`MemberSerializer`）：`username`の代わりに`public_id`を受ける。前後の空白を除き、`username`が一致し、`is_active`で、`display_name`が空でない利用者を探す。誤りのキーと文言はREADME.mdの7.3のとおり。
- `backend/apps/accounts/admin.py`：`username_chosen`の代わりに`display_name`を出す。
- `backend/apps/e2e/management/commands/prepare_e2e.py`：E2Eの利用者に表示名を入れる。
- `make api`で`api/openapi.yaml`と`frontend/src/api/schema.d.ts`を作り直す。

### 完了要件

- [ ] Cognitoで初めてログインした利用者の`username`が、決まりに合う8文字のIDになり、`display_name`が空になるテストがある
- [ ] IDが重複したときに作り直すテストがある
- [ ] マイグレーションで、利用者名を決めたCognitoの利用者の利用者名が`display_name`に移り、`username`が新しいIDになるテストがある（テストは、マイグレーションの移し替えの関数を直接呼ぶ形でよい）
- [ ] `PATCH /api/me/`で、31文字、空白だけ、改行を含む表示名が400になり、ほかの人と同じ表示名が200になるテストがある
- [ ] 表示名が空の利用者が、ルームのAPIで403、WebSocketで接続を拒まれるテストがある
- [ ] 招待で、`public_id`が一致する利用者を招待でき、表示名を決めていない利用者と、いないIDが400になるテストがある
- [ ] `make lint`と`make test`が通る

### 対象外

- 画面の変更（B）
- 表示名の変更をWebSocketで配ること
- IDを変えるAPI

### 依存するissue

なし

### 参照する設計文書

- docs/ideas/user-id/README.mdの4〜7（設計文書に移した後は、その文書の同じ章）

---

## B. 画面を表示名とIDに切り替える

### 背景

Aで、APIが利用者の`username`を返さなくなり、`public_id`と`display_name`を返すようになる。画面をこの形に合わせる。

### 要件

- `frontend/src/api/queries/me.ts`：利用者名を決める処理を、`PATCH /api/me/`で表示名を変える処理に変える。誤りは`display_name`の欄の誤りとして返す。
- `frontend/src/pages/UsernamePage.tsx`を`DisplayNamePage.tsx`に変える。見出しは「表示名を決めてください」、説明に「IDは自動で決まります。プロフィールの画面で確かめられます」と出す。
- `frontend/src/layouts/RootLayout.tsx`：`display_name`が`null`のとき`DisplayNamePage`を出す。上の帯の名前を表示名にする。
- `frontend/src/hooks/useSignedInUser.ts`：`SignedInUser`を`display_name`が`string`の形にする。
- メッセージ、メンバーの一覧、招待した後の知らせの名前を表示名にする。メンバーの一覧は、表示名の下にIDを小さく等幅の文字で出す。
- 招待の欄（`frontend/src/pages/RoomMembers.tsx`、`frontend/src/api/queries/members.ts`）：見出しを「ID」にし、`public_id`を送る。誤りは`public_id`の欄に出す。
- `frontend/src/api/roomSocket.ts`：WebSocketの`sender`の検査を、`public_id`と`display_name`に変える。
- `frontend/src/components/ui/Avatar.tsx`：頭文字は表示名から、色はIDから決める。propsを`displayName`と`publicId`にする。
- テスト（`frontend/src/test/server.ts`の応答、各画面のテスト）とE2E（`frontend/e2e/`）を新しい形に直す。

### 完了要件

- [ ] 表示名が`null`の利用者に表示名を決める画面が出て、決めるとルームの一覧に進むテストがある
- [ ] メンバーの一覧に表示名とIDが出るテストがある
- [ ] 招待の欄にIDを入れて送ると、`public_id`を送るテストがある
- [ ] `Avatar`の色が、同じIDなら表示名が違っても同じになるテストがある
- [ ] `make lint`、`make test`、`make e2e`が通る

### 対象外

- プロフィールの画面と、表示名を後から変える画面（[プロフィール](../profile/issues.md)）

### 依存するissue

A

### 参照する設計文書

- docs/ideas/user-id/README.mdの7、8（設計文書に移した後は、その文書の同じ章）
