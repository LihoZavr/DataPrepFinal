FROM apache/airflow:2.10.5-python3.12

# Playwright's bundled Node driver needs libatomic.
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*

USER airflow
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# System libraries for Chromium (root), then the browser itself (airflow user).
USER root
RUN /home/airflow/.local/bin/playwright install-deps chromium \
    && rm -rf /var/lib/apt/lists/*
USER airflow
RUN python -m playwright install chromium
