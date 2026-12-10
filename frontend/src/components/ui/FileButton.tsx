import type { ReactNode } from "react";
import { FileTrigger, InputContext } from "react-aria-components";
import { Button } from "./Button.tsx";

type FileButtonProps = {
  label: string;
  acceptedFileTypes: readonly string[];
  onSelect: (files: File[]) => void;
  isDisabled?: boolean;
  children: ReactNode;
};

// ファイルを選ぶ画面を開くアイコンのボタン。選んだファイルを配列で渡す。
// FileTrigger の隠れた file の input は、外側の InputContext（TextField の value と onChange）を受け取る。
// file の input に空でない value を入れるとブラウザが例外を投げるので、InputContext を空にする
export function FileButton({
  label,
  acceptedFileTypes,
  onSelect,
  isDisabled,
  children,
}: FileButtonProps) {
  return (
    <InputContext.Provider value={null}>
      <FileTrigger
        acceptedFileTypes={acceptedFileTypes}
        allowsMultiple
        onSelect={(files) => {
          onSelect(files === null ? [] : [...files]);
        }}
      >
        <Button variant="quiet" size="icon" aria-label={label} isDisabled={isDisabled}>
          {children}
        </Button>
      </FileTrigger>
    </InputContext.Provider>
  );
}
