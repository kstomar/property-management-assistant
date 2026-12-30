"use client";

import type { Field } from "@/components/record-form";
import { RecordTable } from "@/components/record-table";
import { Badge, Button, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { day, label, today } from "@/lib/format";

const fields: Field[] = [
  { name: "guest_name", label: "Guest name", required: true },
  { name: "rating", label: "Rating out of 5", type: "select", options: ["5", "4", "3", "2", "1"], required: true, initial: "5" },
  { name: "source", label: "Platform", required: true, initial: "airbnb" },
  { name: "reviewed_on", label: "Date", type: "date", required: true, initial: today() },
  { name: "body", label: "Review", type: "textarea" },
  { name: "response", label: "Your response", type: "textarea" },
];

export default function ReviewsPage() {
  return (
    <>
      <PageHeader title="Reviews" />
      <p className="mb-2 text-sm text-muted">Approve a response, then copy it to the platform yourself. Nothing is posted for you.</p>
      <RecordTable
        path="reviews" noun="review" fields={fields} empty="Add a review to draft a response."
        columns={[
          { label: "Guest", render: (row) => <><p className="font-medium">{String(row.guest_name)}</p><p className="whitespace-nowrap text-muted">{label(String(row.source))}, {day(String(row.reviewed_on))}</p><p>{String(row.rating)} out of 5</p></> },
          { label: "Review and response", render: (row) => (
            <div className="min-w-64 space-y-2">
              <p>{String(row.body)}</p>
              {row.response ? <div className="rounded-md bg-canvas p-3"><p className="mb-1 whitespace-pre-wrap">{String(row.response)}</p><Badge value={String(row.response_status)} /></div> : null}
            </div>
          ) },
        ]}
        actions={(row, { busy, run }) => (
          <>
            {row.response_status !== "approved" && <Button disabled={busy} onClick={() => run(() => api(`/reviews/${row.id}/draft`, "POST"))}>{row.response ? "Draft again" : "Draft response"}</Button>}
            {row.response && row.response_status !== "approved" ? <Button variant="primary" disabled={busy} onClick={() => run(() => api(`/reviews/${row.id}`, "PATCH", { response_status: "approved" }))}>Approve</Button> : null}
            {row.response_status === "approved" && <Button disabled={busy} onClick={() => run(() => navigator.clipboard.writeText(String(row.response)))}>Copy response</Button>}
          </>
        )}
      />
    </>
  );
}
