import { expect, test as it, type Page } from "@playwright/test";
import { fillIn, logIn } from "./session.ts";
import { e2eUsers } from "./users.ts";

function profileButton(page: Page) {
  return page.getByRole("button", { name: /^プロフィール（/ });
}

it("プロフィールのダイアログで、IDをコピーし、表示名を変えられる", async ({ browser }) => {
  const newName = `dave ${Date.now()}`;
  const context = await browser.newContext({
    permissions: ["clipboard-read", "clipboard-write"],
  });
  try {
    const page = await logIn(context, e2eUsers.dave);

    await profileButton(page).click();
    const dialog = page.getByRole("dialog", { name: "プロフィール" });
    await expect(dialog).toBeVisible();
    // 手元と E2E の環境には S3 がないので、画像は変えられない
    await expect(dialog.getByRole("button", { name: "画像を変える" })).toHaveCount(0);

    await expect(dialog.locator("code")).toHaveText(e2eUsers.dave);
    await dialog.getByRole("button", { name: "IDをコピー" }).click();
    await expect(dialog.getByText("コピーしました")).toBeVisible();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(e2eUsers.dave);

    await fillIn(dialog.getByRole("textbox", { name: "表示名" }), newName);
    await dialog.getByRole("button", { name: "保存する" }).click();
    await expect(dialog.getByText("表示名を保存しました。")).toBeVisible();

    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await expect(profileButton(page)).toBeFocused();
    await expect(page.getByText(`${newName} でログイン中`)).toBeVisible();

    await page.reload();
    await expect(page.getByText(`${newName} でログイン中`)).toBeVisible();
    await profileButton(page).click();
    await expect(dialog.getByRole("textbox", { name: "表示名" })).toHaveValue(newName);
  } finally {
    await context.close();
  }
});

it("/profile を開くと / に移る", async ({ browser }) => {
  const context = await browser.newContext();
  try {
    const page = await logIn(context, e2eUsers.dave);

    await page.goto("/profile");

    await expect(page).toHaveURL(/\/$/);
    await expect(profileButton(page)).toBeVisible();
  } finally {
    await context.close();
  }
});

// 四隅が透明な画像
const TRANSPARENT_AVATAR = `data:image/svg+xml,${encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><circle cx="8" cy="8" r="5" fill="#2b4b7e"/></svg>',
)}`;

const viewports = [
  { width: 1280, height: 720 },
  { width: 768, height: 1024 },
  { width: 390, height: 844 },
];

viewports.forEach(({ width, height }) => {
  it(`${width}×${height} で、プロフィールのダイアログがスクロールせずに収まる`, async ({
    browser,
  }) => {
    const context = await browser.newContext({ viewport: { width, height } });
    try {
      // E2E の環境には S3 がないので、自分の情報の応答を差し替えて、画像と画像のボタンも並べる
      await context.route("**/api/me/", async (route) => {
        if (route.request().method() !== "GET") {
          await route.continue();
          return;
        }
        const response = await route.fetch();
        const me: unknown = await response.json();
        await route.fulfill({
          response,
          json:
            typeof me === "object" && me !== null
              ? { ...me, avatar_enabled: true, avatar_url: TRANSPARENT_AVATAR }
              : me,
        });
      });
      const page = await logIn(context, e2eUsers.dave);

      await profileButton(page).click();
      const dialog = page.getByRole("dialog", { name: "プロフィール" });
      await expect(dialog.getByRole("button", { name: "画像を外す" })).toBeVisible();

      const heights = await dialog.evaluate((element) => ({
        scroll: element.scrollHeight,
        client: element.clientHeight,
      }));
      expect(heights.scroll).toBeLessThanOrEqual(heights.client);
      await expect(dialog.getByRole("button", { name: "IDをコピー" })).toBeInViewport({
        ratio: 1,
      });
    } finally {
      await context.close();
    }
  });
});
