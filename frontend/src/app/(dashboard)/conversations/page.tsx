"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useProperty } from "@/components/property-context";
import { RecordForm } from "@/components/record-form";
import { Badge, Button, Dialog, Empty, Loading, Notice, PageHeader, useAction } from "@/components/ui";
import { api, useApi } from "@/lib/api";
import { addDays, day, label, moment, today } from "@/lib/format";

type Summary = { id: number; display_name: string; channel: string; drafts: number; failed: number; unanswered: number; last_message_at: string; booking_id: number | null; guest_verified: boolean };
type Message = { id: number; direction: "inbound" | "outbound"; status: string; body: string; agent_name: string | null; created_at: string; error: string | null };
type Detail = Summary & { messages: Message[]; access_denial_reason: string | null };
type Booking = { id: number; check_in: string; check_out: string; status: string; guest: { full_name: string } | null };

const channelName = (channel: string) => channel === "whatsapp" ? "WhatsApp" : channel === "email" ? "Email" : "Copy and paste";

export default function ConversationsPage() {
  const { property } = useProperty();
  const { data, error, reload } = useApi<Summary[]>(`/conversations?property_id=${property.id}`);
  const [selected, setSelected] = useState<number>();
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    const timer = setInterval(reload, 20_000);
    return () => clearInterval(timer);
  }, [reload]);

  return (
    <>
      <PageHeader title="Conversations"><Button variant="primary" onClick={() => setAdding(true)}>Add conversation</Button></PageHeader>
      {error && <Notice>{error}</Notice>}
      <div className="grid gap-4 lg:grid-cols-[17rem_1fr]">
        <div className="card self-start overflow-hidden">
          {!data ? <Loading /> : data.length === 0 ? <Empty>Guest messages appear here.</Empty> : (
            <ul className="divide-y divide-line">
              {data.map((item) => (
                <li key={item.id}>
                  <button type="button" aria-current={selected === item.id} onClick={() => setSelected(item.id)} className={`w-full px-4 py-3 text-left ${selected === item.id ? "bg-brand-soft" : "hover:bg-canvas"}`}>
                    <span className="flex items-center justify-between gap-2"><span className="truncate font-medium">{item.display_name}</span>{item.failed > 0 ? <Badge value="failed" /> : item.unanswered > 0 ? <Badge value="unanswered" /> : item.drafts > 0 && <Badge value={item.drafts === 1 ? "draft" : `${item.drafts} drafts`} />}</span>
                    <span className="text-xs text-muted">{channelName(item.channel)}, {moment(item.last_message_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        {selected ? <Thread key={selected} id={selected} onChange={reload} /> : <div className="card"><Empty>Choose a conversation to read it.</Empty></div>}
      </div>
      {adding && (
        <Dialog title="Add conversation" onClose={() => setAdding(false)}>
          <p className="mb-4 text-sm text-muted">Use this for Airbnb and other platforms without a connected channel. Paste the guest’s messages here, then copy the reply back.</p>
          <RecordForm columns={1} fields={[{ name: "display_name", label: "Guest name", required: true }]} submit="Add conversation" onSubmit={async (payload) => {
            const created = await api<Summary>("/conversations", "POST", { ...payload, property_id: property.id });
            setAdding(false);
            setSelected(created.id);
            reload();
          }} />
        </Dialog>
      )}
    </>
  );
}

function Thread({ id, onChange }: { id: number; onChange: () => void }) {
  const { property } = useProperty();
  const { data, error, reload } = useApi<Detail>(`/conversations/${id}`);
  const { data: bookings } = useApi<Booking[]>(`/bookings?property_id=${property.id}&start=${addDays(today(), -30)}`);
  const [text, setText] = useState("");
  const [copy, setCopy] = useState<string>();
  const [copied, setCopied] = useState(false);
  const { busy, error: failure, run } = useAction();
  const end = useRef<HTMLDivElement>(null);
  const count = data?.messages.length;

  useEffect(() => {
    const timer = setInterval(reload, 10_000);
    return () => clearInterval(timer);
  }, [reload]);
  useEffect(() => end.current?.scrollIntoView({ block: "nearest" }), [count]);

  async function act(action: () => Promise<unknown>) {
    const succeeded = await run(action);
    reload();
    onChange();
    return succeeded;
  }
  const send = (path: string, body?: unknown) => act(async () => {
    const result = await api<{ text_to_copy: string | null }>(path, "POST", body);
    setCopied(false);
    setCopy(result.text_to_copy ?? undefined);
  });
  async function submit(event: FormEvent, asGuest: boolean) {
    event.preventDefault();
    const body = text.trim();
    if (!body) return;
    const succeeded = asGuest ? await act(() => api(`/conversations/${id}/inbound`, "POST", { body })) : await send(`/conversations/${id}/messages`, { body });
    if (succeeded) setText("");
  }

  if (!data) return <div className="card">{error ? <Notice>{error}</Notice> : <Loading />}</div>;
  const manual = data.channel === "manual";

  return (
    <div className="card flex min-w-0 flex-col">
      <div className="space-y-3 border-b border-line p-4">
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <h2 className="mr-auto text-base font-semibold">{data.display_name}</h2>
          <label className="flex items-center gap-2">Booking
            <select className="control !w-auto max-w-60" disabled={busy} value={data.booking_id ?? ""} onChange={(event) => void act(() => api(`/conversations/${id}`, "PATCH", { booking_id: event.target.value ? Number(event.target.value) : null }))}>
              <option value="">Not linked</option>
              {bookings?.filter((booking) => booking.status === "confirmed" || booking.id === data.booking_id).map((booking) => (
                <option key={booking.id} value={booking.id}>{booking.guest?.full_name ?? "Guest"}, {day(booking.check_in, { day: "numeric", month: "short" })} to {day(booking.check_out, { day: "numeric", month: "short" })}</option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" className="size-4 accent-brand" disabled={busy} checked={data.guest_verified} onChange={(event) => void act(() => api(`/conversations/${id}`, "PATCH", { guest_verified: event.target.checked }))} />
            Guest verified
          </label>
        </div>
        <p className={`text-sm ${data.access_denial_reason ? "text-muted" : "text-positive"}`}>
          {data.access_denial_reason ? `Access details are withheld: ${data.access_denial_reason}.` : "This guest may receive access details now."}
        </p>
      </div>
      <div className="max-h-[32rem] flex-1 space-y-4 overflow-y-auto p-4">
        {data.messages.length === 0 && <Empty>No messages yet.</Empty>}
        {data.messages.map((message) => <Bubble key={message.id} message={message} busy={busy} manual={manual} act={act} send={send} />)}
        <div ref={end} />
      </div>
      <div className="space-y-3 border-t border-line p-4">
        {failure && <Notice>{failure}</Notice>}
        {copy && (
          <Notice tone="positive">
            <p className="mb-2 font-medium">Copy this reply to the guest’s platform:</p>
            <p className="mb-2 whitespace-pre-wrap text-ink">{copy}</p>
            <Button onClick={() => void navigator.clipboard.writeText(copy).then(() => setCopied(true))}>{copied ? "Copied" : "Copy reply"}</Button>{" "}
            <Button variant="quiet" onClick={() => setCopy(undefined)}>Hide</Button>
          </Notice>
        )}
        <form onSubmit={(event) => void submit(event, false)} className="space-y-2">
          <textarea className="control" rows={3} aria-label="Message" placeholder={manual ? "Paste a guest message, or write your own reply" : "Write a reply"} value={text} onChange={(event) => setText(event.target.value)} />
          <div className="flex flex-wrap justify-end gap-2">
            {manual && <Button disabled={busy || !text.trim()} onClick={(event) => void submit(event, true)}>{busy ? "Working…" : "Add as guest message"}</Button>}
            <Button type="submit" variant="primary" disabled={busy || !text.trim()}>{manual ? "Prepare reply to copy" : "Send reply"}</Button>
          </div>
        </form>
      </div>
    </div>
  );
}

function Bubble({ message, busy, manual, act, send }: { message: Message; busy: boolean; manual: boolean; act: (action: () => Promise<unknown>) => Promise<boolean>; send: (path: string) => Promise<boolean> }) {
  const [draft, setDraft] = useState<string>();
  const outbound = message.direction === "outbound";
  const pending = outbound && ["draft", "failed"].includes(message.status);
  return (
    <article className={`max-w-[85%] ${outbound ? "ml-auto" : ""}`}>
      <div className={`rounded-lg px-3 py-2 text-sm ${pending ? "border border-dashed border-brand bg-surface" : outbound ? "bg-brand-soft" : "bg-canvas"} ${message.status === "discarded" ? "opacity-50" : ""}`}>
        {draft === undefined ? <p className="break-words whitespace-pre-wrap">{message.body}</p> : <textarea className="control" rows={6} aria-label="Edit draft" value={draft} onChange={(event) => setDraft(event.target.value)} />}
      </div>
      <p className={`mt-1 flex flex-wrap items-center gap-2 text-xs text-muted ${outbound ? "justify-end" : ""}`}>
        {message.agent_name && `${label(message.agent_name)} agent, `}{moment(message.created_at)}{outbound && <Badge value={message.status} />}
      </p>
      {message.error && <p className="mt-1 text-xs text-danger">{message.error}</p>}
      {pending && (
        <div className="mt-2 flex flex-wrap justify-end gap-2">
          {draft === undefined ? (
            <>
              <Button disabled={busy} onClick={() => void act(() => api(`/messages/${message.id}/discard`, "POST"))}>Discard</Button>
              <Button disabled={busy} onClick={() => setDraft(message.body)}>Edit</Button>
              <Button variant="primary" disabled={busy} onClick={() => void send(`/messages/${message.id}/send`)}>{manual ? "Approve and copy" : "Approve and send"}</Button>
            </>
          ) : (
            <>
              <Button onClick={() => setDraft(undefined)}>Cancel</Button>
              <Button variant="primary" disabled={busy || !draft.trim()} onClick={async () => { if (await act(() => api(`/messages/${message.id}`, "PATCH", { body: draft }))) setDraft(undefined); }}>Save draft</Button>
            </>
          )}
        </div>
      )}
    </article>
  );
}
