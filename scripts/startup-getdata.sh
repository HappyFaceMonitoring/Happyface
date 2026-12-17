#!/usr/bin/env sh
set -e

# wait for postgres (same guard as web; getData's ORM writes need it)
if [ "$DB_NAME" = "postgres" ]; then
    echo "Waiting for postgres..."
    while ! nc -z $DB_HOST $DB_PORT; do sleep 0.1; done
fi

export PYTHONPATH='/app/Happyface4:/app/HF4-Analyses'

# exec: python is PID 1, so SIGTERM lands in the routine's handler
cd Happyface4
exec python ./manage.py getDataRoutine
