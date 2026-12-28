# Contact page → admin panel: design (approved 2026-12-28)

**Why:** visitors' messages must reach whoever runs the site and stay until read. Today they are
saved to SQLite on Render's temporary disk, and no admin account is created on deploy.

**Approaches**
- Admin panel + Supabase Postgres (**chosen**): one place, permanent; the admin has to check it.
- Also send email: immediate, but needs an email-sending service.

**Design**
- `DATABASE_URL` set → Django uses that Postgres (Supabase). Unset → local SQLite, as before. Tests always use SQLite.
- Django's tables live in their own `django` schema, so Supabase's public REST API does not expose them.
- Each deploy creates the admin from `ADMIN_EMAIL` / `ADMIN_PASSWORD`. Never in code.
- Admin list: newest first, read/unread, mark as read/unread, reply by email, visitor text read-only.
- Contact page looks the same; hidden spam-trap field; same confirmation.

**Not included:** email alerts, recovery of already erased messages.
