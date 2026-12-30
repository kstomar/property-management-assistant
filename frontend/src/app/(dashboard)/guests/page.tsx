"use client";

import { useState } from "react";
import { RecordForm, type Field, type Values } from "@/components/record-form";
import { Button, ConfirmButton, Dialog, Empty, Loading, Notice, PageHeader, useAction } from "@/components/ui";
import { api, useApi } from "@/lib/api";

type Guest = Values & { id: number; full_name: string; email: string | null; phone: string | null; notes: string; has_identity_document: boolean };

const fields: Field[] = [
  { name: "full_name", label: "Full name", required: true, wide: true },
  { name: "email", label: "Email", type: "email", nullable: true },
  { name: "phone", label: "Phone", nullable: true, hint: "Include the country code" },
  { name: "notes", label: "Notes", type: "textarea" },
];

export default function GuestsPage() {
  const { data: guests, error, reload } = useApi<Guest[]>("/guests");
  const [editing, setEditing] = useState<Guest | "new">();
  const [identity, setIdentity] = useState<Guest>();
  const [search, setSearch] = useState("");
  const action = useAction();
  const term = search.toLowerCase();
  const shown = guests?.filter((guest) => [guest.full_name, guest.email, guest.phone].some((value) => value?.toLowerCase().includes(term)));

  async function save(payload: Values) {
    await (editing === "new" ? api("/guests", "POST", payload) : api(`/guests/${editing!.id}`, "PUT", payload));
    setEditing(undefined);
    reload();
  }

  return (
    <>
      <PageHeader title="Guests">
        <input className="control !w-56" type="search" aria-label="Search guests" placeholder="Search guests" value={search} onChange={(event) => setSearch(event.target.value)} />
        <Button variant="primary" onClick={() => setEditing("new")}>Add guest</Button>
      </PageHeader>
      {(error || action.error) && <Notice>{error ?? action.error}</Notice>}
      <div className="card relative overflow-x-auto">
        {!shown ? !error && <Loading /> : shown.length === 0 ? <Empty>{search ? "No guest matches your search." : "Guests you add appear here."}</Empty> : (
          <table className="table w-full">
            <thead><tr><th>Name</th><th>Contact</th><th>Notes</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>
              {shown.map((guest) => (
                <tr key={guest.id}>
                  <td className="font-medium">{guest.full_name}</td>
                  <td>{guest.email && <p>{guest.email}</p>}{guest.phone && <p>+{guest.phone}</p>}{!guest.email && !guest.phone && <span className="text-muted">None</span>}</td>
                  <td className="max-w-xs text-muted">{guest.notes}</td>
                  <td><div className="flex flex-wrap justify-end gap-2">
                    <Button onClick={() => setIdentity(guest)}>{guest.has_identity_document ? "Identity saved" : "Add identity"}</Button>
                    <Button onClick={() => setEditing(guest)}>Edit</Button>
                    <ConfirmButton question="Delete this guest?" disabled={action.busy} onConfirm={async () => { if (await action.run(() => api(`/guests/${guest.id}`, "DELETE"))) reload(); }}>Delete</ConfirmButton>
                  </div></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {editing && (
        <Dialog title={editing === "new" ? "Add guest" : "Edit guest"} onClose={() => setEditing(undefined)}>
          <RecordForm fields={fields} values={editing === "new" ? undefined : editing} submit={editing === "new" ? "Add guest" : "Save changes"} onSubmit={save} />
        </Dialog>
      )}
      {identity && <Identity guest={identity} onClose={() => { setIdentity(undefined); reload(); }} />}
    </>
  );
}

function Identity({ guest, onClose }: { guest: Guest; onClose: () => void }) {
  const [revealed, setRevealed] = useState<string | null>();
  const action = useAction();
  const reveal = () => action.run(async () => {
    const result = await api<{ identity_document: string | null }>(`/guests/${guest.id}/identity/reveal`, "POST");
    setRevealed(result.identity_document);
  });
  return (
    <Dialog title={`Identity document for ${guest.full_name}`} onClose={onClose}>
      <p className="mb-4 text-sm text-muted">Stored encrypted. Each time you view it, the audit log records it. Keep it only as long as the law requires.</p>
      {guest.has_identity_document && (revealed === undefined
        ? <Button disabled={action.busy} onClick={() => void reveal()}>Show saved number</Button>
        : <p className="rounded-md bg-canvas p-3 font-mono text-sm">{revealed ?? "Nothing is saved"}</p>)}
      {action.error && <Notice>{action.error}</Notice>}
      <div className="mt-4">
        <RecordForm columns={1} fields={[{ name: "identity_document", label: "New document type and number", hint: "Save an empty field to delete the stored number" }]} submit="Save" onSubmit={async (payload) => { await api(`/guests/${guest.id}/identity`, "PUT", payload); onClose(); }} />
      </div>
    </Dialog>
  );
}
