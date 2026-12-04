import { Picker } from "./Picker";
import { currencyOption, searchCurrencies } from "./currencies";

/** One ISO 4217 currency, chosen by code or name. */
export function CurrencyField({
  value,
  onChange,
  label = "Currency",
  hint,
  required = false,
}: {
  value: string;
  onChange: (code: string) => void;
  label?: string;
  hint?: string | undefined;
  required?: boolean;
}) {
  return (
    <Picker
      label={label}
      hint={hint}
      search={searchCurrencies}
      selected={currencyOption(value)}
      onChange={(chosen) => {
        onChange(chosen[0]?.value ?? "");
      }}
      required={required}
      delayMs={0}
    />
  );
}
