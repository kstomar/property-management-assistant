"use client";

import { ColumnChart } from "@/components/charts";
import { usePeriod } from "@/components/finances";
import { useProperty } from "@/components/property-context";
import { Card, Loading, Notice, PageHeader, Stat } from "@/components/ui";
import { useApi } from "@/lib/api";
import { day, money } from "@/lib/format";

type Occupancy = { start: string; booked_nights: number; blocked_nights: number; available_nights: number; occupancy_percent: number; average_nightly_revenue: string | null; revenue_per_available_night: string | null; nights_without_amount: number };

export default function AnalyticsPage() {
  const { property } = useProperty();
  const { start, end, control } = usePeriod();
  const { data, error } = useApi<Occupancy & { months: Occupancy[] }>(`/reports/occupancy?property_id=${property.id}&start=${start}&end=${end}`);
  return (
    <>
      <PageHeader title="Occupancy">{control}</PageHeader>
      {error && <Notice>{error}</Notice>}
      {!data ? !error && <Loading /> : (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat name="Occupancy" value={`${data.occupancy_percent}%`} detail={`${data.booked_nights} of ${data.available_nights} nights`} />
            <Stat name="Revenue per booked night" value={money(data.average_nightly_revenue, property.currency)} />
            <Stat name="Revenue per available night" value={money(data.revenue_per_available_night, property.currency)} />
            <Stat name="Blocked nights" value={String(data.blocked_nights)} detail="Not counted as available" />
          </div>
          {data.nights_without_amount > 0 && <Notice tone="caution">{data.nights_without_amount} booked nights have no total, so revenue figures leave them out. Add the totals in the booking calendar.</Notice>}
          <Card>
            <ColumnChart title="Occupancy by month" maximum={100} labels={data.months.map((item) => day(item.start, { month: "short", year: "2-digit" }))} format={(value) => `${value}%`} series={[{ name: "Occupancy", color: "var(--color-series-1)", values: data.months.map((item) => item.occupancy_percent) }]} />
          </Card>
        </div>
      )}
    </>
  );
}
