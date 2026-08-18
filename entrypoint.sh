#!/bin/bash
set -e

############################################################
# Ollama runtime tuning — set BEFORE `ollama serve` starts
############################################################

export OLLAMA_KEEP_ALIVE="${OLLAMA_KEEP_ALIVE:--1}"        # never idle-unload either model
export OLLAMA_FLASH_ATTENTION="${OLLAMA_FLASH_ATTENTION:-1}"  # force flash attn on (log showed "auto")
export OLLAMA_MAX_LOADED_MODELS="${OLLAMA_MAX_LOADED_MODELS:-2}"  # 2: main 27B agent + qwen2.5:7b-instruct selector, both resident
export OLLAMA_NUM_PARALLEL="${OLLAMA_NUM_PARALLEL:-1}"      # matches your actual single-slot usage pattern

############################################################
# Start Ollama
############################################################

echo "======================================"
echo "Starting Ollama..."
echo "======================================"

ollama serve &
OLLAMA_PID=$!

echo "Waiting for Ollama..."

until curl -s http://127.0.0.1:11434/api/tags >/dev/null 2>&1
do
    sleep 1
done

echo "Ollama is ready."

############################################################
# Pull models if not already present
#
# No persistent volume by design — this will re-download both
# models on every fresh container start. That's an accepted,
# expected cost.
############################################################

MODEL="${OLLAMA_MODEL:-granite4.1:30b}"
SELECTOR_MODEL="${OLLAMA_SELECTOR_MODEL:-granite4.1:3b}"

for m in "$MODEL" "$SELECTOR_MODEL"; do
    if ! ollama list | awk '{print $1}' | grep -Fxq "$m"; then
        echo "Downloading model: $m"
        ollama pull "$m"
    else
        echo "Model already exists: $m"
    fi
done


echo "======================================"
echo "Warming up models..."
echo "======================================"

for m in "$MODEL" "$SELECTOR_MODEL"; do
    echo "Warming: $m"
    curl -s http://127.0.0.1:11434/api/chat \
        -d "{\"model\": \"$m\", \"messages\": [{\"role\": \"user\", \"content\": \"hi\"}], \"think\": false, \"keep_alive\": -1}" \
        >/dev/null
done

echo "Both models warm and resident in VRAM."

############################################################
# Start Streamlit
############################################################

echo "======================================"
echo "Starting Streamlit..."
echo "======================================"

exec streamlit run app.py