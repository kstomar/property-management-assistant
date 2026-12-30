"use client";

import { useProperty } from "@/components/property-context";
import { Badge, Button, Card, Empty, Loading, Notice, PageHeader, useAction } from "@/components/ui";
import { api, useApi } from "@/lib/api";
import { label, moment } from "@/lib/format";

type Approval = { id: number; kind: string; summary: string; status: string; requested_by: string; created_at: string; decided_at: string | null; result: string };

export default function ApprovalsPage() {
  const { property } = useProperty();
  const { data, error, reload } = useApi<Approval[]>(`/approvals?property_id=${property.id}`);
  const { busy, error: failure, run } = useAction();
  const decide = async (id: number, approve: boolean) => {
    await run(() => api(`/approvals/${id}/decision`, "POST", { approve }));
    reload();
  };
  const pending = data?.filter((item) => item.status === "pending");
  const decided = data?.filter((item) => item.status !== "pending");

  return (
    <>
      <PageHeader title="Approvals" />
      {(error || failure) && <div className="mb-4"><Notice>{error ?? failure}</Notice></div>}
      {!pending || !decided ? !error && <Loading /> : (
        <div className="space-y-6">
          <Card title="Waiting for you">
            {pending.length === 0 ? <Empty>Booking requests, price changes and refunds appear here before anything happens.</Empty> : (
              <ul className="divide-y divide-line">
                {pending.map((item) => (
                  <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                    <div className="min-w-0 flex-1 basis-72">
                      <p className="font-medium">{label(item.kind)}</p>
                      <p className="text-sm break-words">{item.summary}</p>
                      <p className="text-xs text-muted">Requested by {item.requested_by === "owner" ? "you" : `the ${item.requested_by.replaceAll("_", " ")} agent`}, {moment(item.created_at)}</p>
                    </div>
                    <div className="flex gap-2">
                      <Button disabled={busy} onClick={() => void decide(item.id, false)}>Reject</Button>
                      <Button variant="primary" disabled={busy} onClick={() => void decide(item.id, true)}>Approve</Button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          {decided.length > 0 && (
            <Card title="Decided">
              <ul className="divide-y divide-line text-sm">
                {decided.map((item) => (
                  <li key={item.id} className="flex items-start justify-between gap-3 py-3">
                    <div className="min-w-0"><p className="break-words">{item.summary}</p>{item.result && <p className="text-muted">{item.result}</p>}</div>
                    <Badge value={item.status} />
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      )}
    </>
  );
}
