import type { PickerOption, PickerSearch } from "./Picker";

let all: PickerOption[] | null = null;

/** Every ISO 4217 currency the browser knows, as "EUR" with its name ("Euro") as detail. */
export function currencyOptions(): PickerOption[] {
  if (all === null) {
    const names = new Intl.DisplayNames(undefined, { type: "currency" });
    all = Intl.supportedValuesOf("currency").map((code) => ({
      value: code,
      label: code,
      detail: names.of(code),
    }));
  }
  return all;
}

/** Currencies whose code or name contains what was typed, codes that start with it first. */
export const searchCurrencies: PickerSearch = (query) => {
  const typed = query.trim().toLowerCase();
  const options = currencyOptions();
  if (!typed) return Promise.resolve(options.slice(0, 20));
  const starts = options.filter((option) => option.value.toLowerCase().startsWith(typed));
  const contains = options.filter(
    (option) =>
      !starts.includes(option) &&
      (option.value.toLowerCase().includes(typed) ||
        (option.detail ?? "").toLowerCase().includes(typed)),
  );
  return Promise.resolve([...starts, ...contains].slice(0, 20));
};

/** One currency, sent as its upper-case code. */
export function currencyOption(code: string): PickerOption[] {
  const upper = code.trim().toUpperCase();
  if (!upper) return [];
  return [
    currencyOptions().find((option) => option.value === upper) ?? { value: upper, label: upper },
  ];
}
