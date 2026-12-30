"use client";

import Link from "next/link";
import { useProperty } from "@/components/property-context";
import { Badge, Card, Empty, Loading, Notice, PageHeader, Stat } from "@/components/ui";
import { useApi } from "@/lib/api";
import { day, label, money, nightsBetween } from "@/lib/format";

type Overview = {
  today: string;
  stays: { id: number; guest: string; check_in: string; check_out: string; source: string; guests_count: number; checked_in: boolean }[];
  attention: Record<string, number>;
  occupancy_next_30_days: number;
  month: { income: string; expenses: string; profit: string };
  connections: Record<string, boolean>;
};

const attention: [key: string, href: string, one: string, many: string][] = [
  ["urgent_maintenance", "/maintenance", "urgent problem reported", "urgent problems reported"],
  ["failed_messages", "/conversations", "message not delivered", "messages not delivered"],
  ["unanswered", "/conversations", "guest message without a reply", "guest messages without a reply"],
  ["conflicts", "/calendar", "calendar conflict to resolve", "calendar conflicts to resolve"],
  ["calendar_errors", "/settings", "calendar failed to sync", "calendars failed to sync"],
  ["google_calendar_errors", "/settings", "Google Calendar problem", "Google Calendar problems"],
  ["approvals", "/approvals", "request waiting for approval", "requests waiting for approval"],
  ["drafts", "/conversations", "draft message to check", "draft messages to check"],
  ["housekeeping_today", "/housekeeping", "housekeeping task due", "housekeeping tasks due"],
  ["maintenance", "/maintenance", "open maintenance request", "open maintenance requests"],
  ["low_stock", "/inventory", "item to reorder", "items to reorder"],
];

export default function OverviewPage() {
  const { property } = useProperty();
  const { data, error } = useApi<Overview>(`/overview?property_id=${property.id}`);
  if (error) return <Notice>{error}</Notice>;
  if (!data) return <Loading />;
  const waiting = attention.filter(([key]) => data.attention[key] > 0);

  return (
    <>
      <PageHeader title={property.name}><span className="text-sm text-muted">{day(data.today, { weekday: "long", day: "numeric", month: "long" })}</span></PageHeader>
      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <Card title="Current and upcoming stays" action={<Link className="text-sm text-brand underline" href="/calendar">Open calendar</Link>}>
          {data.stays.length === 0 ? <Empty>No stays are booked yet.</Empty> : (
            <ul className="divide-y divide-line">
              {data.stays.map((stay) => (
                <li key={stay.id} className="flex flex-wrap items-center justify-between gap-2 py-3 first:pt-0 last:pb-0">
                  <div>
                    <p className="font-medium">{stay.guest}</p>
                    <p className="text-sm text-muted">
                      {day(stay.check_in, { day: "numeric", month: "short" })} to {day(stay.check_out)}, {nightsBetween(stay.check_in, stay.check_out)} nights, {stay.guests_count} {stay.guests_count === 1 ? "guest" : "guests"}, {label(stay.source)}
                    </p>
                  </div>
                  {stay.checked_in ? <Badge value="checked_in" /> : stay.check_in === data.today ? <Badge value="arriving_today" /> : null}
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Needs your attention">
          {waiting.length === 0 ? <p className="text-sm text-muted">Nothing is waiting for you.</p> : (
            <ul className="space-y-2">
              {waiting.map(([key, href, one, many]) => (
                <li key={key}><Link href={href} className="flex items-baseline gap-2 rounded-md px-2 py-1 text-sm hover:bg-canvas"><span className="w-6 text-right text-lg font-semibold">{data.attention[key]}</span>{data.attention[key] === 1 ? one : many}</Link></li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat name="Occupancy, next 30 days" value={`${data.occupancy_next_30_days}%`} />
        <Stat name="Income this month" value={money(data.month.income, property.currency)} />
        <Stat name="Expenses this month" value={money(data.month.expenses, property.currency)} />
        <Stat name="Profit this month" value={money(data.month.profit, property.currency)} />
      </div>
      <Card title="Connections" className="mt-6">
        <ul className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(data.connections).map(([name, connected]) => (
            <li key={name} className="flex items-center justify-between gap-3 rounded-md bg-canvas px-3 py-2">
              {name === "whatsapp" ? "WhatsApp" : name === "google_calendar" ? "Google Calendar" : label(name)}
              <span className={connected ? "text-positive" : "text-muted"}>{name === "background_worker" ? (connected ? "Running" : "Stopped") : connected ? "Connected" : "Not set up"}</span>
            </li>
          ))}
        </ul>
        {!data.connections.language_model && <p className="mt-3 text-sm text-muted">Without a language model, the assistant answers from built-in templates.</p>}
      </Card>
    </>
  );
}
