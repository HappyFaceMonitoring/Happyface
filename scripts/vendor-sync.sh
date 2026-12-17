#!/usr/bin/env sh
# Regenerate the dev static/vendor/ tree from the locked npm dependencies.
#
# Why: the dev compose bind-mounts ./Happyface4 over the image, so dev serves
# the UNTRACKED working-tree vendor/ copy instead of the image-generated one.
# The dev web service runs scripts/startup-web.sh (the image monolith fallback
# is scripts/startup.sh); both only restore /app/vendor_backup when the dir is
# MISSING — a stale copy silently wins. npm vendor assets are therefore
# refreshed with this script (scripts/vendor-sync.sh), not only by rebuilding
# the image. It makes dev byte-identical to prod: same package-lock.json, same
# copy list as the Dockerfile.
#
# Rule: run this after ANY package.json / package-lock.json bump, before
# verifying anything on dev. Source of truth = package-lock.json; the vendor
# dir is a build artifact (gitignored) and must never be committed or edited.
set -e
cd "$(dirname "$0")/.."

echo "==> npm ci (locked dependency tree)"
npm ci --omit=dev

V=Happyface4/Happyface4/static/vendor
mkdir -p "$V/js" "$V/css"

echo "==> copying vendor JS (mirrors Dockerfile)"
cp node_modules/jquery/dist/jquery.min.js "$V/js/jquery.min.js"
cp node_modules/bootstrap/dist/js/bootstrap.bundle.min.js "$V/js/bootstrap.bundle.min.js"
cp node_modules/bootstrap/dist/js/bootstrap.bundle.min.js.map "$V/js/bootstrap.bundle.min.js.map"
cp node_modules/d3/dist/d3.min.js "$V/js/d3.min.js"
cp node_modules/chart.js/dist/chart.umd.min.js "$V/js/chart.min.js"
cp node_modules/chartjs-adapter-date-fns/dist/chartjs-adapter-date-fns.bundle.min.js "$V/js/chartjs-adapter-date-fns.bundle.min.js"
cp node_modules/datatables.net-bs5/js/dataTables.bootstrap5.min.js "$V/js/dataTables.bootstrap5.min.js"
cp node_modules/datatables.net/js/dataTables.min.js "$V/js/jquery.dataTables.min.js"
cp node_modules/datatables.net-responsive/js/dataTables.responsive.min.js "$V/js/dataTables.responsive.min.js"
cp node_modules/datatables.net-responsive-bs5/js/responsive.bootstrap5.min.js "$V/js/responsive.bootstrap5.min.js"
cp node_modules/bootstrap-select/dist/js/bootstrap-select.min.js "$V/js/bootstrap-select.min.js"

echo "==> copying vendor CSS (mirrors Dockerfile)"
cp node_modules/bootstrap/dist/css/bootstrap.min.css "$V/css/bootstrap.min.css"
cp node_modules/bootstrap/dist/css/bootstrap.min.css.map "$V/css/bootstrap.min.css.map"
cp node_modules/datatables.net-bs5/css/dataTables.bootstrap5.min.css "$V/css/dataTables.bootstrap5.min.css"
cp node_modules/datatables.net-responsive-bs5/css/responsive.bootstrap5.min.css "$V/css/responsive.bootstrap5.min.css"
cp node_modules/bootstrap-select/dist/css/bootstrap-select.min.css "$V/css/bootstrap-select.min.css"
cp -r node_modules/bootstrap-icons/font "$V/css/bootstrap-icons"

echo "==> jquery.timepicker (pinned tag 1.14.1, not on npm)"
curl -fsSL https://raw.githubusercontent.com/jonthornton/jquery-timepicker/1.14.1/jquery.timepicker.min.js \
  -o "$V/js/jquery.timepicker.min.js"
curl -fsSL https://raw.githubusercontent.com/jonthornton/jquery-timepicker/1.14.1/jquery.timepicker.min.css \
  -o "$V/css/jquery.timepicker.min.css"

echo "==> cleaning node_modules"
rm -rf node_modules

echo "vendor synced from package-lock.json — dev now matches the prod image build."
