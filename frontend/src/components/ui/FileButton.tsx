import type { ReactNode } from "react";
import { FileTrigger } from "react-aria-components";
import { Button } from "./Button.tsx";

type FileButtonProps = {
  label: string;
  acceptedFileTypes: readonly string[];
  onSelect: (files: File[]) => void;
  isDisabled?: boolean;
  children: ReactNode;
};

// ファイルを選ぶ画面を開くアイコンのボタン。選んだファイルを配列で渡す
export function FileButton({
  label,
  acceptedFileTypes,
  onSelect,
  isDisabled,
  children,
}: FileButtonProps) {
  return (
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
  );
}
