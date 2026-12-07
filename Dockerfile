# Development image. Production release gates are documented in docs/limitations.md.
FROM python:3.14-slim@sha256:fbecd461fc72d21b2143c6eaba25143738079154a6d0ea3da3aec724f50eed4a AS build
WORKDIR /build
COPY requirements.lock ./
RUN python -m pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.lock

FROM python:3.14-slim@sha256:fbecd461fc72d21b2143c6eaba25143738079154a6d0ea3da3aec724f50eed4a
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=build /wheels /wheels
COPY requirements.lock ./
RUN python -m pip install --no-cache-dir --no-index --find-links=/wheels -r requirements.lock \
    && rm -rf /wheels \
    && useradd --create-home --uid 10001 appuser
COPY app ./app
COPY manage.py ./
RUN mkdir -p /app/var/private /app/staticfiles && chown -R appuser:appuser /app/var /app/staticfiles
USER appuser
RUN python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["uvicorn", "app.config.asgi:application", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

