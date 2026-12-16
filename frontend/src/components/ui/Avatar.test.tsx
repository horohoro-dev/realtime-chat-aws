import { fireEvent, render } from "@testing-library/react";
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

  it("画像の URL があれば、頭文字の代わりに画像を出す", () => {
    const { container } = render(
      <Avatar displayName="山田" publicId="k3x9p2mq" avatarUrl="https://example.com/a.webp" />,
    );

    expect(container.querySelector("img")).toHaveAttribute("src", "https://example.com/a.webp");
    expect(container.firstElementChild).not.toHaveTextContent("山");
  });

  it("画像を出すときは、IDから決まる色を付けず、白の背景にする", () => {
    const { container } = render(
      <Avatar displayName="山田" publicId="k3x9p2mq" avatarUrl="https://example.com/a.webp" />,
    );
    const mark = container.firstElementChild;
    if (mark === null) {
      throw new Error("Avatar が描かれていません");
    }

    expect(dyeClass(mark)).toBeUndefined();
    expect(mark).toHaveClass("bg-white");
  });

  it("画像を読めなければ、頭文字と色に戻す", () => {
    const { container } = render(
      <Avatar
        displayName="山田"
        publicId="k3x9p2mq"
        avatarUrl="https://example.com/expired.webp"
      />,
    );
    const image = container.querySelector("img");
    if (image === null) {
      throw new Error("画像が描かれていません");
    }

    fireEvent.error(image);

    expect(container.querySelector("img")).not.toBeInTheDocument();
    expect(container.firstElementChild).toHaveTextContent("山");
    expect(container.firstElementChild?.className).toMatch(/bg-dye-/);
    expect(container.firstElementChild).not.toHaveClass("bg-white");
  });

  it("読めなかった後に別の URL を受けたら、その画像を出す", () => {
    const { container, rerender } = render(
      <Avatar displayName="山田" publicId="k3x9p2mq" avatarUrl="https://example.com/old.webp" />,
    );
    const image = container.querySelector("img");
    if (image === null) {
      throw new Error("画像が描かれていません");
    }
    fireEvent.error(image);

    rerender(
      <Avatar displayName="山田" publicId="k3x9p2mq" avatarUrl="https://example.com/new.webp" />,
    );

    expect(container.querySelector("img")).toHaveAttribute("src", "https://example.com/new.webp");
  });
});
