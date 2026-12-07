import { describe, expect, it } from "vitest";
import { formatFileSize, type SelectedFile, selectFiles } from "./attachmentRules.ts";

const MB = 1024 * 1024;

function fakeFile(name: string, type: string, size: number) {
  const file = new File(["x"], name, { type });
  Object.defineProperty(file, "size", { value: size });
  return file;
}

function ids() {
  const counter = { next: 0 };
  return () => {
    counter.next += 1;
    return `id-${counter.next}`;
  };
}

describe("selectFiles", () => {
  it("画像 10 MB、動画 100 MB、PDF 20 MB までのファイルを受ける", () => {
    const files = [
      fakeFile("a.png", "image/png", 10 * MB),
      fakeFile("b.mov", "video/quicktime", 100 * MB),
      fakeFile("c.pdf", "application/pdf", 20 * MB),
    ];

    const selection = selectFiles([], files, ids());

    expect(selection.errors).toEqual([]);
    expect(selection.added.map(({ id, kind, contentType }) => [id, kind, contentType])).toEqual([
      ["id-1", "image", "image/png"],
      ["id-2", "video", "video/quicktime"],
      ["id-3", "pdf", "application/pdf"],
    ]);
  });

  it("種類、大きさ、空のファイル、ファイル名の長さが決まりに合わなければ、理由を返して足さない", () => {
    const files = [
      fakeFile("memo.txt", "text/plain", 10),
      fakeFile("big.png", "image/png", 10 * MB + 1),
      fakeFile("big.mp4", "video/mp4", 100 * MB + 1),
      fakeFile("big.pdf", "application/pdf", 20 * MB + 1),
      fakeFile("empty.png", "image/png", 0),
      fakeFile(`${"a".repeat(252)}.png`, "image/png", 10),
    ];

    const selection = selectFiles([], files, ids());

    expect(selection.added).toEqual([]);
    expect(selection.errors).toEqual([
      expect.stringMatching(/^memo\.txt：この種類のファイルは添付できません/),
      expect.stringMatching(/^big\.png：画像は 10 MB までです/),
      expect.stringMatching(/^big\.mp4：動画は 100 MB までです/),
      expect.stringMatching(/^big\.pdf：PDF は 20 MB までです/),
      "empty.png：空のファイルは添付できません。",
      expect.stringContaining("ファイル名は 255 文字までです"),
    ]);
  });

  it("並べたファイルと合わせて4つを超える分は、理由を返して足さない", () => {
    const current: SelectedFile[] = selectFiles(
      [],
      [fakeFile("1.png", "image/png", 1), fakeFile("2.png", "image/png", 1)],
      ids(),
    ).added;

    const selection = selectFiles(
      current,
      ["3.png", "4.png", "5.png"].map((name) => fakeFile(name, "image/png", 1)),
      ids(),
    );

    expect(selection.added.map(({ file }) => file.name)).toEqual(["3.png", "4.png"]);
    expect(selection.errors).toEqual(["5.png：添付は1つのメッセージに 4 つまでです。"]);
  });
});

describe("selectFiles のファイル名の長さ", () => {
  it("ファイル名の長さを code point で数える", () => {
    // 絵文字は UTF-16 では2つ、code point では1つに数える
    const accepted = fakeFile(`${"😀".repeat(251)}.png`, "image/png", 1);
    const rejected = fakeFile(`${"😀".repeat(252)}.png`, "image/png", 1);

    const selection = selectFiles([], [accepted, rejected], ids());

    expect(selection.added.map(({ file }) => file)).toEqual([accepted]);
    expect(selection.errors).toEqual([`${"😀".repeat(40)}…：ファイル名は 255 文字までです。`]);
  });
});

describe("formatFileSize", () => {
  it("1 MB からは MB で、それより小さいものは KB で出す", () => {
    expect(formatFileSize(1.5 * MB)).toBe("1.5 MB");
    expect(formatFileSize(2048)).toBe("2 KB");
    expect(formatFileSize(3)).toBe("0.1 KB");
  });
});
