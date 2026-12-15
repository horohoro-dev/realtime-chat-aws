// E2E テストの DB にだけ作る利用者。パスワードは公開してよいテスト用の固定の値
export const E2E_PUBLIC_TEST_PASSWORD = "e2e-public-test-password";

// ログアウトすると、その利用者の WebSocket の接続はほかのブラウザのものも閉じられる。
// 並列に動くほかのテストの接続を閉じないように、ログアウトのテストは carol だけが使う。
// 表示名を変えると、ほかのテストが表示名で利用者を見分けられなくなるので、プロフィールのテストは dave だけが使う
export const e2eUsers = {
  alice: "e2e-alice",
  bob: "e2e-bob",
  carol: "e2e-carol",
  dave: "e2e-dave",
} as const;
