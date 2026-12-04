import type { PickerOption, PickerSearch } from "../ui/Picker";
import { PRESETS } from "./format";

/** The registered amr values (RFC 8176), with what each says about the sign-in. */
const AMR: PickerOption[] = (
  [
    ["mfa", "More than one factor"],
    ["otp", "One-time password"],
    ["hwk", "Key held in hardware"],
    ["swk", "Key held in software"],
    ["sc", "Smart card"],
    ["pop", "Proof of possession of a key"],
    ["fpt", "Fingerprint"],
    ["face", "Face"],
    ["iris", "Iris"],
    ["retina", "Retina"],
    ["vbm", "Voice"],
    ["sms", "Code sent by text message"],
    ["tel", "Telephone call"],
    ["pin", "PIN"],
    ["pwd", "Password"],
    ["kba", "Knowledge-based questions"],
    ["mca", "Several channels"],
    ["rba", "Risk-based"],
    ["geo", "Location"],
    ["wia", "Windows integrated authentication"],
    ["user", "The user was present"],
  ] as const
).map(([value, detail]) => ({ value, label: value, detail }));

/** acr values the presets ask for. */
const ACR: PickerOption[] = Object.values(PRESETS).flatMap((preset) =>
  preset.acr ? [{ value: preset.acr, label: preset.acr, detail: preset.label }] : [],
);

function filtered(options: PickerOption[]): PickerSearch {
  return (query) => {
    const typed = query.trim().toLowerCase();
    return Promise.resolve(
      options.filter(
        (option) =>
          !typed ||
          option.value.toLowerCase().includes(typed) ||
          (option.detail ?? "").toLowerCase().includes(typed),
      ),
    );
  };
}

export const searchAmr = filtered(AMR);
export const searchAcr = filtered(ACR);
