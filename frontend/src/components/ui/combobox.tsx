"use client";

import clsx from "clsx";
import { useId, useState, type KeyboardEvent, type ReactNode } from "react";

export interface ComboOption {
  value: string;
  label: string;
  hint?: string;
}

interface Props {
  label: string; // для скринридера
  value: string;
  onInput: (value: string) => void;
  onSelect: (option: ComboOption) => void;
  onSubmit?: () => void;
  options: ComboOption[];
  placeholder: string;
  icon?: ReactNode;
  trailing?: ReactNode;
  emptyText?: string;
  inputClassName?: string;
  autoFocus?: boolean;
}

/** Поле с выпадающим списком по паттерну WAI-ARIA combobox: стрелки, Enter, Escape. */
export function Combobox({
  label,
  value,
  onInput,
  onSelect,
  onSubmit,
  options,
  placeholder,
  icon,
  trailing,
  emptyText,
  inputClassName,
  autoFocus,
}: Props) {
  const id = useId();
  const listId = `${id}-list`;
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const showList = open && (options.length > 0 || (!!emptyText && value.length > 0));

  function choose(option: ComboOption) {
    onSelect(option);
    setOpen(false);
    setActive(-1);
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((i) => Math.min(i + 1, options.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, -1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (open && active >= 0 && options[active]) choose(options[active]);
      else {
        setOpen(false);
        onSubmit?.();
      }
    } else if (e.key === "Escape") {
      setOpen(false);
      setActive(-1);
    }
  }

  return (
    <div className="relative">
      <div className="flex items-center gap-2">
        {icon}
        <input
          role="combobox"
          aria-label={label}
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={active >= 0 ? `${id}-opt-${active}` : undefined}
          autoComplete="off"
          autoFocus={autoFocus}
          value={value}
          placeholder={placeholder}
          onChange={(e) => {
            onInput(e.target.value);
            setOpen(true);
            setActive(-1);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={onKeyDown}
          // фокус подсвечивает вся панель поиска (focus-within), поэтому свою обводку убираем
          className={clsx("w-full min-w-0 bg-transparent outline-none focus-visible:outline-none placeholder:text-muted", inputClassName)}
        />
        {trailing}
      </div>
      <ul
        id={listId}
        role="listbox"
        aria-label={label}
        hidden={!showList}
        className="animate-rise absolute inset-x-0 top-full z-40 mt-2 max-h-72 overflow-auto rounded-2xl border border-line bg-surface p-1.5 shadow-card"
      >
        {options.map((option, i) => (
          <li
            key={option.value}
            id={`${id}-opt-${i}`}
            role="option"
            aria-selected={i === active}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => choose(option)}
            className={clsx(
              "flex cursor-pointer items-baseline justify-between gap-3 rounded-xl px-3 py-2.5 text-[15px]",
              i === active ? "bg-accent-soft text-accent-ink" : "hover:bg-surface-2",
            )}
          >
            <span className="font-semibold">{option.label}</span>
            {option.hint && <span className="truncate text-xs text-muted">{option.hint}</span>}
          </li>
        ))}
        {options.length === 0 && emptyText && (
          <li className="px-3 py-2.5 text-sm text-muted" role="presentation">
            {emptyText}
          </li>
        )}
      </ul>
    </div>
  );
}
