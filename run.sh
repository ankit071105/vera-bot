#!/usr/bin/env bash
# Local run. Set your key first:  export GROQ_API_KEY=gsk_...
export LLM_PROVIDER=${LLM_PROVIDER:-groq}
uvicorn bot:app --host 0.0.0.0 --port 8080
