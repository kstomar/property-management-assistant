"""The eight agents. Each one calls tools, then returns facts and a complete template reply.

A language model may later rewrite the template from the same facts. It never replaces the tools.
"""

import re
from datetime import date, timedelta
from typing import TypedDict

from app.agents.tools import AgentTools
from app.agents.understanding import is_locked_out, is_urgent
from app.models import Property


class AgentResult(TypedDict, total=False):
    facts: dict
    template: str
    fixed: bool  # True when the template must be used word for word.
    needs_owner: bool  # True when the reply must stay a draft.


class Request(TypedDict):
    message: str
    audience: str  # guest or owner
    check_in: date | None
    check_out: date | None
    guests: int | None
    wants_action: bool


MONEY_BACK = re.compile(r"refund|money back|compensat|reimburs", re.I)

# Signs that the guest wants an answer. Without one, a matching word such as "beach" may be small talk.
ASKS = re.compile(
    r"\?|\b(?:what|which|where|how (?:much|many|do|far)|do you|is there|are there|(?:can|could) (?:i|we|you)|please|"
    r"tell me|looking for|wondering|let (?:me|us) know)\b",
    re.I,
)


def _day(value: date) -> str:
    return f"{value.day} {value:%B %Y}"


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def guest_communication(request: Request, tools: AgentTools) -> AgentResult:
    text = request["message"].lower()
    facts = tools.property_information(include_address=tools.is_verified_guest)
    if MONEY_BACK.search(text) and request["audience"] == "guest":
        if tools.is_verified_guest:
            tools.request_refund_review()
        return {
            "facts": {},
            "template": "Thank you for telling us. I have passed your request to the owner, who will review it and reply.",
            "fixed": True,
            "needs_owner": True,
        }
    sections = []
    if facts["house_rules"] and re.search(
        r"\b(?:pets?|dogs?|cats?|smok(?:e|ing|ers?)|part(?:y|ies)|rules?|nois[ey]|quiet)\b", text
    ):
        sections.append("House rules:\n" + _bullets(facts["house_rules"]))
    if re.search(r"\b(?:prices?|pricing|costs?|rates?|how much|fees?)\b", text):
        sections.append(
            f"Our standard price is {facts['standard_nightly_price']} per night plus a cleaning fee of "
            f"{facts['cleaning_fee']}. Prices vary by date, so send me your dates for an exact quote."
        )
    if re.search(
        r"\b(?:restaurants?|eat(?:ing)?|food|visit|attractions?|things to do|recommend(?:ed|ations?)?|nearby|"
        r"beach(?:es)?|museums?|cafes?)\b",
        text,
    ):
        places = [
            f"{item['name']} ({item['distance']}): {item['description']}" for item in facts["local_recommendations"]
        ]
        if places:
            sections.append("Places we recommend:\n" + _bullets(places))
    if re.search(r"\b(?:beds?|(?:bed)?rooms?|sleeps?|how many (?:people|guests))\b", text):
        rooms = [f"{room['name']}: {room['beds']}" for room in facts["rooms"] if room["beds"]]
        sections.append(f"The property sleeps up to {facts['maximum_guests']} guests.\n" + _bullets(rooms))
    if facts["amenities"] and re.search(
        r"\b(?:amenit(?:y|ies)|parking|park|pool|kitchen|wash(?:er|ing)|dryer|air con(?:ditioning)?|heating|tv|"
        r"facilit(?:y|ies)|have a)\b",
        text,
    ):
        sections.append("Amenities:\n" + _bullets(facts["amenities"]))
    understood = bool(sections and ASKS.search(text))
    if not sections:
        sections = [
            "I can help with amenities, prices, availability, check-in and local tips. "
            "I have also let the owner know about your message."
        ]
    greeting = f"Hello, and thank you for your message about {facts['name']}."
    return {"facts": facts, "template": "\n\n".join([greeting, *sections]), "needs_owner": not understood}


def booking_assistant(request: Request, tools: AgentTools) -> AgentResult:
    """Replies are always fixed text, so a language model can never state availability or a price."""
    check_in, check_out, guests = request["check_in"], request["check_out"], request["guests"]
    if not check_in or not check_out:
        return {
            "facts": {},
            "template": "I can check that for you. Which check-in and checkout dates would you like, and for how many guests?",
            "fixed": True,
        }
    period = f"{_day(check_in)} to {_day(check_out)}"
    result = tools.check_availability(check_in, check_out, guests or 1)
    if not result.available:
        return {
            "facts": {"available": False},
            "template": f"I cannot offer {period}: {' and '.join(result.reasons)}. Would other dates suit you?",
            "fixed": True,
            "needs_owner": True,
        }
    quote = tools.quote(check_in, check_out)
    lines = [
        f"Our calendar shows {period} as free.",
        f"The total for {quote.nights} nights is {quote.currency} {quote.total}, "
        f"including a cleaning fee of {quote.currency} {quote.cleaning_fee}.",
    ]
    if not result.calendars_current:
        lines.append("One of our calendars has not updated recently, so the owner will confirm these dates first.")
    if request["wants_action"] and guests:
        tools.request_booking(check_in, check_out, guests, quote)
        lines.append("I have sent your request to the owner. The booking is not confirmed until the owner accepts it.")
    elif request["wants_action"]:
        lines.append("How many guests will be staying? I can then send your request to the owner.")
    else:
        lines.append("Would you like me to send a booking request to the owner?")
    return {"facts": {"available": True}, "template": " ".join(lines), "fixed": True, "needs_owner": True}


def _access_lines(record: Property) -> list[str]:
    lines = []
    if record.access_code:
        lines.append("Door code: {{access_code}}")
    if record.access_instructions:
        lines.append("How to get in: {{access_instructions}}")
    if record.wifi_password:
        lines.append(f"Wi-Fi: {record.wifi_network}, password {{{{wifi_password}}}}")
    return lines


def check_in(request: Request, tools: AgentTools) -> AgentResult:
    record, text = tools.property_record, request["message"].lower()
    denial = tools.access_denial_reason()
    facts: dict = {
        "check_in_from": f"{record.check_in_time:%H:%M}",
        "check_out_by": f"{record.check_out_time:%H:%M}",
        "access_details_allowed": denial is None,
    }
    lines = [f"Check-in is from {facts['check_in_from']} and checkout is by {facts['check_out_by']}."]
    if tools.is_verified_guest:
        facts["address"] = record.address
        lines.append(f"Address: {record.address}")
    if re.search(r"check(?:ing)?[ -]?out|leav", text):
        lines.append("Before you leave, please close the windows, lock the door and tell us you have left.")
    if denial is None:
        facts["access_details"] = _access_lines(record)
        lines += facts["access_details"]
    elif request["audience"] == "owner":
        lines.append("Door codes and Wi-Fi passwords are in property settings. I only place them in guest conversations.")
    else:
        lines.append(f"I cannot share access details yet: {denial}.")
    return {"facts": facts, "template": "\n".join(lines)}


def housekeeping(request: Request, tools: AgentTools) -> AgentResult:
    if request["audience"] == "guest":
        if tools.is_verified_guest:
            text = " ".join(request["message"].split())
            tools.schedule_housekeeping(f"Guest request: {text}", tools.today, details=text)
            reply = "Thank you. I have passed your request to our housekeeping team, and the owner will confirm the time."
        else:
            reply = "Thank you. The owner will confirm your booking details and then arrange this."
        return {"facts": {}, "template": reply, "fixed": True, "needs_owner": not tools.is_verified_guest}
    if request["wants_action"] and request["check_in"]:
        task = tools.schedule_housekeeping("Clean requested by the owner", request["check_in"])
        return {"facts": {}, "template": f"I scheduled a clean for {_day(task.scheduled_for)}.", "fixed": True}
    tasks = [
        {"title": task.title, "date": _day(task.scheduled_for), "assignee": task.assignee or "nobody yet"}
        for task in tools.upcoming_housekeeping()
    ]
    listing = _bullets([f"{task['date']}: {task['title']}, assigned to {task['assignee']}" for task in tasks])
    return {
        "facts": {"tasks": tasks},
        "template": f"Housekeeping for the next 14 days:\n{listing}" if tasks else "No housekeeping is due in the next 14 days.",
    }


def _guest_fault(request: Request, tools: AgentTools) -> AgentResult:
    text, verified = request["message"], tools.is_verified_guest
    urgent = is_urgent(text)
    # An urgent report is recorded even from an unknown sender, so the owner always sees it.
    if verified or urgent:
        tools.report_fault(text, "urgent" if urgent else "normal")
    lines = ["I am sorry about this."]
    if verified:
        lines.append("I have opened a maintenance request.")
    else:
        lines.append("I have marked this as urgent for the owner." if urgent else "I have told the owner about it.")
    if urgent:
        lines.append("If anyone is in danger, leave the property and call the emergency services now.")
        contacts = [f"{item['name']}: {item['phone']}" for item in tools.property_record.emergency_contacts]
        if verified and contacts:
            lines.append("Emergency contacts:\n" + _bullets(contacts))
        if is_locked_out(text) and tools.access_denial_reason() is None:
            lines += _access_lines(tools.property_record)
    return {"facts": {}, "template": "\n".join(lines), "fixed": True, "needs_owner": not (verified or urgent)}


def maintenance(request: Request, tools: AgentTools) -> AgentResult:
    if request["audience"] == "guest":
        return _guest_fault(request, tools)
    if request["wants_action"]:
        tools.report_fault(request["message"], "urgent" if is_urgent(request["message"]) else "normal")
        return {"facts": {}, "template": "Done. I have opened a maintenance request.", "fixed": True}
    open_requests = [
        {"title": item.title, "priority": item.priority, "status": item.status} for item in tools.open_maintenance()
    ]
    listing = _bullets([f"{item['title']} ({item['priority']}, {item['status']})" for item in open_requests])
    return {
        "facts": {"open_requests": open_requests},
        "template": f"Open maintenance requests:\n{listing}" if open_requests else "There are no open maintenance requests.",
    }


def inventory(request: Request, tools: AgentTools) -> AgentResult:
    items = tools.inventory()
    low = [item for item in items if item.quantity <= item.reorder_level]
    facts = {
        "items": [{"name": i.name, "quantity": i.quantity, "unit": i.unit, "reorder_level": i.reorder_level} for i in items]
    }
    listing = _bullets([f"{i.name}: {i.quantity} {i.unit} left, reorder at {i.reorder_level}" for i in low])
    return {
        "facts": facts,
        "template": f"These items need reordering:\n{listing}" if low else f"All {len(items)} items are above their reorder level.",
    }


def revenue_analysis(request: Request, tools: AgentTools) -> AgentResult:
    currency, start = tools.property_record.currency, tools.today.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1)
    occupancy, finances = tools.performance(start, end)
    facts: dict = {"month": f"{start:%B %Y}", "currency": currency, "occupancy": occupancy, "finances": finances}
    lines = [
        f"{start:%B %Y}: occupancy is {occupancy['occupancy_percent']}% "
        f"({occupancy['booked_nights']} of {occupancy['available_nights']} nights).",
        f"Income is {currency} {finances['income']}, expenses are {currency} {finances['expenses']} "
        f"and profit is {currency} {finances['profit']}.",
    ]
    if re.search(r"pric(?:e|es|ing)|suggest|adjust", request["message"], re.I):
        suggestions = tools.price_suggestions()
        if request["wants_action"]:
            tools.request_price_changes(suggestions)
        name = "price_suggestions_awaiting_approval" if request["wants_action"] else "price_suggestions"
        facts[name] = suggestions
        if suggestions:
            changes = _bullets([
                f"{s['start_date']} to {s['end_date']}: {currency} {s['current_price']} to {s['suggested_price']} ({s['reason']})"
                for s in suggestions
            ])  # fmt: skip
            if request["wants_action"]:
                lines.append(f"I sent these price changes for your approval. Nothing has changed yet:\n{changes}")
            else:
                lines.append(f"These changes may help. Say \"Suggest price changes\" to send them for approval:\n{changes}")
        else:
            lines.append("I have no price changes to suggest right now.")
    return {"facts": facts, "template": "\n".join(lines)}


def review_response(request: Request, tools: AgentTools) -> AgentResult:
    review = tools.unanswered_review()
    if review is None:
        return {"facts": {}, "template": "Every review already has a response.", "fixed": True}
    first_name = review.guest_name.split()[0] if review.guest_name.split() else "there"
    if review.rating >= 4:
        reply = (
            f"Thank you for your kind review, {first_name}. We are glad you enjoyed your stay at "
            f"{tools.property_record.name} and would be happy to welcome you back."
        )
    else:
        reply = (
            f"Thank you for your honest feedback, {first_name}. We are sorry that parts of your stay fell short. "
            "We take your comments seriously and are looking into them."
        )
    review.response, review.response_status = reply, "draft"
    tools.review = review
    facts = {"guest_first_name": first_name, "rating": review.rating, "review": review.body}
    return {"facts": facts, "template": reply, "needs_owner": True}


AGENTS = {
    "guest_communication": guest_communication,
    "booking_assistant": booking_assistant,
    "check_in": check_in,
    "housekeeping": housekeeping,
    "maintenance": maintenance,
    "inventory": inventory,
    "revenue_analysis": revenue_analysis,
    "review_response": review_response,
}
GUEST_AGENTS = {"guest_communication", "booking_assistant", "check_in", "housekeeping", "maintenance"}
