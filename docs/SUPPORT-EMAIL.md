# Help Center email

The Help Center sends a single request to `/api/v1/support/contact` through the
website proxy. The backend saves the request to the admin inbox when PostgreSQL
is available and forwards it to `SUPPORT_EMAIL` (default `support@tryrelativ.com`).
The visitor's email goes in Reply-To. No customer confirmation email is sent.

## Production checks

1. In the Azure backend environment file, set the recipient and a provider-verified
   `EMAIL_FROM`. Configure Resend with `RESEND_API_KEY`, Postmark with
   `POSTMARK_TOKEN`, or authenticated SMTP with `SMTP_HOST`, `SMTP_PORT`,
   `SMTP_USER` and `SMTP_PASSWORD`. Keep credentials server-side.
2. Deploy the API and confirm its startup log shows the intended provider and
   sender. The console provider cannot deliver mail.
3. Submit a clearly labeled test from the Help Center. Match the reference in
   Admin and in the support inbox. Confirm Reply targets the visitor. Provider
   acceptance alone does not establish inbox delivery.
4. If the request fails, check the reference and provider events before resending.
   A timeout can mean the outcome is unknown. The page opens a prefilled Gmail draft on delivery failure. The visitor must
   press Send. If the browser blocks the tab, the form retains the message and
   offers retry, Gmail and default mail app options.

Each API process shares concurrent identical submissions and remembers successful
sends for five minutes. Resend retries a transient failure once with the same
idempotency key. There is no persistent retry queue. A saved request can be reviewed
in Admin even if forwarding fails.
