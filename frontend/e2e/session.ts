import { type BrowserContext, expect, type Locator, type Page } from "@playwright/test";
import { E2E_PUBLIC_TEST_PASSWORD } from "./users.ts";

export async function fillIn(field: Locator, value: string) {
  // biome-ignore lint/plugin: Playwright の Locator.fill は入力欄に文字を入れるメソッドで、配列を書き換えない
  await field.fill(value);
}

// ログインして、上のバーにプロフィールを開くボタンが出るまで待つ。表示名は確かめない
export async function logIn(context: BrowserContext, username: string): Promise<Page> {
  const page = await context.newPage();
  await page.goto("/");
  await page.getByRole("link", { name: "ログインする" }).click();
  // ログインの画面は DRF の rest_framework/login.html
  await fillIn(page.getByLabel("ユーザー名"), username);
  await fillIn(page.getByLabel("パスワード"), E2E_PUBLIC_TEST_PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByRole("button", { name: /^プロフィール（/ })).toBeVisible();
  return page;
}

// prepare_e2e は表示名を利用者の名前と同じにする
export async function openLoggedInPage(context: BrowserContext, username: string): Promise<Page> {
  const page = await logIn(context, username);
  await expect(page.getByText(`${username} でログイン中`)).toBeVisible();
  return page;
}
