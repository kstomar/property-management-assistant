import type { Field } from "./record-form";

export const essentialFields: Field[] = [
  { name: "name", label: "Property name", required: true, wide: true },
  { name: "address", label: "Address", required: true, wide: true, hint: "Shared only with verified guests who have a booking" },
  { name: "city", label: "City" },
  { name: "timezone", label: "Time zone", required: true, initial: "UTC", hint: "For example Europe/Lisbon" },
  { name: "currency", label: "Currency code", required: true, initial: "USD" },
  { name: "maximum_guests", label: "Maximum guests", type: "number", required: true, initial: 2 },
  { name: "base_nightly_price", label: "Standard nightly price", type: "money", required: true },
  { name: "cleaning_fee", label: "Cleaning fee", type: "money", required: true, initial: 0 },
  { name: "minimum_nightly_price", label: "Lowest nightly price", type: "money", required: true },
  { name: "maximum_nightly_price", label: "Highest nightly price", type: "money", required: true },
];

export const detailFields: Field[] = [
  ...essentialFields,
  { name: "minimum_nights", label: "Minimum nights", type: "number", required: true },
  { name: "check_in_time", label: "Check-in from", type: "time", required: true },
  { name: "check_out_time", label: "Checkout by", type: "time", required: true },
  { name: "description", label: "Description", type: "textarea" },
  { name: "amenities", label: "Amenities", type: "lines" },
  { name: "house_rules", label: "House rules", type: "lines" },
  { name: "housekeeping_instructions", label: "Housekeeping instructions", type: "lines", hint: "One per line. Copied to each turnover clean." },
  { name: "google_calendar_id", label: "Google Calendar ID", nullable: true, wide: true, hint: "Share this calendar with your service account first" },
  { name: "access_release_hours", label: "Release access details this many hours before check-in", type: "number", required: true, wide: true },
  { name: "auto_send_enabled", label: "Send routine replies automatically", type: "checkbox", hint: "Covers property questions, check-in details and scheduled messages on WhatsApp and email. Booking, refund and discount replies always wait for you." },
];
