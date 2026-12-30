<p align="center">
  <img src="assets/readme/hero.svg" width="1200" alt="A robot, a fox and a drone carry a guest's booking request through five levels: a forged message, a repeated delivery, an invented answer, the owner's approval gate and a double booking. At the end the booking is saved, a clean is scheduled and the income is recorded." />
</p>

<div align="center">

# Property Management Assistant

**A self-hosted assistant that answers guests, tracks bookings and runs daily property work for one owner, and asks before it books, changes a price or records a refund.**

[Quick start](#quick-start) · [How to use](#how-to-use) · [Configuration](#configuration) · [How it works](#how-it-works) · [Deploy](#deploy) · [Troubleshooting](#troubleshooting)

</div>

## What it does

- **Drafts replies to guests** from your own property facts, on WhatsApp, by email or by copy and paste.
- **Keeps one calendar** for each property, with iCal import and export for Airbnb, Booking.com, Vrbo and other sites.
- **Waits for your decision** on bookings, price suggestions and refunds.
- **Releases door codes and Wi-Fi passwords** only to verified guests, close to their stay.
- **Tracks daily work**: housekeeping, maintenance, inventory, reviews, income, expenses and occupancy.

It handles any number of properties. There is one owner account, and the database refuses a second one.

## Quick start

You need Docker with Docker Compose, `openssl`, and at least 2 GB of memory for Docker.

1. Create the settings file. This writes `.env` with random secrets and prints your password. It never overwrites an existing file.

   ```sh
   ./scripts/generate-env.sh
   ```

2. Build and start the application.

   ```sh
   docker-compose up -d --build
   ```

3. Open http://localhost:3000 and sign in with the email and password that the script printed.

You should see the overview of a demo three-bedroom apartment in Lisbon. For an empty application, set `SEED_DEMO_DATA=false` in `.env` before the first start. You are then asked to add your first property.

## How to use

### Approve a booking request

1. A guest asks to book. The assistant checks the calendar and adds a request.
2. Open **Approvals** and choose **Approve** or **Reject**.

Approval checks the dates again, then creates the booking, a turnover clean for checkout day and an income entry.

### Answer a guest without a connected channel

1. Open **Conversations**, choose **Add conversation** and enter the guest's name.
2. Paste what the guest wrote and choose **Add as guest message**. A draft reply appears.
3. Choose **Edit** if needed, then **Approve and copy**, and paste the reply on the guest's platform.

On WhatsApp and email conversations the button is **Approve and send**.

### Connect Airbnb or another booking site

1. Copy the calendar link (iCal) from the site.
2. Open **Property settings**, **Calendars**, choose **Add calendar** and paste the link.
3. Give the site the export link shown under that calendar. It leaves out the site's own bookings.

iCal carries dates only, so add guest names and totals yourself. Booking.com gives reservations and closed dates the same title, so both arrive as guest bookings. If one is only a closed date, open it in **Booking calendar** and change its type.

Sites refresh iCal links on their own schedule, sometimes hours apart, so two sites can still sell the same night. The application shows such overlaps as conflicts.

### Let a guest receive the door code

1. Save the code under **Property settings**, **Access and Wi-Fi**.
2. In the guest's conversation, choose their **Booking** and tick **Guest verified**.

The conversation then says whether the guest may receive access details now, or why not. By default they open 24 hours before check-in. You can change this under **Property settings**, **Details**.

### Send routine replies automatically

Under **Property settings**, **Details**, tick **Send routine replies automatically**. It covers property questions, check-in details and scheduled messages on WhatsApp and email. Booking, refund and discount replies always wait for you.

### Ask about your property

Open **Assistant** and ask, for example, "Which supplies are running low?" or "How is occupancy this month?".

## Configuration

Settings live in `.env`, which Git ignores. Never commit it. After any change, recreate the containers, because a restart alone does not apply it:

```sh
docker-compose down && docker-compose up -d
```

### Required settings

`./scripts/generate-env.sh` fills these in for you.

| Variable | What it is | How to make it |
| --- | --- | --- |
| `OWNER_EMAIL` | The email you sign in with | Your choice. The script sets `owner@example.com` |
| `OWNER_PASSWORD` | Your password, at least 10 characters | Your choice, letters and digits only |
| `POSTGRES_PASSWORD` | Database password. Applies only when the database is first created | `openssl rand -hex 24` |
| `SESSION_SECRET` | Signs your session, at least 32 characters. Changing it signs you out | `openssl rand -hex 32` |
| `ENCRYPTION_KEY` | Encrypts access codes and other private data. **If you lose or change it, that data cannot be read** | `openssl rand -base64 32 \| tr '+/' '-_'` |

Use letters and digits only in passwords you write yourself. Compose treats `$` specially, and the database password becomes part of a URL.

To change your password, edit `OWNER_PASSWORD` and recreate the containers. That also ends open sessions.

### Optional settings

<details>
<summary>All optional variables and their defaults</summary>

| Variable | Default | What it does |
| --- | --- | --- |
| `WEB_BIND_ADDRESS` | `127.0.0.1` | Address the web port listens on. The default allows only this computer |
| `WEB_PORT` | `3000` | Web port |
| `PUBLIC_URL` | `http://localhost:3000` | Your public address, used in calendar export links |
| `COOKIE_SECURE` | `false` | Set to `true` when you use HTTPS |
| `SEED_DEMO_DATA` | `false` if missing | Loads the demo apartment when there is no property yet |
| `LLM_PROVIDER` | `anthropic` | `anthropic` or `openai` |
| `LLM_MODEL` | `claude-sonnet-5-6` | Model name at that provider |
| `ANTHROPIC_API_KEY` | empty | Key for Anthropic |
| `OPENAI_API_KEY` | empty | Key for OpenAI |
| `WHATSAPP_PHONE_NUMBER_ID` | empty | ID of the sending number, not the number itself |
| `WHATSAPP_ACCESS_TOKEN` | empty | Token used to send messages |
| `WHATSAPP_APP_SECRET` | empty | Checks that incoming messages come from Meta |
| `WHATSAPP_VERIFY_TOKEN` | empty | Your choice. Enter the same value in the Meta dashboard |
| `WHATSAPP_API_VERSION` | `v23.0` | Version of Meta's API |
| `WHATSAPP_TEMPLATE_NAME` | empty | Approved template for messages after 24 hours |
| `WHATSAPP_TEMPLATE_LANGUAGE` | `en` | Language code of that template |
| `SMTP_HOST` | empty | Outgoing mail server |
| `SMTP_PORT` | `587` | `465` uses TLS from the start. Any other port uses STARTTLS |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | empty | Mail sign-in, from your email provider |
| `SMTP_FROM` | empty | Sender address. Email needs this and `SMTP_HOST` |
| `GOOGLE_SERVICE_ACCOUNT_BASE64` | empty | Google service account key, encoded as shown below |
| `CALENDAR_SYNC_MINUTES` | `30` | Minutes between iCal imports |
| `CALENDAR_STALE_HOURS` | `6` | Age after which an imported calendar counts as out of date |

</details>

### Connections

All of these are optional.

**Language model.** Create a key in the [Claude Console](https://platform.claude.com/settings/keys) and set `ANTHROPIC_API_KEY`. For OpenAI, create a key on the [API keys page](https://platform.openai.com/api-keys), then set `LLM_PROVIDER=openai`, `LLM_MODEL` and `OPENAI_API_KEY`. Both providers charge for use. Guest messages, the guest's request history in that conversation and property facts are sent to the provider. Access codes, Wi-Fi passwords and identity documents are not.

**WhatsApp Business Cloud API.** This needs a public HTTPS address and an app in the [Meta developer dashboard](https://developers.facebook.com/apps).

1. Copy the phone number ID and an access token from the app's WhatsApp setup, and the app secret from its basic settings. Choose your own verify token.
2. Set the `WHATSAPP_` values and recreate the containers.
3. In the Meta dashboard, set the webhook to `https://your-domain/api/webhooks/whatsapp`, enter your verify token and subscribe to `messages`.

WhatsApp allows free text only within 24 hours of the guest's last message. After that you need an approved template with one body variable. One WhatsApp number serves all your properties: known guests go to the property they booked, and unknown numbers go to your first property.

**Email.** Set the `SMTP_` values. Email is outgoing only. Paste guest email replies into the conversation.

**Google Calendar.** Create a service account and a JSON key in the [Google Cloud console](https://console.cloud.google.com/iam-admin/serviceaccounts), with the Google Calendar API turned on. Share your calendar with the account's address and give it permission to change events. Put the output of this command in `GOOGLE_SERVICE_ACCOUNT_BASE64`, then add the calendar ID under **Property settings**, **Details**:

```sh
base64 < key.json | tr -d '\n'
```

Bookings are copied to Google Calendar, not from it. If you change the calendar ID, the events move to the new calendar.

**Property management API.** Airbnb's API is open only to approved partners. This application does not scrape Airbnb or sign in for you. To connect an API that you have access to, implement the adapter in `backend/app/integrations/property_management.py`.

## How it works

This is what happens to a booking request that arrives on WhatsApp:

1. **Real sender.** The message is refused unless Meta's signature matches your app secret.
2. **One copy.** WhatsApp can deliver a message twice. Each message ID is stored only once.
3. **Facts only.** A LangGraph workflow sends the message to one of eight agents: guest communication, booking, check-in, housekeeping, maintenance, inventory, revenue and reviews. Agents get facts only through the functions in `backend/app/agents/tools.py`.
4. **You decide.** The request waits in **Approvals**. Each request can be decided only once.
5. **One booking.** A database rule refuses two bookings for the same nights, even if both are approved at the same moment.
6. **Follow-up.** The booking is saved, a clean is scheduled for checkout day and the income is recorded.

How replies are written:

- Availability and booking prices are always fixed text built from the database. A language model never words them.
- Other replies may be reworded by the model. If a reply contains a number, placeholder or availability claim that the facts do not support, the built-in template is sent instead.
- Without a model key, every reply uses the built-in templates and keyword rules.
- Messages about danger or a guest locked out always open an urgent maintenance request, which appears first on the overview. **The application does not call, text or email you**, so check it often or give guests an emergency number.

### What needs your approval

| Action | What happens |
| --- | --- |
| A guest asks to book | The assistant checks the calendar and sends you a request. Approval checks the dates again, then creates the booking. |
| A price suggestion | Nothing changes until you approve it. Prices stay within the limits you set for the property. |
| A refund | Your decision is recorded. The application never moves money. |
| A reply to a guest | It waits as a draft, unless you turned on automatic sending for routine replies. |
| A review response | You approve it and copy it to the platform yourself. |

## Security

- Access codes, entry instructions, Wi-Fi passwords, identity documents and calendar links are encrypted in the database.
- Messages store placeholders such as `{{access_code}}`. The real value is added at the moment of sending, after checking that the guest is verified, the booking is confirmed and the stay is about to begin or under way.
- Changing the guest on a booking, or a guest's phone number or email, ends access for the old contact until you verify them again.
- After 10 sign-in attempts in 5 minutes, new browsers must wait. A browser that has signed in before has its own limit, so strangers cannot lock you out of it.
- Approvals, price changes, access releases and views of private data appear under **Property settings**, **Activity**.
- Only the web port is published, and only on this computer by default.

## Deploy

The repository supports one way to run it: Docker Compose on a server you control. You need Docker with 2 GB of memory, a domain that points to the server, and a reverse proxy that provides HTTPS.

1. Clone the repository on the server and run `./scripts/generate-env.sh`.
2. In `.env`, set your own `OWNER_EMAIL`, then:

   ```sh
   PUBLIC_URL=https://your-domain
   COOKIE_SECURE=true
   SEED_DEMO_DATA=false
   ```

3. Start it with `docker-compose up -d --build`.
4. Point the reverse proxy at `http://127.0.0.1:3000`. Keep `WEB_BIND_ADDRESS` as it is when the proxy runs on the same server.
5. Check that it works. The answer should be `{"status":"ok"}`:

   ```sh
   curl https://your-domain/api/health
   ```

To block unknown visitors entirely, limit every path in the proxy except `/api/webhooks/whatsapp` and `/api/calendar/`.

Before real guests use it, check that:

- the address opens with HTTPS and you can sign in
- `ENCRYPTION_KEY` is stored somewhere safe, away from the server
- backups run, and you have tried to restore one

## Backup and update

Create a backup:

```sh
mkdir -p backups
docker-compose exec -T database pg_dump -U property -Fc property > backups/backup.dump
```

The backup does **not** contain `.env`. Store `ENCRYPTION_KEY` separately from the backup. Without it, encrypted values cannot be recovered.

**Warning:** restoring replaces the current data.

```sh
docker-compose exec -T database pg_restore -U property -d property --clean --if-exists < backups/backup.dump
```

To update, make a backup first, then get the new code and rebuild. Database migrations run when the backend starts.

```sh
git pull
docker-compose down && docker-compose up -d --build
```

**Warning:** `docker-compose down -v` deletes all data.

## Troubleshooting

Start with `docker-compose ps` and `docker-compose logs backend worker`.

| What you see | What to check |
| --- | --- |
| "Create your settings file first" | Run `./scripts/generate-env.sh`. |
| The backend does not start | `OWNER_PASSWORD` needs 10 characters, `SESSION_SECRET` needs 32, and `ENCRYPTION_KEY` must have the format shown above. |
| A changed setting has no effect | Run `docker-compose down && docker-compose up -d`. |
| "Too many attempts" when signing in | Wait 5 minutes. |
| You sign in but return to the sign-in page | `COOKIE_SECURE=true` works only over HTTPS. |
| WhatsApp messages do not arrive | Without the right `WHATSAPP_APP_SECRET`, every message is refused with status 403. |
| Meta cannot verify the webhook | `WHATSAPP_VERIFY_TOKEN` must match the value in the Meta dashboard. |
| "WhatsApp needs an approved template" | The guest last wrote over 24 hours ago. Set `WHATSAPP_TEMPLATE_NAME`. |
| "Access details withheld" | The message gives the reason, such as a guest who is not verified. |
| "Calendar links must start with https://" | Use the full public iCal link from the booking site. |
| "Google Calendar was not found" | Check the calendar ID, and that you shared the calendar with the service account. |

## Develop and test

Backend tests need only Docker. They use temporary containers and do not touch your data.

```sh
./scripts/test.sh
```

Frontend tests need Node.js 24, the version used in the Dockerfile.

```sh
cd frontend && npm ci && npm test && npm run typecheck
```

The API reference is at `/api/docs`. After changing `backend/app/models.py`, create a migration in `backend` with `alembic revision --autogenerate`. The command needs the required settings, plus a `DATABASE_URL` for a database it can reach that already has the current migrations. Compose does not publish its own database.

| Path | Contents |
| --- | --- |
| `backend/app/agents` | Workflow, agents, tools and language model |
| `backend/app/services` | Booking, pricing, access, messaging, sync and report rules |
| `backend/app/integrations` | iCal, WhatsApp, email and Google Calendar |
| `backend/app/worker.py` | Replies, delivery, scheduled messages and calendar sync |
| `frontend/src` | Dashboard |
| `assets/readme` | The picture above and the `story.json` it is built from |

## Limits

- A booking covers a whole property. Renting rooms separately needs one property record per room.
- Each property has one currency, and reports cover one property at a time.
- Scheduled messages need a guest linked to the booking.

<div align="center">

**Thank you for visiting.**

</div>
