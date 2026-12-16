import type { ComponentProps, ReactNode, Ref } from "react";
import { FileTrigger, InputContext } from "react-aria-components";
import { Button } from "./Button.tsx";

type ButtonSize = NonNullable<ComponentProps<typeof Button>["size"]>;

// アイコンだけのボタン（size が icon、または省略）は文字を持たないので、読み上げの名前 label を必ず受ける
type IconOnly = { size?: "icon"; label: string };
type WithText = { size: Exclude<ButtonSize, "icon">; label?: never };

type FileButtonProps = (IconOnly | WithText) & {
  variant?: ComponentProps<typeof Button>["variant"];
  acceptedFileTypes: readonly string[];
  onSelect: (files: File[]) => void;
  allowsMultiple?: boolean;
  isDisabled?: boolean;
  ref?: Ref<HTMLButtonElement>;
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
  ref,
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
        <Button ref={ref} variant={variant} size={size} aria-label={label} isDisabled={isDisabled}>
          {children}
        </Button>
      </FileTrigger>
    </InputContext.Provider>
  );
}
