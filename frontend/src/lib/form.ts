export type Values = Record<string, unknown>;

export type Field = {
  name: string;
  label: string;
  type?: "text" | "textarea" | "number" | "money" | "date" | "time" | "select" | "lines" | "checkbox" | "email";
  options?: (string | { value: string; label: string })[];
  required?: boolean;
  initial?: string | number | boolean;
  hint?: string;
  wide?: boolean;
  /** Send null instead of an empty string. */
  nullable?: boolean;
};

/** The starting value of a control. */
export function toInput(field: Field, value: unknown): string | boolean {
  if (field.type === "checkbox") return Boolean(value ?? field.initial ?? false);
  if (field.type === "lines") return Array.isArray(value) ? value.join("\n") : "";
  if (field.type === "time") return String(value ?? field.initial ?? "").slice(0, 5);
  if (field.type === "select" && value == null && field.initial === undefined) {
    // The browser shows the first option, so the form must hold it too.
    const first = field.options?.[0];
    return typeof first === "string" ? first : (first?.value ?? "");
  }
  return String(value ?? field.initial ?? "");
}

export function toPayload(fields: Field[], inputs: Record<string, string | boolean>): Values {
  return Object.fromEntries(
    fields.map((field) => {
      const value = inputs[field.name];
      if (typeof value === "boolean") return [field.name, value];
      if (field.type === "lines") return [field.name, value.split("\n").map((line) => line.trim()).filter(Boolean)];
      if (value.trim() === "" && (field.nullable || field.type === "number" || field.type === "money" || field.type === "date")) return [field.name, null];
      return [field.name, field.type === "number" ? Number(value) : value];
    }),
  );
}
