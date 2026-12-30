"use client";

import { useState } from "react";
import { useProperty } from "@/components/property-context";
import { detailFields, essentialFields } from "@/components/property-fields";
import { RecordForm, type Values } from "@/components/record-form";
import { RecordTable } from "@/components/record-table";
import { Button, Card, ConfirmButton, Dialog, Empty, Loading, Notice, PageHeader, useAction } from "@/components/ui";
import { api, useApi } from "@/lib/api";
import { day, label, money, moment } from "@/lib/format";

const tabs = ["Details", "Access and Wi-Fi", "Rooms", "Approved prices", "Local tips", "Calendars", "Activity"] as const;

export default function SettingsPage() {
  const { property, reload, select } = useProperty();
  const [tab, setTab] = useState<(typeof tabs)[number]>("Details");
  const [adding, setAdding] = useState(false);
  return (
    <>
      <PageHeader title="Property settings"><Button onClick={() => setAdding(true)}>Add another property</Button></PageHeader>
      <div role="group" aria-label="Settings sections" className="mb-6 flex flex-wrap gap-1 border-b border-line pb-2">
        {tabs.map((name) => <Button key={name} variant={name === tab ? "primary" : "quiet"} aria-pressed={name === tab} onClick={() => setTab(name)}>{name}</Button>)}
      </div>
      {tab === "Details" && <Details />}
      {tab === "Access and Wi-Fi" && <Access />}
      {tab === "Rooms" && (
        <RecordTable path="rooms" noun="room" empty="Add the rooms guests can use."
          fields={[
            { name: "name", label: "Room name", required: true },
            { name: "room_type", label: "Type", type: "select", options: ["bedroom", "bathroom", "living_room", "kitchen", "outdoor", "other"] },
            { name: "beds", label: "Beds", hint: "For example 1 king bed" },
            { name: "sleeps", label: "Sleeps", type: "number", required: true, initial: 0 },
            { name: "description", label: "Description", type: "textarea" },
          ]}
          columns={[
            { label: "Room", render: (row) => <><p className="font-medium">{String(row.name)}</p><p className="text-muted">{String(row.description)}</p></> },
            { label: "Type", render: (row) => label(String(row.room_type)) },
            { label: "Beds", render: (row) => String(row.beds) },
            { label: "Sleeps", numeric: true, render: (row) => Number(row.sleeps) || "" },
          ]} />
      )}
      {tab === "Approved prices" && <Prices />}
      {tab === "Local tips" && (
        <RecordTable path="recommendations" noun="tip" empty="Add places you recommend. The assistant suggests only these."
          fields={[
            { name: "name", label: "Place", required: true },
            { name: "category", label: "Category", required: true, initial: "attraction" },
            { name: "distance", label: "Distance", hint: "For example 10 minutes on foot" },
            { name: "description", label: "Description", type: "textarea" },
          ]}
          columns={[
            { label: "Place", render: (row) => <><p className="font-medium">{String(row.name)}</p><p className="text-muted">{String(row.description)}</p></> },
            { label: "Category", render: (row) => label(String(row.category)) },
            { label: "Distance", render: (row) => String(row.distance) },
          ]} />
      )}
      {tab === "Calendars" && <Calendars />}
      {tab === "Activity" && <Activity />}
      {adding && (
        <Dialog title="Add another property" onClose={() => setAdding(false)}>
          <RecordForm fields={essentialFields} submit="Add property" onSubmit={async (payload) => {
            const created = await api<{ id: number }>("/properties", "POST", payload);
            select(created.id);
            reload();
          }} />
        </Dialog>
      )}
    </>
  );
}

function Details() {
  const { property, reload } = useProperty();
  const [saved, setSaved] = useState(false);
  const contacts = property.emergency_contacts.map((contact) => `${contact.name}: ${contact.phone}`);
  const fields = [...detailFields.slice(0, -3), { name: "contacts", label: "Emergency contacts", type: "lines" as const, hint: "One per line, for example Caretaker: +351 210 000 000" }, ...detailFields.slice(-3)];

  async function save({ contacts: lines, ...payload }: Values) {
    setSaved(false);
    const emergency_contacts = (lines as string[]).map((line) => {
      const split = line.lastIndexOf(":");
      if (split < 1 || !line.slice(split + 1).trim()) throw new Error("Write each emergency contact as Name: phone number");
      return { name: line.slice(0, split).trim(), phone: line.slice(split + 1).trim() };
    });
    await api(`/properties/${property.id}`, "PATCH", { ...payload, emergency_contacts });
    setSaved(true);
    reload();
  }

  return <Card>{property.google_calendar_error && <div className="mb-4"><Notice>{property.google_calendar_error}</Notice></div>}<RecordForm fields={fields} values={{ ...property, contacts }} submit="Save details" onSubmit={save} />{saved && <div className="mt-3"><Notice tone="positive">Details saved.</Notice></div>}</Card>;
}

const secretNames: Record<string, string> = { access_code: "Door code", access_instructions: "How to get in", wifi_password: "Wi-Fi password" };

function Access() {
  const { property, reload } = useProperty();
  const [values, setValues] = useState<Values>();
  const [saved, setSaved] = useState(false);
  const { busy, error, run } = useAction();
  const reveal = () => run(async () => setValues(await api<Values>(`/properties/${property.id}/secrets/reveal`, "POST")));

  return (
    <Card>
      <p className="mb-4 max-w-prose text-sm text-muted">Stored encrypted and never sent to the language model. A guest receives them only when you have verified them, their booking is confirmed and the stay is about to begin or under way.</p>
      {values ? (
        <RecordForm
          columns={1}
          values={{ ...values, wifi_network: property.wifi_network }}
          fields={[
            { name: "wifi_network", label: "Wi-Fi network name" }, { name: "wifi_password", label: secretNames.wifi_password },
            { name: "access_code", label: secretNames.access_code }, { name: "access_instructions", label: secretNames.access_instructions, type: "textarea" },
          ]}
          submit="Save access details"
          onSubmit={async ({ wifi_network, ...secrets }) => {
            await api(`/properties/${property.id}`, "PATCH", { wifi_network });
            await api(`/properties/${property.id}/secrets`, "PUT", secrets);
            setValues(undefined);
            setSaved(true);
            reload();
          }}
        />
      ) : (
        <>
          <ul className="mb-4 space-y-1 text-sm">{Object.entries(secretNames).map(([name, title]) => <li key={name}>{title}: <span className={property.secrets_set[name] ? "text-positive" : "text-muted"}>{property.secrets_set[name] ? "Saved" : "Not set"}</span></li>)}</ul>
          <Button disabled={busy} onClick={() => { setSaved(false); void reveal(); }}>Show and edit</Button>
        </>
      )}
      {error && <Notice>{error}</Notice>}
      {saved && <div className="mt-3"><Notice tone="positive">Access details saved.</Notice></div>}
    </Card>
  );
}

type Suggestion = { start_date: string; end_date: string; current_price: string; suggested_price: string; occupancy_percent: number; reason: string };

function Prices() {
  const { property } = useProperty();
  const { data: suggestions } = useApi<Suggestion[]>(`/price-suggestions?property_id=${property.id}`);
  const [version, setVersion] = useState(0);
  const { busy, error, run } = useAction();
  const apply = (item: Suggestion) => run(async () => {
    await api("/price-rules", "POST", { property_id: property.id, name: "Approved suggestion", start_date: item.start_date, end_date: item.end_date, nightly_price: item.suggested_price });
    setVersion((value) => value + 1);
  });
  return (
    <div className="space-y-6">
      <p className="text-sm text-muted">The standard price is {money(property.base_nightly_price, property.currency)} per night. A price below replaces it for those nights. When dates overlap, the newest price applies.</p>
      <RecordTable
        key={version} path="price-rules" noun="price" editable={false} empty="The standard price applies to every night."
        fields={[
          { name: "name", label: "Name", required: true, wide: true }, { name: "start_date", label: "First night", type: "date", required: true },
          { name: "end_date", label: "Last night", type: "date", required: true }, { name: "nightly_price", label: `Nightly price (${property.currency})`, type: "money", required: true },
        ]}
        columns={[
          { label: "Name", render: (row) => <span className="font-medium">{String(row.name)}</span> },
          { label: "Nights", render: (row) => `${day(String(row.start_date))} to ${day(String(row.end_date))}` },
          { label: "Nightly price", numeric: true, render: (row) => money(String(row.nightly_price), property.currency) },
        ]}
      />
      <Card title="Suggestions from your occupancy">
        {error && <Notice>{error}</Notice>}
        {!suggestions ? <Loading /> : suggestions.length === 0 ? <Empty>No changes to suggest right now.</Empty> : (
          <ul className="divide-y divide-line text-sm">
            {suggestions.map((item) => (
              <li key={item.start_date} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div><p className="font-medium">{day(item.start_date)} to {day(item.end_date)}: {money(item.current_price, property.currency)} to {money(item.suggested_price, property.currency)}</p><p className="text-muted">{item.reason} ({item.occupancy_percent}% booked)</p></div>
                <ConfirmButton question="Apply this price?" disabled={busy} onConfirm={() => void apply(item)}>Apply price</ConfirmButton>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

type Feed = { id: number; name: string; source: string; last_synced_at: string | null; last_error: string | null };

function Calendars() {
  const { property } = useProperty();
  const { data: feeds, error, reload } = useApi<Feed[]>(`/calendar-feeds?property_id=${property.id}`);
  const [adding, setAdding] = useState(false);
  const { busy, error: failure, run } = useAction();
  const act = async (action: () => Promise<unknown>) => { await run(action); reload(); };
  return (
    <div className="space-y-6">
      <Card title="Import bookings" action={<Button variant="primary" onClick={() => setAdding(true)}>Add calendar</Button>}>
        <p className="mb-3 max-w-prose text-sm text-muted">In Airbnb, open your listing’s availability settings, choose to connect another website, and copy the calendar link. Airbnb links contain dates but no guest names or prices.</p>
        {(error || failure) && <Notice>{error ?? failure}</Notice>}
        {!feeds ? <Loading /> : feeds.length === 0 ? <Empty>No calendars are connected. You can still add bookings by hand.</Empty> : (
          <ul className="divide-y divide-line text-sm">
            {feeds.map((feed) => (
              <li key={feed.id} className="space-y-2 py-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div><p className="font-medium">{feed.name}</p><p className={feed.last_error ? "text-danger" : "text-muted"}>{feed.last_error ?? (feed.last_synced_at ? `Synced ${moment(feed.last_synced_at)}` : "Not synced yet")}</p></div>
                  <div className="flex flex-wrap gap-2">
                    <Button disabled={busy} onClick={() => void act(() => api(`/calendar-feeds/${feed.id}/sync`, "POST"))}>Sync now</Button>
                    <ConfirmButton question="Disconnect? Imported bookings stay." disabled={busy} onConfirm={() => void act(() => api(`/calendar-feeds/${feed.id}`, "DELETE"))}>Disconnect</ConfirmButton>
                  </div>
                </div>
                <p className="text-muted">Give {feed.name} this link, which leaves out its own bookings:</p>
                <code className="block rounded bg-canvas p-2 text-xs break-all">{property.calendar_export_url}?exclude_feed={feed.id}</code>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Share your busy dates">
        <p className="mb-3 text-sm text-muted">Other calendars can read this link. It shows dates only. Anyone with the link can see them, so keep it private.</p>
        <code className="block rounded bg-canvas p-2 text-xs break-all">{property.calendar_export_url}</code>
      </Card>
      {adding && (
        <Dialog title="Add calendar" onClose={() => setAdding(false)}>
          <RecordForm columns={1} submit="Add and sync" fields={[
            { name: "name", label: "Name", required: true, initial: "Airbnb" },
            { name: "source", label: "Platform", type: "select", options: [{ value: "airbnb", label: "Airbnb" }, { value: "booking_com", label: "Booking.com" }, { value: "vrbo", label: "Vrbo" }, { value: "other", label: "Other" }] },
            { name: "url", label: "Calendar link", required: true, hint: "Starts with https://" },
          ]} onSubmit={async (payload) => { await api("/calendar-feeds", "POST", { ...payload, property_id: property.id }); setAdding(false); reload(); }} />
        </Dialog>
      )}
    </div>
  );
}

function Activity() {
  const { data, error } = useApi<{ id: number; created_at: string; actor: string; action: string; entity: string }[]>("/audit-log");
  if (error) return <Notice>{error}</Notice>;
  if (!data) return <Loading />;
  return (
    <div className="card relative overflow-x-auto">
      <table className="table w-full">
        <thead><tr><th>Time</th><th>By</th><th>Action</th><th>Record</th></tr></thead>
        <tbody>{data.map((row) => <tr key={row.id}><td className="whitespace-nowrap">{moment(row.created_at)}</td><td>{label(row.actor)}</td><td>{label(row.action.replaceAll(".", " "))}</td><td>{label(row.entity.replace(":", " "))}</td></tr>)}</tbody>
      </table>
    </div>
  );
}
