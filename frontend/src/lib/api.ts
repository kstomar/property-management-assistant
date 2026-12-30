"use client";

import { useCallback, useEffect, useState } from "react";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

type ValidationIssue = { loc?: (string | number)[]; msg: string };

export function errorText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return (detail as ValidationIssue[])
      .map((issue) => {
        const field = issue.loc?.filter((part) => part !== "body").join(" ").replaceAll("_", " ");
        const message = issue.msg.replace(/^Value error, /, "");
        return field ? `${field}: ${message}` : message;
      })
      .join(". ");
  }
  return "Something went wrong. Try again.";
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: { "Content-Type": "application/json", "X-Requested-With": "dashboard" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("The server could not be reached. Check your connection.", 0);
  }
  if (response.status === 401 && path !== "/auth/login") window.location.assign("/login");
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(errorText(data?.detail), response.status);
  return data as T;
}

export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}

/** Load data for a path. Pass null to wait. A slow earlier answer never replaces a newer one. */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: string }>({ path: null });
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((value) => value + 1), []);

  useEffect(() => {
    if (!path) return;
    let current = true;
    api<T>(path).then(
      (data) => current && setState({ path, data }),
      (error) => current && setState((previous) => ({ path, data: previous.path === path ? previous.data : undefined, error: messageOf(error) })),
    );
    return () => {
      current = false;
    };
  }, [path, version]);

  const fresh = state.path === path;
  return { data: fresh ? state.data : undefined, error: fresh ? state.error : undefined, reload };
}
