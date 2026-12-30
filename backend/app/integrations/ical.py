import ipaddress
import socket
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

import httpx
from dateutil.rrule import rruleset, rrulestr
from icalendar import Calendar, Event

from app.models import Booking, Property
from app.services.common import DomainError

MAXIMUM_BYTES = 5 * 1024 * 1024
REPEAT_DAYS = 730  # How far ahead repeating events are written out.
MAXIMUM_REPEATS = 5000


@dataclass(frozen=True)
class CalendarEvent:
    uid: str
    check_in: date
    check_out: date
    summary: str
    description: str
    is_block: bool


def validate_public_url(url: str) -> None:
    """Refuse links that point inside the server's own network."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise DomainError("Calendar links must start with https://")
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, parts.port or 443)}
    except OSError as error:
        raise DomainError("The calendar address could not be found") from error
    if not all(ipaddress.ip_address(address).is_global for address in addresses):
        raise DomainError("Calendar links must point to a public address")


def fetch_calendar(url: str) -> str:
    try:
        with httpx.Client(timeout=20) as client:
            for _ in range(4):
                validate_public_url(url)
                with client.stream("GET", url, headers={"User-Agent": "property-calendar-sync"}) as response:
                    if response.is_redirect:
                        url = urljoin(url, response.headers["location"])
                        continue
                    response.raise_for_status()
                    content = b""
                    for chunk in response.iter_bytes():
                        content += chunk
                        if len(content) > MAXIMUM_BYTES:
                            raise DomainError("The calendar is too large")
                    return content.decode("utf-8", errors="replace")
    except httpx.HTTPError as error:
        # The URL holds a private token, so it is left out of the message.
        raise DomainError("The calendar could not be downloaded") from error
    raise DomainError("The calendar link redirects too many times")


def _local(value: date | datetime, timezone: str) -> datetime:
    """Return the property's local time without a time zone. A plain date becomes midnight."""
    if not isinstance(value, datetime):
        return datetime.combine(value, time())
    return value.astimezone(ZoneInfo(timezone)).replace(tzinfo=None) if value.tzinfo else value


def _as_list(value) -> list:
    return value if isinstance(value, list) else [] if value is None else [value]


def _length(component, start: datetime, timezone: str) -> timedelta:
    if "DTEND" in component:
        return _local(component.decoded("DTEND"), timezone) - start
    return component.decoded("DURATION") if "DURATION" in component else timedelta()


def _repeats(component, start: datetime, timezone: str) -> list[datetime]:
    """Write out a repeating event, without its cancelled dates."""
    occurrences = rruleset()
    occurrences.rdate(start)
    for rule in _as_list(component.get("RRULE")):
        parts = [part for part in rule.to_ical().decode().split(";") if not part.upper().startswith("UNTIL=")]
        if until := rule.get("UNTIL"):
            last = _local(until[0], timezone)
            if not isinstance(until[0], datetime):
                last += timedelta(days=1, seconds=-1)
            parts.append(f"UNTIL={last:%Y%m%dT%H%M%S}")
        occurrences.rrule(rrulestr(";".join(parts), dtstart=start))
    for name, add in (("RDATE", occurrences.rdate), ("EXDATE", occurrences.exdate)):
        for group in _as_list(component.get(name)):
            for item in group.dts:
                add(_local(item.dt, timezone))
    horizon = datetime.now() + timedelta(days=REPEAT_DAYS)
    found = []
    for occurrence in occurrences:
        if occurrence > horizon:
            break
        found.append(occurrence)
        if len(found) > MAXIMUM_REPEATS:
            raise DomainError("The calendar has an event that repeats too often")
    return found


def parse_calendar(text: str, timezone: str) -> list[CalendarEvent]:
    if "BEGIN:VCALENDAR" not in text:
        raise DomainError("The link did not return a calendar")
    components = [component for component in Calendar.from_ical(text).walk("VEVENT") if "DTSTART" in component]
    # One date of a repeating event can be changed or cancelled by a second event with the same UID.
    replaced = {
        (str(component.get("UID")), _local(component.decoded("RECURRENCE-ID"), timezone))
        for component in components
        if "RECURRENCE-ID" in component
    }
    events = []
    for component in components:
        if str(component.get("STATUS", "")).upper() == "CANCELLED":
            continue
        uid, summary = component.get("UID"), str(component.get("SUMMARY", ""))
        start = _local(component.decoded("DTSTART"), timezone)
        length = _length(component, start, timezone)
        repeating = "RRULE" in component or "RDATE" in component
        starts = _repeats(component, start, timezone) if repeating else [start]
        for occurrence in starts:
            if repeating and (str(uid), occurrence) in replaced:
                continue
            check_in = occurrence.date()
            check_out = max((occurrence + length).date(), check_in + timedelta(days=1))
            name = str(uid or f"{check_in}-{check_out}-{summary}")
            if repeating:
                name = f"{name[:480]}#{check_in}"
            elif "RECURRENCE-ID" in component:
                name = f"{name[:480]}#{_local(component.decoded('RECURRENCE-ID'), timezone).date()}"
            events.append(
                CalendarEvent(
                    uid=name[:500],
                    check_in=check_in,
                    check_out=check_out,
                    summary=summary,
                    description=str(component.get("DESCRIPTION", "")),
                    is_block=any(
                        word in summary.lower() for word in ("not available", "unavailable", "blocked", "closed")
                    ),
                )
            )
    return events


def export_calendar(property_record: Property, bookings: list[Booking]) -> bytes:
    """Publish busy dates only. Guest details never leave the application this way."""
    calendar = Calendar()
    calendar.add("prodid", "-//Property Management Assistant//EN")
    calendar.add("version", "2.0")
    for booking in bookings:
        event = Event()
        event.add("uid", f"booking-{booking.id}@property-management-assistant")
        event.add("dtstamp", datetime.now(UTC))
        event.add("dtstart", booking.check_in)
        event.add("dtend", booking.check_out)
        event.add("summary", "Not available")
        calendar.add_component(event)
    return calendar.to_ical()
