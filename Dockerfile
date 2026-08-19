FROM python:3.11-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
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


RUN curl -fsSL https://ollama.com/install.sh | sh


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
COPY .streamlit /root/.streamlit
COPY entrypoint.sh .
RUN dos2unix entrypoint.sh && chmod +x entrypoint.sh

ENV OLLAMA_MODEL=granite4.1:30b
ENV OLLAMA_SELECTOR_MODEL=granite4.1:3b
ENV OLLAMA_MODELS=/root/.ollama/models



EXPOSE 8501 11434

ENTRYPOINT ["./entrypoint.sh"]