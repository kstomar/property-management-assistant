# Property Management Assistant

A self-hosted assistant for one property owner. It handles guest messages, bookings, housekeeping, maintenance, inventory, reviews and reports for any number of properties. There is one owner account, and the database refuses a second one.

## Start

You need Docker with Docker Compose and at least 2 GB of memory for Docker.

```sh
./scripts/generate-env.sh      # creates .env with random secrets and prints your password
docker-compose up -d --build
```

Open http://localhost:3000 and sign in with the email and password that the script printed.

The first start loads a demo three-bedroom apartment in Lisbon. For an empty application, set `SEED_DEMO_DATA=false` before the first start.

After any change to `.env`, run `docker-compose down && docker-compose up -d`. A restart alone does not apply it.

## What needs your approval

| Action | What happens |
| --- | --- |
| A guest asks to book | The assistant checks the calendar and sends you a request. Approval checks the dates again, then creates the booking. |
| A price suggestion | Nothing changes until you approve it. Prices stay within the limits you set for the property. |
| A refund | Your decision is recorded. The application never moves money. |
| A reply to a guest | It waits as a draft. You can turn on automatic sending for routine replies in property settings. Booking, refund and discount replies always wait. |
| A review response | You approve it and copy it to the platform yourself. |

## How the assistant works

A LangGraph workflow sends each message to one of eight agents: guest communication, booking, check-in, housekeeping, maintenance, inventory, revenue and reviews. Agents get facts only through the functions in `backend/app/agents/tools.py`.

- Availability and booking prices are always fixed text built from the database. A language model never words them.
- Other replies may be reworded by the model. If a reply contains a number, placeholder or availability claim that the facts do not support, the built-in template is sent instead.
- Messages about danger or a guest locked out always open an urgent maintenance request, which appears first on the overview. The application does not call, text or email you, so check it often or give guests an emergency number.
- Without a model key, every reply uses the built-in templates and keyword rules.

## Connections

All of these are optional. Set the values in `.env`.

**Language model.** Set `ANTHROPIC_API_KEY`, or set `LLM_PROVIDER=openai`, `LLM_MODEL` and `OPENAI_API_KEY`. Guest messages, the guest's request history in that conversation and property facts are sent to the provider. Access codes, Wi-Fi passwords and identity documents are not.

**Airbnb and other booking sites.** Add the site's iCal link under Property settings, Calendars, then give the site the export link shown there. iCal carries dates only, so add guest names and totals yourself. Booking.com gives reservations and closed dates the same title, so both arrive as guest bookings. Open one in the calendar and change its type if it is only a closed date. Sites refresh iCal links on their own schedule, sometimes hours apart, so two sites can still sell the same night. The application shows such overlaps as conflicts.

Airbnb's API is open only to approved partners. This application does not scrape Airbnb or sign in for you. To connect a property management API that you have access to, implement the adapter in `backend/app/integrations/property_management.py`.

**WhatsApp Business Cloud API.** Set the `WHATSAPP_` values. In the Meta dashboard, set the webhook to `https://your-domain/api/webhooks/whatsapp` and subscribe to `messages`. This needs a public HTTPS address. WhatsApp allows free text only within 24 hours of the guest's last message. After that you need an approved template with one body variable. One WhatsApp number serves all your properties: known guests go to the property they booked, and unknown numbers go to your first property.

**Email.** Set the `SMTP_` values. Email is outgoing only. Paste guest email replies into the conversation.

**Google Calendar.** Create a service account, share your calendar with its address and give it permission to change events. Put the key in `GOOGLE_SERVICE_ACCOUNT_BASE64` with `base64 < key.json | tr -d '\n'`, then add the calendar ID in property settings. Bookings are copied to Google Calendar, not from it. If you change the calendar ID, the events move to the new calendar.

**No connection.** Add bookings by hand. For messages, add a conversation, paste what the guest wrote, then copy the reply back.

## Security

- Access codes, entry instructions, Wi-Fi passwords, identity documents and calendar links are encrypted in the database.
- Messages store placeholders such as `{{access_code}}`. The real value is added at the moment of sending, after checking that the guest is verified, the booking is confirmed and the stay is about to begin or under way.
- Changing the guest on a booking, or a guest's phone number or email, ends access for the old contact until you verify them again.
- After 10 failed sign-ins in 5 minutes, new browsers must wait. A browser that has signed in before has its own limit, so strangers cannot lock you out of it.
- Approvals, price changes, access releases and views of private data appear under Property settings, Activity.
- Only the web port is published, and only on this computer by default.

**Before putting it online:** place it behind a reverse proxy with HTTPS, then set `COOKIE_SECURE=true` and `PUBLIC_URL`. If you want to block unknown visitors entirely, limit every path except `/api/webhooks/whatsapp` and `/api/calendar/`.

To change your password, edit `OWNER_PASSWORD` and recreate the containers. That also ends open sessions. If you write your own passwords, use letters and digits only, because Compose treats `$` specially and the database password becomes part of a URL. `POSTGRES_PASSWORD` applies only when the database is first created.

## Backups

```sh
docker-compose exec -T database pg_dump -U property -Fc property > backup.dump
docker-compose exec -T database pg_restore -U property -d property --clean --if-exists < backup.dump
```

Store `ENCRYPTION_KEY` separately from the backup. Without it, encrypted values cannot be recovered. `docker-compose down -v` deletes all data.

## Development

```sh
./scripts/test.sh                                      # backend tests, in temporary containers
cd frontend && npm ci && npm test && npm run typecheck
```

The API reference is at `/api/docs`. After changing `backend/app/models.py`, create a migration with `alembic revision --autogenerate`. Migrations run when the backend starts.

| Path | Contents |
| --- | --- |
| `backend/app/agents` | Workflow, agents, tools and language model |
| `backend/app/services` | Booking, pricing, access, messaging, sync and report rules |
| `backend/app/integrations` | iCal, WhatsApp, email and Google Calendar |
| `backend/app/worker.py` | Replies, delivery, scheduled messages and calendar sync |
| `frontend/src` | Dashboard |

## Limits

- A booking covers a whole property. Renting rooms separately needs one property record per room.
- Each property has one currency, and reports cover one property at a time.
- Scheduled messages need a guest linked to the booking.
