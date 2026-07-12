#!/bin/bash
export HOME=/Users/brownjeon
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd /Users/brownjeon/NFS/homes/brownjeon/project/home-m4-api
exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
