# Contact → admin panel: plan

Spec: `docs/superpowers/specs/2026-12-28-contact-admin-design.md`. Each task is test-first.

1. **Database choice**: `crowd_heatmap_project/database.py: database_config(url, base_dir, testing) -> dict`.
   Empty/placeholder URL or tests → SQLite. Supabase pooler port 6543 → 5432 (the schema setting needs session mode).
   `tracker/apps.py` sets `search_path` to `django` on connect and creates the schema before `migrate`.
2. **Admin account**: `manage.py ensure_admin` from `ADMIN_EMAIL`/`ADMIN_PASSWORD`; safe to re-run; no-op if unset.
3. **Messages**: `ContactMessage.is_read`, admin list/actions/reply link, read-only visitor text.
4. **Contact form**: hidden `leave_blank` trap; clear error, with text kept, if the database is unreachable.
5. **Deploy + docs**: Dockerfile runs migrate + ensure_admin; a database outage must not stop the site starting.
6. **Verify**: full test suite, then the real flow against a throwaway local Postgres.
