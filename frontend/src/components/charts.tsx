"use client";

import { useState } from "react";
import { axisTicks } from "@/lib/format";

export type Series = { name: string; color: string; values: number[] };

const HEIGHT = 220;
const PLOT = { top: 16, bottom: 26, left: 56 };
const BAND = 72;

function column(x: number, y: number, width: number, height: number): string {
  const radius = Math.min(4, height, width / 2);
  return `M${x},${y + height}V${y + radius}Q${x},${y} ${x + radius},${y}H${x + width - radius}Q${x + width},${y} ${x + width},${y + radius}V${y + height}Z`;
}

/** Columns by month, with a tooltip on hover or focus and a table of the same numbers. */
export function ColumnChart({ title, labels, series, format, maximum }: { title: string; labels: string[]; series: Series[]; format: (value: number) => string; maximum?: number }) {
  const [active, setActive] = useState<number>();
  const ticks = axisTicks(maximum ?? Math.max(...series.flatMap((item) => item.values), 0));
  const top = ticks[ticks.length - 1];
  const inner = HEIGHT - PLOT.top - PLOT.bottom;
  const y = (value: number) => PLOT.top + inner * (1 - value / top);
  const width = PLOT.left + labels.length * BAND;
  const bar = series.length === 1 ? 24 : 18;
  const group = series.length * bar + (series.length - 1) * 2;

  return (
    <figure>
      <figcaption className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold">{title}</span>
        {series.length > 1 && (
          <span className="flex gap-4 text-sm text-muted">
            {series.map((item) => (
              <span key={item.name} className="flex items-center gap-1.5">
                <span aria-hidden className="size-2.5 rounded-sm" style={{ background: item.color }} />{item.name}
              </span>
            ))}
          </span>
        )}
      </figcaption>
      <div className="overflow-x-auto">
        <div className="relative" style={{ width }}>
          <svg width={width} height={HEIGHT} role="group" aria-label={title}>
            {ticks.map((tick) => (
              <g key={tick}>
                <line x1={PLOT.left} x2={width} y1={y(tick)} y2={y(tick)} stroke="var(--color-line)" />
                <text x={PLOT.left - 8} y={y(tick) + 4} textAnchor="end" fontSize="12" fill="var(--color-muted)">{format(tick)}</text>
              </g>
            ))}
            {labels.map((name, index) => {
              const left = PLOT.left + index * BAND;
              return (
                <g
                  key={name}
                  tabIndex={0}
                  role="img"
                  aria-label={`${name}: ${series.map((item) => `${item.name} ${format(item.values[index])}`).join(", ")}`}
                  onMouseEnter={() => setActive(index)}
                  onMouseLeave={() => setActive(undefined)}
                  onFocus={() => setActive(index)}
                  onBlur={() => setActive(undefined)}
                >
                  <rect x={left} y={PLOT.top} width={BAND} height={inner} fill={active === index ? "var(--color-canvas)" : "transparent"} />
                  {series.map((item, position) => item.values[index] > 0 && (
                    <path key={item.name} d={column(left + (BAND - group) / 2 + position * (bar + 2), y(item.values[index]), bar, y(0) - y(item.values[index]))} fill={item.color} />
                  ))}
                  <text x={left + BAND / 2} y={HEIGHT - 8} textAnchor="middle" fontSize="12" fill="var(--color-muted)">{name}</text>
                </g>
              );
            })}
          </svg>
          {active !== undefined && (
            <div
              className="pointer-events-none absolute top-0 z-10 whitespace-nowrap rounded-md border border-line bg-surface px-3 py-2 text-sm shadow-md"
              style={active < labels.length / 2 ? { left: PLOT.left + (active + 1) * BAND } : { right: width - PLOT.left - active * BAND }}
            >
              <p className="font-medium">{labels[active]}</p>
              {series.map((item) => (
                <p key={item.name} className="flex items-center gap-1.5 text-muted">
                  <span aria-hidden className="size-2.5 rounded-sm" style={{ background: item.color }} />
                  {item.name} <span className="text-ink">{format(item.values[active])}</span>
                </p>
              ))}
            </div>
          )}
        </div>
      </div>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer text-muted">Show as table</summary>
        <table className="table mt-2">
          <thead><tr><th>Month</th>{series.map((item) => <th key={item.name}>{item.name}</th>)}</tr></thead>
          <tbody>
            {labels.map((name, index) => (
              <tr key={name}><td>{name}</td>{series.map((item) => <td key={item.name}>{format(item.values[index])}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
