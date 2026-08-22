FROM python:3.11-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    build-essential \
    default-libmysqlclient-dev \
    pkg-config \
    proxychains4 \
    procps \
    zstd \
    iproute2 \
    iputils-ping \
    dos2unix \
    && rm -rf /var/lib/apt/lists/*


WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY agno_agent.py .
COPY glossary_tools.py .
COPY column_glossary.json .
COPY instructions.py .
COPY logging_config.py .
COPY db.py .
COPY app.py .
COPY table_selector.py .
COPY selection.py .
COPY literal_lookup.py .
COPY sql_policy.py .
COPY observability.py .
COPY guardrails_runtime.py .
COPY pipeline.py .
COPY guardrails ./guardrails
COPY .streamlit /root/.streamlit
COPY entrypoint.sh .
RUN dos2unix entrypoint.sh && chmod +x entrypoint.sh

ENV OPENAI_PLANNER_MODEL=gpt-5.4-mini
ENV OPENAI_SELECTOR_MODEL=gpt-5.4-nano
ENV OPENAI_GUARDRAIL_MODEL=gpt-5.4-nano

EXPOSE 8501

ENTRYPOINT ["./entrypoint.sh"]
