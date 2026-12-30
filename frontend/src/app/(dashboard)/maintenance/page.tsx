"use client";

import { useState } from "react";
import { useProperty } from "@/components/property-context";
import type { Field } from "@/components/record-form";
import { RecordTable } from "@/components/record-table";
import { Badge, Button, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { money, moment } from "@/lib/format";

const fields: Field[] = [
  { name: "title", label: "Problem", required: true, wide: true },
  { name: "description", label: "Details", type: "textarea" },
  { name: "priority", label: "Priority", type: "select", options: ["low", "normal", "high", "urgent"], initial: "normal" },
  { name: "status", label: "Status", type: "select", options: ["open", "in_progress", "resolved"] },
  { name: "vendor", label: "Contractor" },
  { name: "cost", label: "Cost", type: "money", nullable: true, hint: "Add the payment under Expenses too" },
];

export default function MaintenancePage() {
  const { property } = useProperty();
  const [all, setAll] = useState(false);
  return (
    <>
      <PageHeader title="Maintenance">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-brand" checked={all} onChange={(event) => setAll(event.target.checked)} />Show resolved requests</label>
      </PageHeader>
      <RecordTable
        path="maintenance" noun="request" fields={fields} empty="No open requests."
        filter={(row) => all || row.status !== "resolved"}
        columns={[
          { label: "Problem", render: (row) => <><p className="font-medium">{String(row.title)}</p><p className="text-muted">Reported by {String(row.reported_by)}, {moment(String(row.created_at))}</p></> },
          { label: "Priority", render: (row) => <Badge value={String(row.priority)} /> },
          { label: "Status", render: (row) => <Badge value={String(row.status)} /> },
          { label: "Contractor", render: (row) => String(row.vendor) || <span className="text-muted">None</span> },
          { label: "Cost", numeric: true, render: (row) => row.cost === null ? "" : money(String(row.cost), property.currency) },
        ]}
        actions={(row, { busy, run }) => row.status !== "resolved" && (
          <Button variant="primary" disabled={busy} onClick={() => run(() => api(`/maintenance/${row.id}`, "PATCH", { status: "resolved" }))}>Mark resolved</Button>
        )}
      />
    </>
  );
}
