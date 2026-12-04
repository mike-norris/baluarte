import { useEffect, useRef, useState } from "react";

import { Picker, type PickerOption, type PickerSearch } from "./Picker";

/**
 * A picker that is a plain form field: it starts from ``initial`` (values joined by
 * ``separator``), sends the chosen values under ``name``, and empties when its form is reset,
 * as any other field does.
 */
export function PickerField({
  name,
  label,
  hint,
  search,
  initial = "",
  multiple = false,
  separator = ",",
  allowNew,
  required,
}: {
  name: string;
  label: string;
  hint?: string | undefined;
  search: PickerSearch;
  initial?: string;
  multiple?: boolean;
  separator?: string;
  allowNew?: string | undefined;
  required?: boolean | undefined;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [selected, setSelected] = useState<PickerOption[]>(() =>
    initial
      .split(separator)
      .map((value) => value.trim())
      .filter(Boolean)
      .map((value) => ({ value, label: value })),
  );

  useEffect(() => {
    const form = box.current?.closest("form");
    if (!form) return;
    const clear = () => {
      setSelected([]);
    };
    form.addEventListener("reset", clear);
    return () => {
      form.removeEventListener("reset", clear);
    };
  }, []);

  return (
    <div ref={box}>
      <Picker
        label={label}
        hint={hint}
        name={name}
        search={search}
        selected={selected}
        onChange={setSelected}
        multiple={multiple}
        separator={separator}
        allowNew={allowNew}
        required={required}
      />
    </div>
  );
}
