"use client";

import { useState } from "react";
import { useProperty } from "@/components/property-context";
import { Button, Notice, PageHeader, useAction } from "@/components/ui";
import { api } from "@/lib/api";
import { label } from "@/lib/format";

type Turn = { author: "owner" | "assistant"; text: string; agent?: string };

const examples = ["How is occupancy this month?", "Suggest pricing adjustments", "Which supplies are running low?", "What housekeeping is coming up?", "List open maintenance requests", "Draft a response to the latest review"];

export default function AssistantPage() {
  const { property } = useProperty();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const { busy, error, run } = useAction();

  async function ask(question: string) {
    const body = question.trim();
    if (!body || busy) return;
    const history = turns.slice(-8).map((turn) => `${turn.author === "owner" ? "Owner" : "Assistant"}: ${turn.text}`);
    setText("");
    setTurns((current) => [...current, { author: "owner", text: body }]);
    const succeeded = await run(async () => {
      const answer = await api<{ agent: string; reply: string }>("/assistant", "POST", { property_id: property.id, body, history });
      setTurns((current) => [...current, { author: "assistant", text: answer.reply, agent: answer.agent }]);
    });
    if (!succeeded) setText(body);
  }

  return (
    <>
      <PageHeader title="Assistant">{turns.length > 0 && <Button onClick={() => setTurns([])}>Clear</Button>}</PageHeader>
      <div className="card p-4">
        {turns.length === 0 ? (
          <div className="py-6">
            <p className="mb-3">Ask about {property.name}. Bookings and price changes always wait for your approval.</p>
            <div className="flex flex-wrap gap-2">{examples.map((example) => <Button key={example} onClick={() => void ask(example)}>{example}</Button>)}</div>
          </div>
        ) : (
          <div className="space-y-4 pb-4" aria-live="polite">
            {turns.map((turn, index) => (
              <div key={index} className={`max-w-[85%] ${turn.author === "owner" ? "ml-auto" : ""}`}>
                <p className={`rounded-lg px-3 py-2 text-sm break-words whitespace-pre-wrap ${turn.author === "owner" ? "bg-brand-soft" : "bg-canvas"}`}>{turn.text}</p>
                {turn.agent && <p className="mt-1 text-xs text-muted">{label(turn.agent)} agent</p>}
              </div>
            ))}
            {busy && <p className="text-sm text-muted">Working…</p>}
          </div>
        )}
        {error && <div className="mb-3"><Notice>{error}</Notice></div>}
        <form className="flex gap-2" onSubmit={(event) => { event.preventDefault(); void ask(text); }}>
          <input className="control" aria-label="Your question" placeholder="Ask a question" value={text} onChange={(event) => setText(event.target.value)} />
          <Button type="submit" variant="primary" disabled={busy || !text.trim()}>Ask</Button>
        </form>
      </div>
    </>
  );
}
