"""Chooses the Django database: Supabase Postgres when DATABASE_URL is set, else local SQLite."""
import dj_database_url

SQLITE = 'django.db.backends.sqlite3'


def database_config(url, base_dir, testing=False):
    url = (url or '').strip()
    # 'your-project-ref' is the placeholder in older copies of .env.example.
    if testing or not url or 'your-project-ref' in url:
        return {'ENGINE': SQLITE, 'NAME': base_dir / 'db.sqlite3'}

    config = dj_database_url.parse(url)
    if config['ENGINE'] == 'django.db.backends.postgresql':
        host = config.get('HOST', '')
        # Port 6543 is Supabase's transaction pooler, which forgets the search_path set in
        # tracker/apps.py between queries. Port 5432 on the same host is the session pooler.
        if host.endswith('.pooler.supabase.com') and config.get('PORT') == 6543:
            config['PORT'] = 5432
        options = config.setdefault('OPTIONS', {})
        options.setdefault('connect_timeout', 10)
        if host not in ('', 'localhost', '127.0.0.1'):
            options.setdefault('sslmode', 'require')
    return config
