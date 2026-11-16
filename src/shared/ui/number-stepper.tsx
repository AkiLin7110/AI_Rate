import { useRef, useState } from 'react';
import { ChevronDown, ChevronUp } from 'lucide-react';
import { Input } from './input-control';

const stepButton =
  'flex h-4 w-8 items-center justify-center bg-slate-50 text-slate-600 hover:bg-slate-100 focus-visible:z-10 focus-visible:outline-2 focus-visible:outline-cyan-500 disabled:cursor-not-allowed disabled:opacity-40';

export function NumberStepper({
  label,
  name,
  defaultValue,
  disabled,
  onValueChange,
}: {
  label: string;
  name: string;
  defaultValue: number;
  disabled?: boolean;
  onValueChange: (value: number) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState(String(defaultValue));
  const update = (value: string) => {
    setDraft(value);
    if (value !== '' && Number.isFinite(Number(value)))
      onValueChange(Number(value));
  };
  const step = (direction: 1 | -1) => {
    if (!input.current || disabled) return;
    if (direction > 0) input.current.stepUp();
    else input.current.stepDown();
    update(input.current.value);
  };
  return (
    <div className="flex h-8 overflow-hidden rounded-lg border border-input bg-transparent focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/50">
      <Input
        ref={input}
        type="number"
        name={name}
        aria-label={label}
        inputMode="decimal"
        min={0.01}
        max={100000}
        step={0.01}
        required
        disabled={disabled}
        value={draft}
        onChange={(event) => update(event.target.value)}
        className="h-full rounded-none border-0 shadow-none [appearance:textfield] focus-visible:ring-0 [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
      />
      <div className="flex shrink-0 flex-col border-l border-input">
        <button
          type="button"
          aria-label={`增加 ${label.replace(/[（）]/g, '')} 0.01`}
          title="增加 0.01"
          disabled={disabled || (draft !== '' && Number(draft) >= 100000)}
          onClick={() => step(1)}
          className={stepButton}
        >
          <ChevronUp className="size-3" aria-hidden="true" />
        </button>
        <button
          type="button"
          aria-label={`減少 ${label.replace(/[（）]/g, '')} 0.01`}
          title="減少 0.01"
          disabled={disabled || (draft !== '' && Number(draft) <= 0.01)}
          onClick={() => step(-1)}
          className={stepButton}
        >
          <ChevronDown className="size-3" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
