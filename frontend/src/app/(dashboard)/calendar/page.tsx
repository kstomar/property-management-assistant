"use client";

import { useState } from "react";
import { useProperty } from "@/components/property-context";
import { RecordForm, type Field, type Values } from "@/components/record-form";
import { Badge, Button, ConfirmButton, Dialog, Loading, Notice, PageHeader, useAction } from "@/components/ui";
import { api, useApi } from "@/lib/api";
import { addDays, addMonths, day, label, money, monthGrid, nightsBetween, today } from "@/lib/format";

type Guest = { id: number; full_name: string };
type Booking = {
  id: number; guest_id: number | null; guest: Guest | null; calendar_feed_id: number | null; source: string; status: string;
  check_in: string; check_out: string; guests_count: number; total_amount: string | null; notes: string;
  checked_in_at: string | null; checked_out_at: string | null;
};
type Conflict = { id: number; check_in: string; check_out: string; detail: string };
type Quote = { available: boolean; reasons: string[]; total: string; currency: string; nights: number; calendars_current: boolean };

const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const typeField: Field = { name: "status", label: "Type", type: "select", options: [{ value: "confirmed", label: "Guest booking" }, { value: "blocked", label: "Block these dates" }] };
const titleOf = (booking: Booking) => booking.status === "blocked" ? "Blocked" : (booking.guest?.full_name ?? `${label(booking.source)} guest`);

export default function CalendarPage() {
  const { property } = useProperty();
  const [month, setMonth] = useState(() => `${today().slice(0, 7)}-01`);
  const [open, setOpen] = useState<Booking>();
  const [adding, setAdding] = useState(false);
  const grid = monthGrid(month);
  const { data: bookings, error, reload } = useApi<Booking[]>(`/bookings?property_id=${property.id}&start=${grid[0]}&end=${addDays(grid[grid.length - 1], 1)}`);
  const { data: conflicts } = useApi<Conflict[]>(`/calendar-conflicts?property_id=${property.id}`);
  const active = bookings?.filter((booking) => booking.status !== "cancelled") ?? [];

  return (
    <>
      <PageHeader title="Booking calendar">
        <Button aria-label="Previous month" onClick={() => setMonth(addMonths(month, -1))}>‹</Button>
        <span className="min-w-36 text-center font-medium">{day(month, { month: "long", year: "numeric" })}</span>
        <Button aria-label="Next month" onClick={() => setMonth(addMonths(month, 1))}>›</Button>
        <Button onClick={() => setMonth(`${today().slice(0, 7)}-01`)}>Today</Button>
        <Button variant="primary" onClick={() => setAdding(true)}>Add booking</Button>
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      {conflicts && conflicts.length > 0 && (
        <div className="mb-4"><Notice>
          <p className="font-medium">These reservations overlap. Contact the guest or platform, then cancel one of them.</p>
          <ul className="mt-1 list-disc pl-5">{conflicts.map((conflict) => <li key={conflict.id}>{conflict.detail}: {day(conflict.check_in)} to {day(conflict.check_out)}</li>)}</ul>
        </Notice></div>
      )}
      <div className="card relative overflow-x-auto">
        <div className="grid min-w-[44rem] grid-cols-7">
          {weekdays.map((name) => <div key={name} className="border-b border-line px-2 py-2 text-xs text-muted">{name}</div>)}
          {grid.map((date, index) => {
            const inMonth = date.slice(0, 7) === month.slice(0, 7);
            const staying = active.filter((booking) => booking.check_in <= date && date < booking.check_out);
            return (
              <div key={date} className={`min-h-24 border-b border-line pt-1 ${index % 7 ? "border-l" : ""} ${inMonth ? "" : "bg-canvas"}`}>
                <p className={`px-2 text-xs ${date === today() ? "font-bold text-brand" : "text-muted"}`}>{Number(date.slice(8))}{date === today() && " Today"}</p>
                {staying.map((booking) => {
                  const starts = booking.check_in === date;
                  const showsName = starts || index % 7 === 0;
                  const ends = addDays(date, 1) === booking.check_out;
                  return (
                    <button
                      key={booking.id}
                      type="button"
                      tabIndex={showsName ? 0 : -1}
                      aria-label={`${titleOf(booking)}, ${day(booking.check_in)} to ${day(booking.check_out)}`}
                      onClick={() => setOpen(booking)}
                      className={`mt-1 block h-7 truncate px-2 text-left text-xs font-medium ${starts ? "ml-1 rounded-l-md" : ""} ${ends ? "mr-1 rounded-r-md" : ""} ${booking.status === "blocked" ? "bg-line text-ink" : "bg-brand text-white"}`}
                      style={{ width: `calc(100% - ${(starts ? 4 : 0) + (ends ? 4 : 0)}px)` }}
                    >
                      {showsName ? titleOf(booking) : ""}
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>
        {!bookings && !error && <Loading />}
      </div>
      {adding && <AddBooking onClose={() => setAdding(false)} onSaved={() => { setAdding(false); reload(); }} />}
      {open && <BookingDetails booking={open} onClose={() => setOpen(undefined)} onSaved={() => { setOpen(undefined); reload(); }} />}
    </>
  );
}

function useGuestField(): Field | undefined {
  const { data: guests } = useApi<Guest[]>("/guests");
  if (!guests) return undefined;
  return {
    name: "guest_id", label: "Guest", type: "select", nullable: true, wide: true,
    options: [{ value: "", label: "No guest linked" }, ...guests.map((guest) => ({ value: String(guest.id), label: guest.full_name }))],
  };
}

function AddBooking({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const { property } = useProperty();
  const guestField = useGuestField();
  const [dates, setDates] = useState({ check_in: "", check_out: "" });
  const ready = dates.check_in && dates.check_out > dates.check_in;
  const { data: quote } = useApi<Quote>(ready ? `/availability?property_id=${property.id}&check_in=${dates.check_in}&check_out=${dates.check_out}` : null);

  const fields: Field[] = guestField ? [
    guestField,
    { name: "guests_count", label: "Number of guests", type: "number", required: true, initial: 1 },
    { name: "total_amount", label: `Total (${property.currency})`, type: "money", nullable: true },
    typeField,
    { name: "source", label: "Source", type: "select", options: ["manual", "airbnb", "direct", "other"] },
    { name: "notes", label: "Notes", type: "textarea" },
  ] : [];

  async function save(payload: Values) {
    await api("/bookings", "POST", { ...payload, ...dates, guest_id: payload.guest_id ? Number(payload.guest_id) : null, property_id: property.id });
    onSaved();
  }

  return (
    <Dialog title="Add booking" onClose={onClose}>
      <div className="mb-4 grid gap-4 sm:grid-cols-2">
        {(["check_in", "check_out"] as const).map((name) => (
          <label key={name} className="text-sm font-medium">{name === "check_in" ? "Check-in" : "Checkout"}
            <input type="date" className="control mt-1" value={dates[name]} onChange={(event) => setDates({ ...dates, [name]: event.target.value })} />
          </label>
        ))}
      </div>
      {quote && (
        <div className="mb-4">
          {quote.available
            ? <Notice tone="positive">Free. {quote.nights} nights at your approved prices come to {money(quote.total, quote.currency)}, including cleaning.</Notice>
            : <Notice tone="caution">Check before saving: {quote.reasons.join(", ")}.</Notice>}
          {!quote.calendars_current && <p className="mt-2 text-sm text-muted">A connected calendar has not synced recently, so newer reservations may be missing.</p>}
        </div>
      )}
      {guestField ? <RecordForm fields={fields} submit="Add booking" onSubmit={save} /> : <Loading />}
    </Dialog>
  );
}

function BookingDetails({ booking, onClose, onSaved }: { booking: Booking; onClose: () => void; onSaved: () => void }) {
  const { property } = useProperty();
  const guestField = useGuestField();
  const { busy, error, run } = useAction();
  const [mode, setMode] = useState<"view" | "edit" | "refund">("view");
  const synced = booking.calendar_feed_id !== null;
  const act = async (path: string) => { if (await run(() => api(`/bookings/${booking.id}/${path}`, "POST"))) onSaved(); };

  const fields: Field[] = guestField ? [
    ...(synced ? [] : [{ name: "check_in", label: "Check-in", type: "date", required: true }, { name: "check_out", label: "Checkout", type: "date", required: true }] as Field[]),
    guestField,
    { name: "guests_count", label: "Number of guests", type: "number", required: true },
    typeField,
    { name: "total_amount", label: `Total (${property.currency})`, type: "money", nullable: true },
    { name: "notes", label: "Notes", type: "textarea" },
  ] : [];

  return (
    <Dialog title={titleOf(booking)} onClose={onClose}>
      {mode === "edit" && (guestField ? (
        <RecordForm fields={fields} values={booking} submit="Save changes" onSubmit={async (payload) => {
          await api(`/bookings/${booking.id}`, "PATCH", { ...payload, guest_id: payload.guest_id ? Number(payload.guest_id) : null });
          onSaved();
        }} />
      ) : <Loading />)}
      {mode === "refund" && (
        <>
          <p className="mb-4 text-sm text-muted">This adds a request to Approvals. The application records your decision and never moves money.</p>
          <RecordForm
            fields={[{ name: "amount", label: `Amount (${property.currency})`, type: "money", required: true }, { name: "reason", label: "Reason", type: "textarea", required: true }]}
            submit="Request refund approval"
            onSubmit={async (payload) => { await api("/refund-requests", "POST", { ...payload, booking_id: booking.id }); onSaved(); }}
          />
        </>
      )}
      {mode === "view" && (
        <div className="space-y-4">
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <div><dt className="text-muted">Dates</dt><dd>{day(booking.check_in)} to {day(booking.check_out)}, {nightsBetween(booking.check_in, booking.check_out)} nights</dd></div>
            <div><dt className="text-muted">Status</dt><dd><Badge value={booking.checked_out_at ? "checked_out" : booking.checked_in_at ? "checked_in" : booking.status} /></dd></div>
            <div><dt className="text-muted">Guests</dt><dd>{booking.guests_count}</dd></div>
            <div><dt className="text-muted">Total</dt><dd>{money(booking.total_amount, property.currency)}</dd></div>
            <div><dt className="text-muted">Source</dt><dd>{label(booking.source)}{synced && ", synced calendar"}</dd></div>
            {booking.notes && <div className="col-span-2"><dt className="text-muted">Notes</dt><dd className="break-words whitespace-pre-wrap">{booking.notes}</dd></div>}
          </dl>
          {synced && <p className="text-sm text-muted">Change the dates or cancel on {label(booking.source)}. The next sync updates this calendar.</p>}
          {error && <Notice>{error}</Notice>}
          <div className="flex flex-wrap gap-2">
            {booking.status === "confirmed" && !booking.checked_in_at && <Button variant="primary" disabled={busy} onClick={() => void act("check-in")}>Check in</Button>}
            {booking.checked_in_at && !booking.checked_out_at && <Button variant="primary" disabled={busy} onClick={() => void act("check-out")}>Check out</Button>}
            <Button onClick={() => setMode("edit")}>Edit</Button>
            {booking.status === "confirmed" && <Button onClick={() => setMode("refund")}>Request refund</Button>}
            {!synced && <ConfirmButton question="Free these dates?" disabled={busy} onConfirm={() => void act("cancel")}>{booking.status === "blocked" ? "Remove block" : "Cancel booking"}</ConfirmButton>}
          </div>
        </div>
      )}
    </Dialog>
  );
}
