import type { Ref } from "react";
import { Button as AriaButton, type ButtonProps as AriaButtonProps } from "react-aria-components";

const fixedWidth = "shrink-0 whitespace-nowrap font-semibold";

const variants = {
  primary: `${fixedWidth} bg-hanada text-white hover:bg-hanada-deep pressed:bg-kon focus-visible:outline-hanada disabled:bg-mizu disabled:text-nezumi`,
  secondary: `${fixedWidth} border border-rule bg-paper text-sumi hover:border-asagi hover:bg-kamenozoki/60 pressed:bg-kamenozoki focus-visible:outline-hanada`,
  onDark: `${fixedWidth} bg-white/10 text-white hover:bg-white/20 pressed:bg-white/25 focus-visible:outline-white`,
  quiet: `${fixedWidth} text-nezumi hover:bg-kamenozoki/70 hover:text-sumi pressed:bg-kamenozoki focus-visible:outline-hanada`,
  // サムネイルの画像を入れる正方形のボタン
  tile: `${fixedWidth} relative overflow-hidden border border-rule bg-aijiro hover:border-asagi pressed:border-hanada focus-visible:outline-hanada`,
  // 上のバーの、自分の紋と表示名。表示名が長いときは縮めて省略する
  account:
    "min-w-0 text-white/85 hover:bg-white/15 hover:text-white pressed:bg-white/20 focus-visible:outline-white",
} as const;

const sizes = {
  md: "h-10 px-4 text-sm",
  sm: "h-8 px-3 text-[0.8125rem]",
  icon: "size-9 justify-center",
  tile: "size-24 justify-center p-0",
  account: "h-8 px-1.5 text-sm",
} as const;

type ButtonProps = Omit<AriaButtonProps, "className"> & {
  ref?: Ref<HTMLButtonElement>;
  variant?: keyof typeof variants;
  size?: keyof typeof sizes;
};

export function Button({ variant = "primary", size = "md", ...props }: ButtonProps) {
  return (
    <AriaButton
      {...props}
      className={`pending:cursor-wait pending:opacity-70 inline-flex cursor-default items-center gap-1.5 rounded-md outline-offset-2 transition-colors duration-150 focus-visible:outline-2 ${variants[variant]} ${sizes[size]}`}
    />
  );
}
