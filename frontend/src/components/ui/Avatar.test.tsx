import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Avatar } from "./Avatar.tsx";

function renderAvatar(displayName: string, publicId: string) {
  const { container } = render(<Avatar displayName={displayName} publicId={publicId} />);
  const mark = container.firstElementChild;
  if (mark === null) {
    throw new Error("Avatar が描かれていません");
  }
  return mark;
}

function dyeClass(mark: Element) {
  return Array.from(mark.classList).find((name) => name.startsWith("bg-dye-"));
}

describe("Avatar", () => {
  it("頭文字は表示名から取る", () => {
    expect(renderAvatar("山田", "k3x9p2mq")).toHaveTextContent("山");
    expect(renderAvatar("taro", "k3x9p2mq")).toHaveTextContent("T");
  });

  it("同じIDなら、表示名が違っても同じ色にする", () => {
    const before = dyeClass(renderAvatar("山田", "k3x9p2mq"));
    const after = dyeClass(renderAvatar("taro", "k3x9p2mq"));

    expect(before).toBeDefined();
    expect(after).toBe(before);
  });

  it("IDが違えば、表示名が同じでも色はIDから決める", () => {
    const first = dyeClass(renderAvatar("山田", "k3x9p2mq"));
    const second = dyeClass(renderAvatar("山田", "b7nw4hzr"));

    expect(first).toBeDefined();
    expect(second).toBeDefined();
    expect(second).not.toBe(first);
  });
});
