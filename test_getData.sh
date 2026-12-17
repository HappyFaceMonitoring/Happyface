#!/usr/bin/env sh
# Manual development helper run from any directory.
# Checks migrations, applies them, and performs one collection pass against
# the configured environment.
set -eu
cd "$(dirname "$0")/Happyface4"
python3 manage.py makemigrations --check --dry-run
python3 manage.py migrate
python3 manage.py getData
