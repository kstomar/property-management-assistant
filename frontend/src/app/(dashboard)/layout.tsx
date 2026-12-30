"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { PropertyContext, type Property } from "@/components/property-context";
import { essentialFields } from "@/components/property-fields";
import { RecordForm } from "@/components/record-form";
import { Button, Loading, Notice } from "@/components/ui";
import { api, useApi } from "@/lib/api";

const sections = [
  { name: "Today", links: [["/", "Overview"], ["/approvals", "Approvals"], ["/assistant", "Assistant"]] },
  { name: "Guests", links: [["/calendar", "Booking calendar"], ["/guests", "Guests"], ["/conversations", "Conversations"], ["/reviews", "Reviews"]] },
  { name: "Operations", links: [["/housekeeping", "Housekeeping"], ["/maintenance", "Maintenance"], ["/inventory", "Inventory"]] },
  { name: "Money", links: [["/revenue", "Revenue"], ["/expenses", "Expenses"], ["/analytics", "Occupancy"]] },
  { name: "Setup", links: [["/settings", "Property settings"]] },
];

const STORAGE_KEY = "selected-property";

export default function DashboardLayout({ children }: { children: ReactNode }) {
  const { data: properties, error, reload } = useApi<Property[]>("/properties");
  const [selected, setSelected] = useState<number>();
  const [menuOpen, setMenuOpen] = useState(false);
  const path = usePathname();

  useEffect(() => {
    const stored = Number(window.localStorage.getItem(STORAGE_KEY));
    if (stored) setSelected(stored);
  }, []);
  useEffect(() => setMenuOpen(false), [path]);

  function select(id: number) {
    window.localStorage.setItem(STORAGE_KEY, String(id));
    setSelected(id);
  }
  async function signOut() {
    await api("/auth/logout", "POST").catch(() => undefined);
    window.location.assign("/login");
  }

  if (error && !properties) return <main className="mx-auto max-w-md p-8"><Notice>{error}</Notice></main>;
  if (!properties) return <Loading />;
  const property = properties.find((item) => item.id === selected) ?? properties[0];
  if (!property) {
    return (
      <main className="mx-auto max-w-2xl p-8">
        <h1 className="mb-6 text-2xl font-semibold">Add your first property</h1>
        <div className="card p-5">
          <RecordForm fields={essentialFields} submit="Add property" onSubmit={async (payload) => { await api("/properties", "POST", payload); reload(); }} />
        </div>
      </main>
    );
  }

  return (
    <PropertyContext.Provider value={{ property, reload, select }}>
      <div className="lg:flex">
        <aside className="border-b border-line bg-surface lg:sticky lg:top-0 lg:h-screen lg:w-60 lg:shrink-0 lg:overflow-y-auto lg:border-r lg:border-b-0">
          <div className="flex items-end gap-2 p-4">
            <label className="min-w-0 flex-1 text-xs text-muted">
              Property
              <select className="control mt-1 font-medium" value={property.id} onChange={(event) => select(Number(event.target.value))}>
                {properties.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </label>
            <Button className="lg:hidden" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>Menu</Button>
          </div>
          <nav aria-label="Main" className={`${menuOpen ? "block" : "hidden"} space-y-4 px-3 pb-6 lg:block`}>
            {sections.map((section) => (
              <div key={section.name}>
                <p className="px-2 pb-1 text-xs text-muted">{section.name}</p>
                {section.links.map(([href, name]) => (
                  <Link
                    key={href}
                    href={href}
                    aria-current={path === href ? "page" : undefined}
                    className={`block rounded-md px-2 py-1.5 text-sm ${path === href ? "bg-brand-soft font-medium text-brand" : "hover:bg-canvas"}`}
                  >
                    {name}
                  </Link>
                ))}
              </div>
            ))}
            <Button variant="quiet" className="w-full !justify-start !px-2" onClick={() => void signOut()}>Sign out</Button>
          </nav>
        </aside>
        {/* The key resets page state when another property is chosen. */}
        <main key={property.id} className="mx-auto min-w-0 max-w-6xl flex-1 p-4 sm:p-8">{children}</main>
      </div>
    </PropertyContext.Provider>
  );
}
