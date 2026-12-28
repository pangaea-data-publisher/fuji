# syntax=docker/dockerfile:1.5
# Note: At the moment only Python 3.13 is supported
FROM python:3.13-slim

WORKDIR /usr/src/app

ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1

COPY README.md pyproject.toml ./
COPY fuji_server ./fuji_server
RUN pip install --no-cache-dir .

# libatomic1 is required by the Node.js binary bundled with Playwright
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && python3 -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

# Docker doesn't like 'localhost'
RUN sed -i "s|localhost|0.0.0.0 |g" ./fuji_server/config/server.ini

EXPOSE 1071

ENV PYTHONPATH "${PYTHONPATH}:/usr/src/app/"

ENTRYPOINT ["python3"]

CMD ["-m", "fuji_server", "-c", "/usr/src/app/fuji_server/config/server.ini"]
