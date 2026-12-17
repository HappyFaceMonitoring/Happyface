#!/usr/bin/env sh
set -e

# 1) wait for postgres
if [ "$DB_NAME" = "postgres" ]; then
    echo "Waiting for postgres..."
    while ! nc -z $DB_HOST $DB_PORT; do sleep 0.1; done
    echo "PostgreSQL started"
fi

export PYTHONPATH='/app/Happyface4:/app/HF4-Analyses'

# 2) restore vendor files if missing (dev volumes overwrite them)
if [ ! -d /app/Happyface4/Happyface4/static/vendor ]; then
  cp -r /app/vendor_backup /app/Happyface4/Happyface4/static/vendor
fi

# 3) Django init — collectstatic in copy mode so the volume is self-contained
cd Happyface4
echo "Migrate changes to the DB"
python ./manage.py migrate --noinput
echo "Collect static files"
python ./manage.py collectstatic --noinput        # copy mode: volume must be self-contained
echo "Create API user"
python ./manage.py create_api_user --username-env HF4_API_USER --password-env HF4_API_PASS
python ./manage.py create_api_user --username-env HF4_API_USER2 --password-env HF4_API_PASS2

# 4) log dir and file permissions for the app user
chmod 777 /app/logging
touch /app/logging/logfile
chmod 666 /app/logging/logfile

# 5) gunicorn as PID 1 — exec prevents the shell from remaining PID 1 and
#    swallowing docker stop's SIGTERM; gunicorn then receives it directly.
#    Flags mirror the CI --check-config guard (config/gunicorn.conf.py keys).
cd ..
echo "Start gunicorn $(if [ "$DEBUG" = "True" ]; then echo "(with --reload, DEBUG=$DEBUG)"; fi)"
exec gunicorn Happyface4.wsgi $(if [ "$DEBUG" = "True" ]; then echo "--reload"; fi) \
    -w 2 -c gunicorn.conf.py -b unix:/app/run/gunicorn.sock --umask 0000 -t 90 --user app
