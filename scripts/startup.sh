#!/usr/bin/env sh
set -e

# Wait till postgres container started.
if [ "$DB_NAME" = "postgres" ]
then
    echo "Waiting for postgres..."

    while ! nc -z $DB_HOST $DB_PORT; do
      sleep 0.1
    done

    echo "PostgreSQL started"
fi

# Export additional PYTHONPATHS where python modules for django
export PYTHONPATH='/app/Happyface4:/app/HF4-Analyses'

# Restore vendor files if missing (dev mode with volume mount overwrites /app/Happyface4)
# Must run BEFORE collectstatic so symlinks are created for vendor files
if [ ! -d /app/Happyface4/Happyface4/static/vendor ]; then
  cp -r /app/vendor_backup /app/Happyface4/Happyface4/static/vendor
fi

# Migrate the django db and collect static files.
cd Happyface4
echo "Migrate changes to the DB"
python ./manage.py migrate --noinput
echo "Collect static files"
python ./manage.py collectstatic --noinput --link
echo "Create API user"
python ./manage.py create_api_user --username-env HF4_API_USER --password-env HF4_API_PASS
python ./manage.py create_api_user --username-env HF4_API_USER2 --password-env HF4_API_PASS2

# Replace $HF4_HOSTS environment variable in nginx.conf file with their values.
echo "Prepare nginx"
sed "s/\$HF4_HOSTS/${HF4_HOSTS}/g" /etc/nginx/nginx.conf.template > /etc/nginx/nginx.conf

# Ensure log directory and files are writable by the app user
chmod 777 /app/logging
touch /app/logging/logfile
chmod 666 /app/logging/logfile

# Start Nginx.
echo "Start nginx"
nginx

# Start background job to run getData regularly
echo "start background routines"
cd ..
nohup python Happyface4/manage.py getDataRoutine &

# Start gunicorn.
echo "Start gunicorn $(if [ "$DEBUG" = "True" ]; then echo "(with \"--reload\" as DEBUG=$DEBUG)"; fi) "
gunicorn Happyface4.wsgi $(if [ "$DEBUG" = "True" ]; then echo "--reload"; fi) -w 2 -c gunicorn.conf.py -b unix:/app/gunicorn.sock --umask 0000 -t 90 --user app # --pythonpath '/app/Happyface4:/app/HF4-Analyses'#--access-logfile "-" --log-level 'debug'
