import {
  IconAlertCircle,
  IconAlertTriangle,
  IconArrowBackUp,
  IconBan,
  IconCheck,
  IconCircleCheck,
  IconCircleDashed,
  IconCircleX,
  IconClockExclamation,
  IconCopy,
  IconDeviceFloppy,
  IconDownload,
  IconFilter,
  IconHelpCircle,
  IconInfoCircle,
  IconPencil,
  IconPlus,
  IconSend,
  IconShieldHalf,
  IconSignature,
  IconTrash,
  IconUpload,
  IconX,
  type Icon,
} from "@tabler/icons-react";

/**
 * One meaning, one icon (docs/ICONS.md). A status always pairs its colour with a distinct shape,
 * so it never depends on colour alone.
 */
export const STATUS_ICONS = {
  success: IconCircleCheck,
  fail: IconCircleX,
  warning: IconAlertTriangle,
  danger: IconAlertCircle,
  info: IconInfoCircle,
  unknown: IconHelpCircle,
  unsupported: IconBan,
  excepted: IconShieldHalf,
  pending: IconCircleDashed,
  overdue: IconClockExclamation,
  attest: IconSignature,
} as const satisfies Record<string, Icon>;

/** Verbs that start a button's label, and the icon that anchors each. */
export const ACTION_ICONS = {
  approve: IconCheck,
  reject: IconX,
  save: IconDeviceFloppy,
  export: IconDownload,
  download: IconDownload,
  delete: IconTrash,
  remove: IconX,
  edit: IconPencil,
  add: IconPlus,
  new: IconPlus,
  create: IconPlus,
  copy: IconCopy,
  submit: IconSend,
  send: IconSend,
  withdraw: IconArrowBackUp,
  upload: IconUpload,
  filter: IconFilter,
} as const satisfies Record<string, Icon>;

export type Action = keyof typeof ACTION_ICONS;
