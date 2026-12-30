"use client";

import { createContext, useContext } from "react";

export type Property = {
  id: number;
  name: string;
  address: string;
  city: string;
  currency: string;
  base_nightly_price: string;
  emergency_contacts: { name: string; phone: string }[];
  secrets_set: Record<string, boolean>;
  calendar_export_url: string;
  google_calendar_error: string | null;
  [field: string]: unknown;
};

type PropertyContextValue = { property: Property; reload: () => void; select: (id: number) => void };

export const PropertyContext = createContext<PropertyContextValue | null>(null);

export function useProperty(): PropertyContextValue {
  const value = useContext(PropertyContext);
  if (!value) throw new Error("useProperty must be used inside the dashboard");
  return value;
}
