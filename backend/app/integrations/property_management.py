"""Extension point for approved property management APIs.

Airbnb's API is open only to approved partners, so no Airbnb adapter ships here: use the Airbnb iCal
link or manual bookings. Do not add an adapter that scrapes a site or signs in as the owner.
To connect an approved API, implement this protocol and register it in ADAPTERS.
"""

from typing import Protocol

from app.integrations.ical import CalendarEvent


class PropertyManagementAdapter(Protocol):
    name: str

    def fetch_reservations(self, listing_id: str) -> list[CalendarEvent]:
        """Return current reservations from the platform's official API."""


ADAPTERS: dict[str, PropertyManagementAdapter] = {}
