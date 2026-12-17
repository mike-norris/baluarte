import { IconX } from "@tabler/icons-react";
import { useEffect, useEffectEvent, useId, useRef, useState, type KeyboardEvent } from "react";

import { badgeClass } from "./Badge";
import { Icon } from "./Icon";

/** One choice: ``value`` is what the form sends, ``label`` what the person reads. */
export interface PickerOption {
  value: string;
  label: string;
  /** A second line, such as a project's state or a person's role. */
  detail?: string | undefined;
}

/** Finds the options matching what was typed (everything, or the first page, when empty). */
export type PickerSearch = (query: string, signal: AbortSignal) => Promise<PickerOption[]>;

interface PickerProps {
  label: string;
  /** A short line under the field; the picker itself replaces syntax rules. */
  hint?: string | undefined;
  search: PickerSearch;
  /** The chosen options, in the order chosen. */
  selected: readonly PickerOption[];
  onChange: (selected: PickerOption[]) => void;
  /** Several values, shown as chips; otherwise choosing one replaces the last. */
  multiple?: boolean;
  /** Set to send the values with a form: a hidden input joined by ``separator``. */
  name?: string;
  separator?: string;
  placeholder?: string;
  disabled?: boolean | undefined;
  /** The form cannot be sent until something is chosen (the browser says so, as for any field). */
  required?: boolean | undefined;
  /** Offer what was typed as a new value ("Add …") when nothing matches it exactly, with this
   * line under it; only where a value may name something not listed, such as a GitLab label. */
  allowNew?: string | undefined;
  /** With ``allowNew``: whether what was typed may be added (by default, anything). */
  acceptNew?: ((typed: string) => boolean) | undefined;
  /** How long typing must pause before searching. */
  delayMs?: number;
}

type Found =
  | { state: "idle" }
  | { state: "loading" }
  | { state: "done"; options: PickerOption[] }
  | { state: "failed" };

/**
 * A searchable field that only accepts values that exist (ADR-0024): type to search, choose by
 * name, several as chips. Keyboard: arrows move, Enter chooses, Escape closes, Backspace in an
 * empty field removes the last chip. Follows the WAI-ARIA combobox pattern.
 */
export function Picker({
  label,
  hint,
  search,
  selected,
  onChange,
  multiple = false,
  name,
  separator = ",",
  placeholder,
  disabled = false,
  required = false,
  allowNew,
  acceptNew,
  delayMs = 200,
}: PickerProps) {
  const id = useId();
  const listId = `${id}-list`;
  const hintId = `${id}-hint`;
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [found, setFound] = useState<Found>({ state: "idle" });
  const [active, setActive] = useState(0);
  const run = useEffectEvent(search);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setFound({ state: "loading" });
      run(query.trim(), controller.signal).then(
        (options) => {
          setFound({ state: "done", options });
          setActive(0);
        },
        () => {
          if (!controller.signal.aborted) setFound({ state: "failed" });
        },
      );
    }, delayMs);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [open, query, delayMs]);

  const chosen = new Set(selected.map((option) => option.value));
  const typed = query.trim();
  const listed =
    found.state === "done" ? found.options.filter((option) => !chosen.has(option.value)) : [];
  const fresh =
    allowNew !== undefined &&
    found.state === "done" &&
    typed !== "" &&
    (acceptNew === undefined || acceptNew(typed)) &&
    !chosen.has(typed) &&
    !found.options.some((option) => option.value === typed);
  const adding: PickerOption | null = fresh
    ? { value: typed, label: `Add “${typed}”`, detail: allowNew }
    : null;
  const options = adding ? [...listed, adding] : listed;

  function choose(picked: PickerOption) {
    // A new value is shown by itself once chosen, not as "Add …".
    const option = picked === adding ? { value: picked.value, label: picked.value } : picked;
    onChange(multiple ? [...selected, option] : [option]);
    setQuery("");
    if (!multiple) setOpen(false);
    input.current?.focus();
  }

  function remove(value: string) {
    onChange(selected.filter((option) => option.value !== value));
    input.current?.focus();
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (!open) setOpen(true);
      else setActive((index) => Math.min(index + 1, Math.max(options.length - 1, 0)));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((index) => Math.max(index - 1, 0));
    } else if (event.key === "Enter") {
      // While the list is open, Enter chooses; it never sends the form, even with nothing to
      // choose. With the list closed it does, as in any field.
      if (open) {
        event.preventDefault();
        const option = options[active];
        if (option) choose(option);
      }
    } else if (event.key === "Escape") {
      if (open) {
        event.preventDefault();
        setOpen(false);
      }
    } else if (event.key === "Backspace" && query === "" && selected.length > 0) {
      const last = selected[selected.length - 1];
      if (last) remove(last.value);
    }
  }

  const activeId = open && options[active] ? `${id}-option-${String(active)}` : undefined;

  return (
    <div className="picker">
      <label htmlFor={id} className="form-label">
        {label}
      </label>
      {selected.length > 0 && (
        <ul className="list-unstyled d-flex flex-wrap gap-1 mb-1" aria-label={`${label}: chosen`}>
          {selected.map((option) => (
            <li
              key={option.value}
              className={`${badgeClass("primary")} d-inline-flex align-items-center gap-1`}
            >
              <span>{option.label}</span>
              {!disabled && (
                <button
                  type="button"
                  className="btn-close btn-close-sm p-0 border-0 bg-transparent d-inline-flex"
                  aria-label={`Remove ${option.label}`}
                  onClick={() => {
                    remove(option.value);
                  }}
                >
                  <Icon icon={IconX} size="xs" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="position-relative">
        <input
          ref={input}
          id={id}
          type="text"
          role="combobox"
          className="form-control"
          autoComplete="off"
          value={query}
          placeholder={
            placeholder ?? (multiple || selected.length === 0 ? "Type to search" : "Type to change")
          }
          disabled={disabled}
          // Only an empty field blocks the form: what is chosen lives in the chips.
          required={required && selected.length === 0}
          aria-required={required || undefined}
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={activeId}
          aria-describedby={hint ? hintId : undefined}
          onChange={(event) => {
            setQuery(event.target.value);
            setOpen(true);
          }}
          onFocus={() => {
            setOpen(true);
          }}
          onBlur={() => {
            // Let a click on an option land first.
            setTimeout(() => {
              setOpen(false);
            }, 150);
          }}
          onKeyDown={onKeyDown}
        />
        {open && (
          <div
            id={listId}
            role="listbox"
            aria-label={label}
            className="dropdown-menu show w-100 position-absolute overflow-auto"
            // At least wide enough to read a title beside a short field, never off a phone screen.
            style={{ maxHeight: "16rem", minWidth: "min(24rem, 90vw)", zIndex: 1050 }}
          >
            {found.state === "loading" || found.state === "idle" ? (
              <div className="dropdown-item-text text-secondary">Searching…</div>
            ) : found.state === "failed" ? (
              <div className="dropdown-item-text text-danger">
                The search failed. Type again to retry.
              </div>
            ) : options.length === 0 ? (
              <div className="dropdown-item-text text-secondary">
                {typed ? `Nothing matches “${typed}”` : "Nothing to choose"}
              </div>
            ) : (
              options.map((option, index) => (
                <div
                  key={option.value}
                  id={`${id}-option-${String(index)}`}
                  role="option"
                  tabIndex={-1}
                  aria-selected={index === active}
                  className={`dropdown-item text-wrap${index === active ? " active" : ""}`}
                  onMouseDown={(event) => {
                    event.preventDefault();
                    choose(option);
                  }}
                  onMouseEnter={() => {
                    setActive(index);
                  }}
                >
                  <div>{option.label}</div>
                  {option.detail && <div className="small text-secondary">{option.detail}</div>}
                </div>
              ))
            )}
          </div>
        )}
      </div>
      {name && (
        <input
          type="hidden"
          name={name}
          value={selected.map((option) => option.value).join(separator)}
        />
      )}
      {hint && (
        <p id={hintId} className="form-hint">
          {hint}
        </p>
      )}
    </div>
  );
}
