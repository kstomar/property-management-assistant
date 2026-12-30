"use client";

import { useState } from "react";
import type { Field } from "@/components/record-form";
import { RecordTable } from "@/components/record-table";
import { Badge, Button, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { day } from "@/lib/format";

const fields: Field[] = [
  { name: "title", label: "Task", required: true, wide: true },
  { name: "scheduled_for", label: "Date", type: "date", required: true },
  { name: "assignee", label: "Assigned to" },
  { name: "status", label: "Status", type: "select", options: ["scheduled", "in_progress", "done", "cancelled"] },
  { name: "checklist", label: "Checklist", type: "lines" },
  { name: "notes", label: "Notes", type: "textarea" },
];

export default function HousekeepingPage() {
  const [all, setAll] = useState(false);
  return (
    <>
      <PageHeader title="Housekeeping">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-brand" checked={all} onChange={(event) => setAll(event.target.checked)} />Show finished tasks</label>
      </PageHeader>
      <RecordTable
        path="housekeeping" noun="task" fields={fields} oldestFirst={!all}
        empty="No tasks are open. Each confirmed booking adds a turnover clean."
        filter={(row) => all || !["done", "cancelled"].includes(String(row.status))}
        columns={[
          { label: "Date", render: (row) => <span className="whitespace-nowrap">{day(String(row.scheduled_for))}</span> },
          { label: "Task", render: (row) => {
            const checklist = row.checklist as string[];
            return <><p className="font-medium">{String(row.title)}</p>{checklist.length > 0 && <details className="text-muted"><summary className="cursor-pointer">{checklist.length} checklist items</summary><ul className="list-disc pl-5">{checklist.map((item) => <li key={item}>{item}</li>)}</ul></details>}</>;
          } },
          { label: "Assigned to", render: (row) => String(row.assignee) || <span className="text-muted">Nobody</span> },
          { label: "Status", render: (row) => <Badge value={String(row.status)} /> },
        ]}
        actions={(row, { busy, run }) => row.status !== "done" && row.status !== "cancelled" && (
          <Button variant="primary" disabled={busy} onClick={() => run(() => api(`/housekeeping/${row.id}`, "PATCH", { status: "done" }))}>Mark done</Button>
        )}
      />
    </>
  );
}
