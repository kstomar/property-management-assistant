"use client";

import type { Field } from "@/components/record-form";
import { RecordTable } from "@/components/record-table";
import { Button, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { label } from "@/lib/format";

const fields: Field[] = [
  { name: "name", label: "Item", required: true, wide: true },
  { name: "category", label: "Category", required: true, initial: "supplies" },
  { name: "unit", label: "Unit", required: true, initial: "pieces" },
  { name: "quantity", label: "Quantity", type: "number", required: true, initial: 0 },
  { name: "reorder_level", label: "Reorder at", type: "number", required: true, initial: 0 },
];

export default function InventoryPage() {
  return (
    <>
      <PageHeader title="Inventory" />
      <RecordTable
        path="inventory" noun="item" fields={fields} empty="Add linen and supplies to track them here."
        columns={[
          { label: "Item", render: (row) => <span className="font-medium">{String(row.name)}</span> },
          { label: "Category", render: (row) => label(String(row.category)) },
          { label: "Quantity", render: (row) => <>{String(row.quantity)} {String(row.unit)}{Number(row.quantity) <= Number(row.reorder_level) && <span className="ml-2 rounded bg-caution-soft px-2 py-0.5 text-xs font-medium text-caution">Reorder</span>}</> },
          { label: "Reorder at", numeric: true, render: (row) => String(row.reorder_level) },
        ]}
        actions={(row, { busy, run }) => {
          const change = (amount: number) => run(() => api(`/inventory/${row.id}`, "PATCH", { quantity: Number(row.quantity) + amount }));
          return <><Button aria-label={`Use one ${row.name}`} disabled={busy || Number(row.quantity) === 0} onClick={() => change(-1)}>−1</Button><Button aria-label={`Add one ${row.name}`} disabled={busy} onClick={() => change(1)}>+1</Button></>;
        }}
      />
    </>
  );
}
