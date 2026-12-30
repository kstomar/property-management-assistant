"use client";

import { useState, type ReactNode } from "react";
import { api, useApi } from "@/lib/api";
import { useProperty } from "./property-context";
import { RecordForm, type Field, type Values } from "./record-form";
import { Button, ConfirmButton, Dialog, Empty, Loading, Notice, useAction } from "./ui";

export type Row = Values & { id: number };
export type Column = { label: string; render: (row: Row) => ReactNode; numeric?: boolean };

type Props = {
  path: string;
  noun: string;
  fields: Field[];
  columns: Column[];
  empty: string;
  filter?: (row: Row) => boolean;
  /** Reverse the server's order, which is newest first for dated records. */
  oldestFirst?: boolean;
  /** Values added to every new record. */
  fixed?: Values;
  canEdit?: (row: Row) => boolean;
  editable?: boolean;
  actions?: (row: Row, tools: { busy: boolean; run: (action: () => Promise<unknown>) => void }) => ReactNode;
  onChange?: () => void;
};

/** A list with add, edit and delete for one kind of record. */
export function RecordTable({ path, noun, fields, columns, empty, filter, oldestFirst, fixed, canEdit = () => true, editable = true, actions, onChange }: Props) {
  const { property } = useProperty();
  const { data, error, reload } = useApi<Row[]>(`/${path}?property_id=${property.id}`);
  const [editing, setEditing] = useState<Row | "new">();
  const action = useAction();
  const matching = data?.filter(filter ?? (() => true));
  const rows = oldestFirst ? matching?.reverse() : matching;

  function refresh() {
    reload();
    onChange?.();
  }
  async function perform(work: () => Promise<unknown>) {
    if (await action.run(work)) refresh();
  }
  async function save(payload: Values) {
    if (editing === "new") await api(`/${path}`, "POST", { ...payload, ...fixed, property_id: property.id });
    else await api(`/${path}/${editing!.id}`, "PATCH", payload);
    setEditing(undefined);
    refresh();
  }

  return (
    <div className="space-y-3">
      <div className="flex justify-end">
        <Button variant="primary" onClick={() => setEditing("new")}>Add {noun}</Button>
      </div>
      {(error || action.error) && <Notice>{error ?? action.error}</Notice>}
      <div className="card relative overflow-x-auto">
        {!rows ? !error && <Loading /> : rows.length === 0 ? <Empty>{empty}</Empty> : (
          <table className="table w-full">
            <thead>
              <tr>
                {columns.map((column) => <th key={column.label} className={column.numeric ? "!text-right" : ""}>{column.label}</th>)}
                <th><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  {columns.map((column) => <td key={column.label} className={column.numeric ? "text-right" : ""}>{column.render(row)}</td>)}
                  <td>
                    <div className="flex flex-wrap justify-end gap-2">
                      {actions?.(row, { busy: action.busy, run: (work) => void perform(work) })}
                      {canEdit(row) && editable && <Button onClick={() => setEditing(row)}>Edit</Button>}
                      {canEdit(row) && (
                        <ConfirmButton question={`Delete this ${noun}?`} disabled={action.busy} onConfirm={() => void perform(() => api(`/${path}/${row.id}`, "DELETE"))}>
                          Delete
                        </ConfirmButton>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {editing && (
        <Dialog title={editing === "new" ? `Add ${noun}` : `Edit ${noun}`} onClose={() => setEditing(undefined)}>
          <RecordForm fields={fields} values={editing === "new" ? undefined : editing} submit={editing === "new" ? `Add ${noun}` : "Save changes"} onSubmit={save} />
        </Dialog>
      )}
    </div>
  );
}
