import { ProgressBar as AriaProgressBar } from "react-aria-components";

type ProgressBarProps = {
  label: string;
  // 0 から 1
  value: number;
};

export function ProgressBar({ label, value }: ProgressBarProps) {
  return (
    <AriaProgressBar aria-label={label} value={value} minValue={0} maxValue={1} className="w-full">
      {({ percentage }) => (
        <span className="bg-mizu block h-1 overflow-hidden rounded-full">
          <span
            className="bg-hanada block h-full transition-[width] duration-150"
            style={{ width: `${percentage ?? 0}%` }}
          />
        </span>
      )}
    </AriaProgressBar>
  );
}
