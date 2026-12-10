import { describe, expect, it } from "vitest";
import { fieldErrorMessages, nestedFieldErrorMessages } from "./fieldErrors.ts";

describe("fieldErrorMessages", () => {
  it("指定した項目の誤りのメッセージを返す", () => {
    const body = { name: ["長すぎます。"], detail: "x" };
    expect(fieldErrorMessages(body, "name")).toEqual(["長すぎます。"]);
  });

  it.each([
    ["項目がない", { detail: "入力が正しくありません。" }],
    ["空の配列", { name: [] }],
    ["文字列でない要素", { name: [1] }],
    ["オブジェクトでない", "エラー"],
    ["null", null],
  ])("%s ときは undefined を返す", (_label, body) => {
    expect(fieldErrorMessages(body, "name")).toBeUndefined();
  });
});

describe("nestedFieldErrorMessages", () => {
  it("文字列の配列の誤りは、そのまま返す", () => {
    const body = { attachments: ["この環境では添付ファイルを使えません。"] };
    expect(nestedFieldErrorMessages(body, "attachments")).toEqual([
      "この環境では添付ファイルを使えません。",
    ]);
  });

  it("要素ごとの誤りは、itemLabel の名前を前に付けて返し、誤りのない要素は飛ばす", () => {
    const body = { attachments: [{}, { filename: ["長すぎます。"], size: ["大きすぎます。"] }] };
    expect(nestedFieldErrorMessages(body, "attachments", (index) => `file-${index}`)).toEqual([
      "file-1：長すぎます。",
      "file-1：大きすぎます。",
    ]);
  });

  it("non_field_errors の形の誤りも返す", () => {
    const body = { attachments: { non_field_errors: ["4 個以下にしてください。"] } };
    expect(nestedFieldErrorMessages(body, "attachments")).toEqual(["4 個以下にしてください。"]);
  });

  it.each([
    ["項目がない", { body: ["空です。"] }],
    ["誤りのない要素だけ", { attachments: [{}, {}] }],
    ["null", null],
  ])("%s ときは undefined を返す", (_label, body) => {
    expect(nestedFieldErrorMessages(body, "attachments")).toBeUndefined();
  });
});
