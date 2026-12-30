"use client";

import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { messageOf } from "@/lib/api";
import { label } from "@/lib/format";

const variants = {
  primary: "bg-brand text-white hover:bg-brand-dark",
  secondary: "border border-line bg-surface text-ink hover:bg-canvas",
  danger: "border border-danger/40 bg-surface text-danger hover:bg-danger-soft",
  quiet: "text-brand hover:bg-brand-soft",
};

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof variants };

export function Button({ variant = "secondary", className = "", type = "button", ...rest }: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-medium transition-colors disabled:opacity-50 ${variants[variant]} ${className}`}
      {...rest}
    />
  );
}

/** Runs an action, blocks repeat clicks and shows any error. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setError(undefined);
    try {
      await action();
      return true;
    } catch (failure) {
      setError(messageOf(failure));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run };
}

/** Asks for a second click before doing something that is hard to undo. */
export function ConfirmButton({ children, question, onConfirm, disabled }: { children: ReactNode; question: string; onConfirm: () => void; disabled?: boolean }) {
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return <Button variant="danger" disabled={disabled} onClick={() => setAsking(true)}>{children}</Button>;
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-2 text-sm">
      {question}
      <Button variant="danger" disabled={disabled} onClick={() => { setAsking(false); onConfirm(); }}>{children}</Button>
      <Button onClick={() => setAsking(false)}>Keep</Button>
    </span>
  );
}

export function Notice({ tone = "danger", children }: { tone?: "danger" | "caution" | "positive"; children: ReactNode }) {
  const tones = {
    danger: "bg-danger-soft text-danger",
    caution: "bg-caution-soft text-caution",
    positive: "bg-positive-soft text-positive",
  };
  return <div role={tone === "danger" ? "alert" : "status"} className={`rounded-md px-3 py-2 text-sm ${tones[tone]}`}>{children}</div>;
}

const statusTones: Record<string, string> = {
  confirmed: "positive", done: "positive", resolved: "positive", approved: "positive", sent: "positive",
  pending: "caution", draft: "caution", urgent: "danger", high: "caution", failed: "danger", unanswered: "danger", open: "caution",
};

export function Badge({ value }: { value: string }) {
  const tone = statusTones[value];
  const color = tone === "positive" ? "bg-positive-soft text-positive" : tone === "caution" ? "bg-caution-soft text-caution"
    : tone === "danger" ? "bg-danger-soft text-danger" : "bg-canvas text-muted";
  return <span className={`inline-block whitespace-nowrap rounded px-2 py-0.5 text-xs font-medium ${color}`}>{label(value)}</span>;
}

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </header>
  );
}

export function Card({ title, action, children, className = "" }: { title?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card min-w-0 ${className}`}>
      {title && (
        <div className="flex items-center justify-between gap-3 px-4 pt-4">
          <h2 className="font-semibold">{title}</h2>
          {action}
        </div>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Stat({ name, value, detail }: { name: string; value: string; detail?: string }) {
  return (
    <div className="card p-4">
      <p className="text-sm text-muted">{name}</p>
      <p className="mt-1 text-2xl font-semibold tracking-tight">{value}</p>
      {detail && <p className="mt-1 text-sm text-muted">{detail}</p>}
    </div>
  );
}

export function Loading() {
  return <p className="p-4 text-sm text-muted" role="status">Loading…</p>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="px-4 py-8 text-center text-sm text-muted">{children}</p>;
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const element = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = element.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={element}
      aria-label={title}
      onCancel={(event) => { event.preventDefault(); onClose(); }}
      className="m-auto max-h-[90vh] w-[min(36rem,calc(100vw-2rem))] overflow-y-auto rounded-lg bg-surface p-0 shadow-xl"
    >
      <div className="flex items-center justify-between border-b border-line px-5 py-4">
        <h2 className="text-lg font-semibold">{title}</h2>
        <Button variant="quiet" onClick={onClose}>Close</Button>
      </div>
      <div className="p-5">{children}</div>
    </dialog>
  );
}

export function Labeled({ name, hint, children }: { name: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block font-medium">{name}</span>
      {children}
      {hint && <span className="mt-1 block text-muted">{hint}</span>}
    </label>
  );
}
