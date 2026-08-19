#!/bin/bash
cd "$(dirname "$0")"
export FLASK_APP=app.py
python3 -c "from app import init_db; init_db()"
exec python3 app.py
