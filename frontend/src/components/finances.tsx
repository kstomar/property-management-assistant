"use client";

import { useState } from "react";
import { useApi } from "@/lib/api";
import { addMonths, compactMoney, day, label, money, today } from "@/lib/format";
import { ColumnChart } from "./charts";
import { useProperty } from "./property-context";
import { RecordTable } from "./record-table";
import { Card, Loading, Notice, PageHeader, Stat } from "./ui";

type Report = {
  income: string; expenses: string; profit: string;
  categories: { kind: string; category: string; amount: string }[];
  months: { month: string; income: string; expenses: string }[];
};

export type Period = { start: string; end: string };

export function usePeriod(initial = 6) {
  const [months, setMonths] = useState(initial);
  const end = addMonths(today(), 1);
  const control = (
    <label className="flex items-center gap-2 text-sm">Period
      <select className="control !w-auto" value={months} onChange={(event) => setMonths(Number(event.target.value))}>
        <option value={3}>Last 3 months</option><option value={6}>Last 6 months</option><option value={12}>Last 12 months</option>
      </select>
    </label>
  );
  return { start: addMonths(end, -months), end, control };
}

/** The Revenue page lists income, and the Expenses page lists expenses. Both share one report. */
export function Finances({ kind }: { kind: "income" | "expense" }) {
  const { property } = useProperty();
  const { start, end, control } = usePeriod();
  const { data, error, reload } = useApi<Report>(`/reports/finances?property_id=${property.id}&start=${start}&end=${end}`);
  const income = kind === "income";
  const labels = data?.months.map((item) => day(`${item.month}-01`, { month: "short", year: "2-digit" })) ?? [];
  const categories = income ? ["booking", "extra", "other"] : ["cleaning", "utilities", "supplies", "maintenance", "platform fees", "refund", "tax", "insurance", "other"];

  return (
    <>
      <PageHeader title={income ? "Revenue" : "Expenses"}>{control}</PageHeader>
      {error && <Notice>{error}</Notice>}
      {!data ? !error && <Loading /> : (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-3">
            <Stat name="Income" value={money(data.income, property.currency)} />
            <Stat name="Expenses" value={money(data.expenses, property.currency)} />
            <Stat name="Profit" value={money(data.profit, property.currency)} />
          </div>
          <div className="grid gap-6 lg:grid-cols-[1fr_18rem]">
            <Card>
              <ColumnChart
                title={income ? "Income and expenses by month" : "Expenses by month"}
                labels={labels}
                format={(value) => compactMoney(value, property.currency)}
                series={[
                  ...(income ? [{ name: "Income", color: "var(--color-series-1)", values: data.months.map((item) => Number(item.income)) }] : []),
                  { name: "Expenses", color: "var(--color-series-2)", values: data.months.map((item) => Number(item.expenses)) },
                ]}
              />
            </Card>
            <Card title="By category">
              <ul className="space-y-2 text-sm">
                {data.categories.filter((item) => item.kind === kind).map((item) => (
                  <li key={item.category} className="flex justify-between gap-3"><span>{label(item.category)}</span><span>{money(item.amount, property.currency)}</span></li>
                ))}
              </ul>
            </Card>
          </div>
          <RecordTable
            path="finances" noun={income ? "income entry" : "expense"} onChange={reload}
            fixed={{ kind }}
            filter={(row) => row.kind === kind && String(row.occurred_on) >= start && String(row.occurred_on) < end}
            empty={income ? "Bookings with a total appear here." : "No expenses in this period."}
            canEdit={(row) => !row.booking_id}
            fields={[
              { name: "category", label: "Category", type: "select", options: income ? categories.filter((item) => item !== "booking") : categories, required: true, initial: income ? "extra" : "cleaning" },
              { name: "amount", label: `Amount (${property.currency})`, type: "money", required: true },
              { name: "occurred_on", label: "Date", type: "date", required: true, initial: today() },
              { name: "description", label: "Description", type: "textarea" },
            ]}
            columns={[
              { label: "Date", render: (row) => <span className="whitespace-nowrap">{day(String(row.occurred_on))}</span> },
              { label: "Category", render: (row) => label(String(row.category)) },
              { label: "Description", render: (row) => String(row.description) },
              { label: "Amount", numeric: true, render: (row) => money(String(row.amount), property.currency) },
            ]}
          />
        </div>
      )}
    </>
  );
}
