#!/bin/sh
set -eu

if [ -z "${OPENAI_API_KEY:-}" ]; then
    echo "OPENAI_API_KEY is required." >&2
    exit 1
fi

exec streamlit run app.py
