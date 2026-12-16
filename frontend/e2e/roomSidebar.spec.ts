import { expect, test as it, type Page } from "@playwright/test";
import { fillIn, openLoggedInPage } from "./session.ts";
import { e2eUsers } from "./users.ts";

async function createRoom(page: Page, name: string) {
  await page.goto("/rooms/new");
  await fillIn(page.getByRole("textbox", { name: "ルーム名" }), name);
  await page.getByRole("button", { name: "ルームを作成" }).click();
  await expect(page.getByRole("heading", { level: 2, name })).toBeVisible();
}

it("幅 1024px 未満では、上のバーのボタンからルームの一覧を引き出して切り替える", async ({
  browser,
}) => {
  const suffix = `${Date.now()}`;
  const firstRoom = `E2E の狭い画面 1 ${suffix}`;
  const secondRoom = `E2E の狭い画面 2 ${suffix}`;
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  try {
    const page = await openLoggedInPage(context, e2eUsers.alice);
    await createRoom(page, firstRoom);
    await createRoom(page, secondRoom);
    const secondRoomUrl = page.url();

    // 広い画面のサイドバーは隠れている
    await expect(page.getByRole("navigation", { name: "ルーム" })).toBeHidden();

    const openButton = page.getByRole("button", { name: "ルームの一覧を開く" });
    await openButton.click();
    const drawer = page.getByRole("dialog", { name: "ルーム" });
    await expect(drawer).toBeVisible();
    // 左から出終えると、上のバー（高さ 48px）の下を、幅も高さもすべて覆う
    await expect
      .poll(() => drawer.boundingBox())
      .toEqual({ x: 0, y: 48, width: 390, height: 844 - 48 });
    await expect(drawer.getByRole("link", { name: "新しいルーム" })).toBeVisible();

    await drawer.getByRole("link", { name: firstRoom }).click();
    await expect(drawer).toBeHidden();
    await expect(page.getByRole("heading", { level: 2, name: firstRoom })).toBeVisible();
    expect(page.url()).not.toBe(secondRoomUrl);

    await openButton.click();
    await expect(drawer).toBeVisible();
    await drawer.getByRole("button", { name: "閉じる" }).click();
    await expect(drawer).toBeHidden();
    await expect(openButton).toBeFocused();
  } finally {
    await context.close();
  }
});

it("幅 1024px 以上では、ルームの一覧を開くボタンを出さない", async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  try {
    const page = await openLoggedInPage(context, e2eUsers.alice);

    await expect(page.getByRole("button", { name: "ルームの一覧を開く" })).toBeHidden();
  } finally {
    await context.close();
  }
});
