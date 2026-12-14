# Rich-text editor deployment

The project forms serve Quill and its Snow theme from `static/vendor/quill/`;
no editor assets are requested from a CDN. Rich-text HTML is sanitized with
`nh3`, listed in `requirements-rich-text.txt`.

From the project directory and its Python virtual environment:

```bash
python -m pip install -r requirements-rich-text.txt
python manage.py check
python manage.py collectstatic --noinput
```

`STATIC_ROOT` is the project-level `staticfiles/` directory. Configure Nginx's
`/static/` location to serve that directory, then restart the configured
Gunicorn service so the deployed application serves the collected editor
assets and uses the updated static-file settings.

No database migration or bulk update is needed. Existing text descriptions are
escaped and formatted when edited or displayed; HTML is sanitized before it is
stored and rendered. Continue using the existing PDF font settings and
installation guidance in `PDF_FONT_SETUP.md`.
