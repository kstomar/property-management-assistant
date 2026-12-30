import { describe, expect, it } from "vitest";
import { toInput, toPayload, type Field } from "./form";

const status: Field = { name: "status", label: "Status", type: "select", options: ["open", "done"] };
const guest: Field = { name: "guest_id", label: "Guest", type: "select", nullable: true, options: [{ value: "", label: "None" }, { value: "7", label: "Maya" }] };

describe("form values", () => {
  it("submits the option an untouched select shows", () => {
    expect(toInput(status, undefined)).toBe("open");
    expect(toInput({ ...status, initial: "done" }, undefined)).toBe("done");
    expect(toInput(status, "done")).toBe("done");
    expect(toPayload([guest], { guest_id: toInput(guest, null) })).toEqual({ guest_id: null });
  });
  it("converts each field type", () => {
    const fields: Field[] = [
      { name: "count", label: "Count", type: "number" }, { name: "cost", label: "Cost", type: "money", nullable: true },
      { name: "rules", label: "Rules", type: "lines" }, { name: "auto", label: "Auto", type: "checkbox" }, { name: "note", label: "Note" },
    ];
    expect(toPayload(fields, { count: "3", cost: "", rules: " a \n\nb", auto: true, note: "" })).toEqual({ count: 3, cost: null, rules: ["a", "b"], auto: true, note: "" });
  });
});
