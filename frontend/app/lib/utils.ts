import type { ClassValue } from "clsx"
import { clsx } from "clsx"
import { twMerge } from "tailwind-merge"
import { formatDistanceToNow } from "date-fns"
import { getDateFnsLocale, parseServerTime } from "./locale"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function formatRelativeTime(dateStr: string): string {
  if (!dateStr) return ""
  return formatDistanceToNow(parseServerTime(dateStr), { addSuffix: true, locale: getDateFnsLocale() })
}

