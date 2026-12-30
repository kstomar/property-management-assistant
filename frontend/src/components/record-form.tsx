"use client";

import { useState, type FormEvent } from "react";
import { toInput, toPayload, type Field, type Values } from "@/lib/form";
import { label } from "@/lib/format";
import { Button, Labeled, Notice, useAction } from "./ui";

export type { Field, Values };

export function RecordForm({ fields, values, submit, onSubmit, columns = 2 }: { fields: Field[]; values?: Values; submit: string; onSubmit: (payload: Values) => Promise<unknown>; columns?: 1 | 2 }) {
  const [inputs, setInputs] = useState(() => Object.fromEntries(fields.map((field) => [field.name, toInput(field, values?.[field.name])])));
  const { busy, error, run } = useAction();

  function handle(event: FormEvent) {
    event.preventDefault();
    void run(() => onSubmit(toPayload(fields, inputs)));
  }

  return (
    <form onSubmit={handle} className="space-y-4">
      <div className={`grid gap-4 ${columns === 2 ? "sm:grid-cols-2" : ""}`}>
        {fields.map((field) => {
          const value = inputs[field.name];
          const change = (next: string | boolean) => setInputs((current) => ({ ...current, [field.name]: next }));
          if (field.type === "checkbox") {
            return (
              <label key={field.name} className="flex items-start gap-2 text-sm sm:col-span-2">
                <input type="checkbox" checked={Boolean(value)} onChange={(event) => change(event.target.checked)} className="mt-0.5 size-4 accent-brand" />
                <span>
                  <span className="font-medium">{field.label}</span>
                  {field.hint && <span className="block text-muted">{field.hint}</span>}
                </span>
              </label>
            );
          }
          const shared = { className: "control", required: field.required, value: String(value) };
          const isLong = field.type === "textarea" || field.type === "lines";
          return (
            <div key={field.name} className={field.wide || isLong ? "sm:col-span-2" : ""}>
              <Labeled name={field.label} hint={field.hint ?? (field.type === "lines" ? "One per line" : undefined)}>
                {isLong ? (
                  <textarea {...shared} rows={4} onChange={(event) => change(event.target.value)} />
                ) : field.type === "select" ? (
                  <select {...shared} onChange={(event) => change(event.target.value)}>
                    {field.options?.map((option) => {
                      const item = typeof option === "string" ? { value: option, label: label(option) } : option;
                      return <option key={item.value} value={item.value}>{item.label}</option>;
                    })}
                  </select>
                ) : (
                  <input
                    {...shared}
                    type={field.type === "money" ? "number" : (field.type ?? "text")}
                    min={field.type === "number" || field.type === "money" ? 0 : undefined}
                    step={field.type === "money" ? "0.01" : undefined}
                    onChange={(event) => change(event.target.value)}
                  />
                )}
              </Labeled>
            </div>
          );
        })}
      </div>
      {error && <Notice>{error}</Notice>}
      <Button type="submit" variant="primary" disabled={busy}>{busy ? "Saving…" : submit}</Button>
    </form>
  );
}
