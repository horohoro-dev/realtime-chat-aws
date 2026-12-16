import { expect, test as it, type Page } from "@playwright/test";
import { fillIn, openLoggedInPage } from "./session.ts";
import { e2eUsers } from "./users.ts";

// 引き出したサイドバーの「新しいルーム」から作る。作ると、ダイアログと引き出しの両方が閉じる
async function createRoomFromDrawer(page: Page, name: string) {
  const openButton = page.getByRole("button", { name: "ルームの一覧を開く" });
  await openButton.click();
  const drawer = page.getByRole("dialog", { name: "ルーム" });
  await drawer.getByRole("button", { name: "新しいルーム" }).click();
  const dialog = page.getByRole("dialog", { name: "新しいルーム" });
  await fillIn(dialog.getByRole("textbox", { name: "ルーム名" }), name);
  await dialog.getByRole("button", { name: "ルームを作成" }).click();
  await expect(page.getByRole("heading", { level: 2, name })).toBeVisible();
  await expect(dialog).toBeHidden();
  await expect(drawer).toBeHidden();
  await expect(openButton).toBeFocused();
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
    await createRoomFromDrawer(page, firstRoom);
    await createRoomFromDrawer(page, secondRoom);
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
    await expect(drawer.getByRole("button", { name: "新しいルーム" })).toBeVisible();

    await drawer.getByRole("link", { name: firstRoom }).click();
    await expect(drawer).toBeHidden();
    await expect(page.getByRole("heading", { level: 2, name: firstRoom })).toBeVisible();
    expect(page.url()).not.toBe(secondRoomUrl);

    await openButton.click();
    await expect(drawer).toBeVisible();
    await drawer.getByRole("button", { name: "閉じる", exact: true }).click();
    await expect(drawer).toBeHidden();
    await expect(openButton).toBeFocused();

    // 開いている間も、上のバーの同じ位置を押すと閉じる
    const openButtonBox = await openButton.boundingBox();
    if (openButtonBox === null) {
      throw new Error("ルームの一覧を開くボタンが見えない");
    }
    await openButton.click();
    await expect(drawer).toBeVisible();
    // 左から出終えると、閉じるボタンが開いたボタンにぴったり重なる
    await expect
      .poll(() => drawer.getByRole("button", { name: "ルームの一覧を閉じる" }).boundingBox())
      .toEqual(openButtonBox);
    await page.mouse.click(
      openButtonBox.x + openButtonBox.width / 2,
      openButtonBox.y + openButtonBox.height / 2,
    );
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
