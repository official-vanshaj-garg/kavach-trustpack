# Setup Guide

> [!IMPORTANT]
> **Status:** Pending environment and dependency installation.
> In Stage 1 (Repository Foundation), no dependencies, virtual environments, Vite scaffolding, Cedar binaries, Ollama runtimes, or model weights have been installed.

## Planned Future Setup Steps (Not Yet Executable)

Once the team approves the Stage 1 foundation and begins environment provisioning on feature branches, setup will cover:

1. **Configuration:**
   - Copy `.env.example` to `.env` (never commit `.env`).
2. **Backend Environment (Pending):**
   - Provision Python 3.12 virtual environment (`.venv/`, excluded by `.gitignore`).
   - Install backend and test dependencies (`FastAPI`, `Uvicorn`, `Pydantic v2`, `pydantic-settings`, `cryptography`, `argon2-cffi`, `python-multipart`, `httpx`, `pytest`, `pytest-cov`) and generate `requirements.lock` after verification.
3. **AWS Cedar CLI (Pending):**
   - Install and verify the AWS Cedar CLI (`cedar`) binary matching `KAVACH_CEDAR_BIN`.
4. **Local AI Runtime & Models (Pending):**
   - Install Ollama bound to `127.0.0.1:11434`.
   - Pull `gemma4:e2b` (and `gemma3:1b` as fallback).
5. **Frontend Environment (Pending):**
   - Verify Node.js 22 LTS compatibility, initialize Vite + React + TypeScript in `frontend/`, install dependencies (`lucide-react`), and commit `package-lock.json` after verification.
6. **Local Runtime Directories (Pending):**
   - Initialize `data/` (gitignored) for SQLite storage and local trusted publisher registry during runtime setup.

Detailed, verified commands will be added here only after each dependency and tool is actually installed and tested.
