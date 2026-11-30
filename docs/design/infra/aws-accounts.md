# AWS のアカウントと組織

作成日：2026-11-30

[構成の全体像](../architecture.md)の3.10 で決めた5つのアカウントを、どう作り、どう分けるかを書きます。前半が構成、後半が最初に人が行う作業の手順です。

## 1. 組織

このプロジェクトのためだけの組織（AWS Organizations）を新しく作ります。ほかのプロジェクトの組織にアカウントを足すことはしません。

- 組織の CloudTrail、GuardDuty、Security Hub、Root にかける SCP は、組織のすべてのアカウントに効きます。ほかのプロジェクトと同じ組織にすると、このリポジトリの Terraform がほかのプロジェクトのアカウントにも効きます。
- 管理アカウントから dev と prd までを、このリポジトリの Terraform と文書だけで説明できるようにします。
- Organizations と IAM Identity Center は、使うだけでは料金がかかりません。

主に使うリージョンは東京（ap-northeast-1）です。

## 2. OU とアカウント

```
Root
├── management（管理アカウント）
├── Security OU
│   ├── security
│   └── log-archive
└── Workloads OU
    ├── dev
    └── prd
```

| アカウント | OU | 役割 |
|---|---|---|
| management | Root | 組織の管理、SCP、IAM Identity Center。アプリのリソースは置かない |
| security | Security | GuardDuty と Security Hub の委任された管理者。組織の検知の結果を集めて見る |
| log-archive | Security | 組織の CloudTrail とアプリのログの写しを置く S3。消せない設定にする |
| dev | Workloads | 開発用の環境 |
| prd | Workloads | 本番用の環境 |

- アカウント名は `realtime-chat-<役割>`（例：`realtime-chat-dev`）にします。
- 管理アカウントにアプリのリソースを置かないのは、管理アカウントには SCP が効かず、権限の制限をかけられないためです。
- Security OU と Workloads OU に分けるのは、検知とログのアカウントと、アプリを動かすアカウントに、別の SCP をかけるためです。

## 3. 人のログイン

- 人は IAM Identity Center のアクセスポータルからログインし、各アカウントに入ります。IAM ユーザーは作りません。
- Identity Center は、管理アカウントの東京リージョンで有効にします。
- 許可セットは、まず `AdministratorAccess` と `ReadOnlyAccess` の2つを作ります。細かく分けるのは、運用の形が決まってからにします。
- ルートユーザーは、管理アカウントだけ MFA を付けて残します。メンバーアカウントのルートユーザーは、Organizations のルートアクセスの一元管理で認証情報を消します。

## 4. リポジトリに書かない値

公開リポジトリなので、次の値は文書、コード、コミットメッセージに書きません。Terraform には、変数か、AWS の API で引いた値で渡します。

- アカウント ID、組織 ID、OU の ID
- アカウントのメールアドレス
- Identity Center のアクセスポータルの URL

## 5. 最初に人が行う作業

ここまでは AWS のコンソールで人が行います。Terraform はまだ動かす場所がないためです。

### 5.1 管理アカウントを作る

1. どの組織にも入っていない、新しい AWS アカウントを作る。これが管理アカウントになる。サインアップの画面では「Sign up for AWS (advanced)」を選ぶ。
2. ルートユーザーに MFA を付ける。
3. アカウント名を `realtime-chat-management` にする。

「Sign up for AWS (new)」で作ったアカウントは、このプロジェクトでは使えない。

- リージョンは連絡先の住所の国で決まり、日本ならアジアパシフィック（シドニー）に固定される。東京を選べない。
- Organizations の管理アカウントに直接入れず、SCP を設定できない。GuardDuty などのサービスも使えない。

使えるようにするには「高度な AWS 機能のアクティブ化」が要るが、元に戻せず、組織から外せないプロジェクトアカウントが残る。詳しくは AWS の文書の「Compare sign-up options」と「Activate advanced AWS features」にある。

誤って「Sign up for AWS (new)」で作ったときは、AWS 設定（settings.aws.com）で、プロジェクト、管理アカウントの順に閉じる（AWS の文書の「Close your account in AWS Settings」）。閉じたアカウントのメールアドレスは、ほかの組織のメールアドレスに使えない。同じアドレスを使いたいときは、閉じる前に AWS 設定でアドレスを変える。

### 5.2 Organizations を有効にする

1. 管理アカウントで AWS Organizations を開き、組織を作る（すべての機能を有効にする）。
2. Root の下に、OU の `Security` と `Workloads` を作る。
3. 「ポリシー」で、サービスコントロールポリシー（SCP）を有効にする。SCP の中身は Terraform で書く。

### 5.3 メンバーアカウントを作る

1. 「AWS アカウントを追加」から、次の4つを作る。メールアドレスは、管理アカウントのアドレスに `+` を付けた別名でよい。
   - `realtime-chat-security`
   - `realtime-chat-log-archive`
   - `realtime-chat-dev`
   - `realtime-chat-prd`
2. security と log-archive を Security OU に、dev と prd を Workloads OU に移す。
3. IAM の「ルートアクセス管理」で、メンバーアカウントのルートアクセスの一元管理を有効にし、4つのアカウントのルートユーザーの認証情報を消す。

### 5.4 IAM Identity Center を有効にする

1. 管理アカウントで、リージョンを東京にして IAM Identity Center を有効にする（組織のインスタンス）。
2. 自分の利用者を作り、MFA を必須にする。
3. グループ `admins` を作り、自分を入れる。
4. 許可セット `AdministratorAccess` と `ReadOnlyAccess` を作る（AWS の管理ポリシーを使う）。
5. グループ `admins` に、5つのアカウントすべてで `AdministratorAccess` を割り当てる。
6. アクセスポータルからログインし、5つのアカウントに入れることを確かめる。

### 5.5 確かめること

- [ ] 管理アカウントのルートユーザーに MFA が付いている
- [ ] Organizations の画面で、OU とアカウントが2章の図のとおりに並んでいる
- [ ] SCP が有効になっている
- [ ] メンバーアカウントのルートユーザーの認証情報がない
- [ ] アクセスポータルから、5つのアカウントに `AdministratorAccess` で入れる

## 6. このあと Terraform で作るもの

次のものは Terraform で作ります。それぞれ別の issue にします。

- tfstate を置く S3（管理アカウント）と、GitHub Actions が OIDC で使う IAM ロール
- SCP（リージョンの制限、CloudTrail と GuardDuty を止める操作の禁止など）
- 組織の CloudTrail と、ログを置く log-archive の S3
- GuardDuty と Security Hub の委任された管理者（security）。roadmap では Step 4
