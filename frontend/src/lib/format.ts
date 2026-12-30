export function money(amount: string | number | null | undefined, currency: string): string {
  if (amount === null || amount === undefined) return "Not set";
  return new Intl.NumberFormat("en-GB", { style: "currency", currency }).format(Number(amount));
}

export function compactMoney(amount: number, currency: string): string {
  return new Intl.NumberFormat("en-GB", { style: "currency", currency, notation: amount >= 10_000 ? "compact" : "standard", maximumFractionDigits: 0 }).format(amount);
}

/** Calendar dates are plain YYYY-MM-DD strings. UTC keeps them free of time zone shifts. */
export function day(value: string, options: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", year: "numeric" }): string {
  return new Intl.DateTimeFormat("en-GB", { ...options, timeZone: "UTC" }).format(new Date(`${value.slice(0, 10)}T00:00:00Z`));
}

export function moment(value: string): string {
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(value));
}

export function addDays(value: string, days: number): string {
  const date = new Date(`${value}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export function addMonths(value: string, months: number): string {
  const date = new Date(`${value.slice(0, 7)}-01T00:00:00Z`);
  date.setUTCMonth(date.getUTCMonth() + months);
  return date.toISOString().slice(0, 10);
}

export function today(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

export function nightsBetween(start: string, end: string): number {
  return Math.round((Date.parse(end) - Date.parse(start)) / 86_400_000);
}

/** Every day shown in a month view, in whole weeks from Monday. */
export function monthGrid(month: string): string[] {
  const first = `${month.slice(0, 7)}-01`;
  const weekday = (new Date(`${first}T00:00:00Z`).getUTCDay() + 6) % 7;
  const start = addDays(first, -weekday);
  const length = nightsBetween(start, addMonths(first, 1));
  return Array.from({ length: Math.ceil(length / 7) * 7 }, (_, index) => addDays(start, index));
}

export function label(value: string): string {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Round axis limits up to a clean number and return the ticks from zero. */
export function axisTicks(maximum: number, count = 4): number[] {
  if (maximum <= 0) return [0, 1];
  const rough = maximum / count;
  const scale = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((factor) => factor * scale).find((value) => value >= rough) ?? rough;
  return Array.from({ length: Math.ceil(maximum / step) + 1 }, (_, index) => index * step);
}
