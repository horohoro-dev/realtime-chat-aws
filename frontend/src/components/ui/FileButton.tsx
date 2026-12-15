import type { ComponentProps, ReactNode } from "react";
import { FileTrigger, InputContext } from "react-aria-components";
import { Button } from "./Button.tsx";

type ButtonStyle = Pick<ComponentProps<typeof Button>, "variant" | "size">;

type FileButtonProps = ButtonStyle & {
  // 文字を持たないアイコンのボタンに付ける、読み上げの名前
  label?: string;
  acceptedFileTypes: readonly string[];
  onSelect: (files: File[]) => void;
  allowsMultiple?: boolean;
  isDisabled?: boolean;
  children: ReactNode;
};

// ファイルを選ぶ画面を開くボタン。選んだファイルを配列で渡す。
// FileTrigger の隠れた file の input は、外側の InputContext（TextField の value と onChange）を受け取る。
// file の input に空でない value を入れるとブラウザが例外を投げるので、InputContext を空にする
export function FileButton({
  label,
  acceptedFileTypes,
  onSelect,
  allowsMultiple = true,
  isDisabled,
  variant = "quiet",
  size = "icon",
  children,
}: FileButtonProps) {
  return (
    <InputContext.Provider value={null}>
      <FileTrigger
        acceptedFileTypes={acceptedFileTypes}
        allowsMultiple={allowsMultiple}
        onSelect={(files) => {
          onSelect(files === null ? [] : [...files]);
        }}
      >
        <Button variant={variant} size={size} aria-label={label} isDisabled={isDisabled}>
          {children}
        </Button>
      </FileTrigger>
    </InputContext.Provider>
  );
}
