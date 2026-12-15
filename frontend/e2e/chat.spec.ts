import {
  type BrowserContext,
  expect,
  test as it,
  type Locator,
  type Page,
  type WebSocket,
} from "@playwright/test";
import { E2E_PUBLIC_TEST_PASSWORD, e2eUsers } from "./users.ts";

async function fillIn(field: Locator, value: string) {
  // biome-ignore lint/plugin: Playwright の Locator.fill は入力欄に文字を入れるメソッドで、配列を書き換えない
  await field.fill(value);
}

async function openLoggedInPage(context: BrowserContext, username: string): Promise<Page> {
  const page = await context.newPage();
  await page.goto("/");
  await page.getByRole("link", { name: "ログインする" }).click();
  // ログインの画面は DRF の rest_framework/login.html
  await fillIn(page.getByLabel("ユーザー名"), username);
  await fillIn(page.getByLabel("パスワード"), E2E_PUBLIC_TEST_PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByText(`${username} でログイン中`)).toBeVisible();
  return page;
}

function waitForRoomSocket(page: Page): Promise<WebSocket> {
  return page.waitForEvent("websocket", (socket) => /\/ws\/rooms\/\d+\/$/.test(socket.url()));
}

const PING_INTERVAL_MS = 30_000;

function isPong(payload: string | Buffer): boolean {
  try {
    const data: unknown = JSON.parse(payload.toString());
    return typeof data === "object" && data !== null && "type" in data && data.type === "pong";
  } catch {
    return false;
  }
}

// 画面は WebSocket がつながっている間、30秒ごとに ping を送り、サーバーは pong を返す。
// ページの時計を進めて pong が返ってきたら、つながっている。page.clock.install() を先に呼んでおく
async function expectRoomSocketOpen(page: Page, socket: WebSocket) {
  const received = { pong: false };
  socket.on("framereceived", (frame) => {
    if (isPong(frame.payload)) {
      received.pong = true;
    }
  });
  await expect
    .poll(async () => {
      await page.clock.runFor(PING_INTERVAL_MS);
      return received.pong;
    })
    .toBe(true);
}

function waitForFrameContaining(socket: WebSocket, text: string) {
  return socket.waitForEvent("framereceived", {
    predicate: (frame) => frame.payload.toString().includes(text),
  });
}

async function sendMessage(page: Page, body: string) {
  await fillIn(page.getByRole("textbox", { name: "メッセージ" }), body);
  await page.getByRole("button", { name: "送信" }).click();
}

it("2人の利用者が同じルームでメッセージを送り合える", async ({ browser }) => {
  const suffix = `${Date.now()}`;
  const roomName = `E2E のルーム ${suffix}`;
  const aliceMessage = `alice から bob へ ${suffix}`;
  const bobMessage = `bob から alice へ ${suffix}`;

  const aliceContext = await browser.newContext();
  const bobContext = await browser.newContext();
  try {
    const alice = await openLoggedInPage(aliceContext, e2eUsers.alice);
    const bob = await openLoggedInPage(bobContext, e2eUsers.bob);
    await alice.clock.install();
    await bob.clock.install();

    await alice.goto("/rooms/new");
    await fillIn(alice.getByRole("textbox", { name: "ルーム名" }), roomName);
    const aliceSocketCreated = waitForRoomSocket(alice);
    await alice.getByRole("button", { name: "ルームを作成" }).click();
    await expect(alice).toHaveURL(/\/rooms\/\d+$/);
    await expect(alice.getByRole("heading", { name: roomName })).toBeVisible();
    const aliceSocket = await aliceSocketCreated;
    await expectRoomSocketOpen(alice, aliceSocket);

    await alice.getByRole("button", { name: "メンバーを招待" }).click();
    const inviteDialog = alice.getByRole("dialog", { name: "メンバーを招待" });
    // prepare_e2e が作る利用者は、ID と表示名がどちらも e2eUsers の名前と同じ
    await fillIn(inviteDialog.getByRole("textbox", { name: "ID" }), e2eUsers.bob);
    await inviteDialog.getByRole("button", { name: "招待する" }).click();
    await expect(inviteDialog.getByRole("status")).toContainText(
      `${e2eUsers.bob} さんをメンバーに加えました`,
    );
    await inviteDialog.getByRole("button", { name: "閉じる" }).click();
    await expect(alice.getByRole("list", { name: "メンバー" })).toContainText(e2eUsers.bob);

    await bob.goto("/");
    const bobSocketCreated = waitForRoomSocket(bob);
    await bob.getByRole("link", { name: roomName }).click();
    await expect(bob.getByRole("heading", { name: roomName })).toBeVisible();
    const bobSocket = await bobSocketCreated;
    await expectRoomSocketOpen(bob, bobSocket);

    const aliceMessageFrame = waitForFrameContaining(bobSocket, aliceMessage);
    await sendMessage(alice, aliceMessage);
    await aliceMessageFrame;
    await expect(bob.getByRole("list", { name: "メッセージ" })).toContainText(aliceMessage);
    await expect(bob.getByRole("listitem").filter({ hasText: aliceMessage })).toHaveAttribute(
      "data-author",
      "other",
    );
    await expect(alice.getByRole("listitem").filter({ hasText: aliceMessage })).toHaveAttribute(
      "data-author",
      "self",
    );

    const bobMessageFrame = waitForFrameContaining(aliceSocket, bobMessage);
    await sendMessage(bob, bobMessage);
    await bobMessageFrame;
    await expect(alice.getByRole("list", { name: "メッセージ" })).toContainText(bobMessage);
  } finally {
    await aliceContext.close();
    await bobContext.close();
  }
});

it("メッセージが画面に収まらないとき、ページ全体はスクロールしない", async ({ browser }) => {
  const suffix = `${Date.now()}`;
  const roomName = `E2E のスクロール ${suffix}`;
  const context = await browser.newContext({ viewport: { width: 1280, height: 700 } });
  try {
    const page = await openLoggedInPage(context, e2eUsers.bob);
    await page.goto("/rooms/new");
    await fillIn(page.getByRole("textbox", { name: "ルーム名" }), roomName);
    await page.getByRole("button", { name: "ルームを作成" }).click();
    await expect(page.getByRole("heading", { name: roomName })).toBeVisible();

    // 送った順に表示されるのを待ってから次を送る
    await Array.from({ length: 20 }, (_, index) => `スクロール ${index} ${suffix}`).reduce(
      async (previous, body) => {
        await previous;
        await sendMessage(page, body);
        await expect(page.getByText(body)).toBeVisible();
      },
      Promise.resolve(),
    );

    const pageHeights = await page.evaluate(() => ({
      scroll: document.documentElement.scrollHeight,
      viewport: window.innerHeight,
    }));
    expect(pageHeights.scroll).toBe(pageHeights.viewport);
  } finally {
    await context.close();
  }
});

it("ログアウトすると、画面のトップに戻り、ログインが必要になる", async ({ browser }) => {
  const context = await browser.newContext();
  try {
    const page = await openLoggedInPage(context, e2eUsers.carol);

    await page.getByRole("button", { name: "ログアウト" }).click();

    await expect(page.getByRole("link", { name: "ログインする" })).toBeVisible();
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByText(`${e2eUsers.carol} でログイン中`)).toBeHidden();
  } finally {
    await context.close();
  }
});
