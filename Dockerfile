FROM python:3.12-slim-bookworm AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check \
    && groupadd -g 11012 portal && useradd --uid 11012 --gid portal --create-home portal
COPY . .
RUN chmod -R a+rX /app && mkdir -p media static && chown portal:portal media static
USER portal
RUN python manage.py collectstatic --settings=config.settings.build --noinput
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "2", "--timeout", "90", "--max-requests", "1000", "--max-requests-jitter", "100"]

FROM nginx:1.28-alpine AS edge
COPY --chmod=644 deploy/edge.conf /etc/nginx/conf.d/default.conf
COPY --from=app /app/static /srv/static

FROM app AS web
