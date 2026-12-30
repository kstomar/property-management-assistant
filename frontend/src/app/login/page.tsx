"use client";

import { useState, type FormEvent } from "react";
import { Button, Labeled, Notice, useAction } from "@/components/ui";
import { api } from "@/lib/api";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, run } = useAction();

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      await api("/auth/login", "POST", { email, password });
      window.location.assign("/");
    });
  }

  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4 p-6">
        <h1 className="text-xl font-semibold">Sign in to your properties</h1>
        <Labeled name="Email">
          <input className="control" type="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} />
        </Labeled>
        <Labeled name="Password">
          <input className="control" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} />
        </Labeled>
        {error && <Notice>{error}</Notice>}
        <Button type="submit" variant="primary" disabled={busy} className="w-full">{busy ? "Signing in…" : "Sign in"}</Button>
      </form>
    </main>
  );
}
