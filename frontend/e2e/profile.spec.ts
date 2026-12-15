import { expect, test as it } from "@playwright/test";
import { fillIn, logIn } from "./session.ts";
import { e2eUsers } from "./users.ts";

it("プロフィールの画面で、IDをコピーし、表示名を変えられる", async ({ browser }) => {
  const newName = `dave ${Date.now()}`;
  const context = await browser.newContext({
    permissions: ["clipboard-read", "clipboard-write"],
  });
  try {
    const page = await logIn(context, e2eUsers.dave);

    await page.getByRole("link", { name: /^プロフィール（/ }).click();
    await expect(page).toHaveURL(/\/profile$/);
    await expect(page.getByRole("heading", { level: 2, name: "プロフィール" })).toBeVisible();
    // 手元と E2E の環境には S3 がないので、画像は変えられない
    await expect(page.getByRole("button", { name: "画像を変える" })).toHaveCount(0);

    await expect(page.locator("code")).toHaveText(e2eUsers.dave);
    await page.getByRole("button", { name: "IDをコピー" }).click();
    await expect(page.getByText("コピーしました")).toBeVisible();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(e2eUsers.dave);

    await fillIn(page.getByRole("textbox", { name: "表示名" }), newName);
    await page.getByRole("button", { name: "保存する" }).click();
    await expect(page.getByText(`${newName} でログイン中`)).toBeVisible();

    await page.reload();
    await expect(page.getByText(`${newName} でログイン中`)).toBeVisible();
    await expect(page.getByRole("textbox", { name: "表示名" })).toHaveValue(newName);
  } finally {
    await context.close();
  }
});
