import { useEffect, useState } from "react";

import { getProject } from "../api/gitlab";
import { Picker, type PickerOption } from "../ui/Picker";
import {
  asOptions,
  searchGroups,
  searchProjectIds,
  searchProjects,
  searchTopGroups,
  splitList,
} from "./pickers";

interface FieldProps {
  /** The form field the values are sent as. */
  name: string;
  label: string;
  hint?: string | undefined;
  /** What the form held before: a path, or a comma-separated list. */
  initial: string;
  disabled?: boolean | undefined;
  onChange?: (values: string[]) => void;
}

function useChosen(initial: string, onChange?: (values: string[]) => void) {
  const [selected, setSelected] = useState<PickerOption[]>(() => asOptions(splitList(initial)));
  const change = (next: PickerOption[]) => {
    setSelected(next);
    onChange?.(next.map((option) => option.value));
  };
  return [selected, change, setSelected] as const;
}

/** One monitored group, chosen by path. */
export function GroupField({ name, label, hint, initial, disabled, onChange }: FieldProps) {
  const [selected, change] = useChosen(initial, onChange);
  return (
    <Picker
      label={label}
      hint={hint}
      name={name}
      search={searchGroups}
      selected={selected}
      onChange={change}
      disabled={disabled}
    />
  );
}

/** Several monitored groups, chosen by path; ``top`` keeps to top-level groups. */
export function GroupsField({
  name,
  label,
  hint,
  initial,
  disabled,
  onChange,
  top = false,
}: FieldProps & { top?: boolean }) {
  const [selected, change] = useChosen(initial, onChange);
  return (
    <Picker
      label={label}
      hint={hint}
      name={name}
      multiple
      search={top ? searchTopGroups : searchGroups}
      selected={selected}
      onChange={change}
      disabled={disabled}
    />
  );
}

/** Several monitored projects, chosen by path and sent as paths. */
export function ProjectsField({ name, label, hint, initial, disabled, onChange }: FieldProps) {
  const [selected, change] = useChosen(initial, onChange);
  return (
    <Picker
      label={label}
      hint={hint}
      name={name}
      multiple
      search={searchProjects}
      selected={selected}
      onChange={change}
      disabled={disabled}
    />
  );
}

/** Monitored projects, chosen by path but sent as GitLab IDs, as the API takes them; one unless
 * ``multiple``. */
export function ProjectIdsField({
  name,
  label,
  hint,
  initial,
  disabled,
  onChange,
  multiple = true,
}: FieldProps & { multiple?: boolean }) {
  const [selected, change, setSelected] = useChosen(initial, onChange);
  // IDs carried over from a link are shown by path once they are looked up.
  useEffect(() => {
    const values = splitList(initial);
    if (!values.some((value) => /^\d+$/.test(value))) return;
    const controller = new AbortController();
    // Anything else is kept as it came, so the form's own checks can name it.
    void Promise.all(
      values.map((id) =>
        /^\d+$/.test(id)
          ? getProject(Number(id), controller.signal)
              .then((detail) => ({ value: id, label: detail.project.path_with_namespace }))
              // Any failure, including an unexpected answer, still shows the ID.
              .catch(() => ({ value: id, label: `Project ${id}` }))
          : Promise.resolve({ value: id, label: id }),
      ),
    ).then((options) => {
      if (!controller.signal.aborted) setSelected(options);
    });
    return () => {
      controller.abort();
    };
  }, [initial, setSelected]);
  return (
    <Picker
      label={label}
      hint={hint}
      name={name}
      multiple={multiple}
      search={searchProjectIds}
      selected={selected}
      onChange={change}
      disabled={disabled}
    />
  );
}
