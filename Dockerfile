# Application image based on Alpine with nginx available for the standalone fallback
FROM nginx:alpine

# Install build dependencies
RUN apk add --no-cache --virtual build-deps \
  ca-certificates g++ gcc linux-headers musl-dev \
  jpeg-dev zlib-dev libpng-dev python3-dev \
  build-base curl-dev

# Needed for pycurl
ENV PYCURL_SSL_LIBRARY=openssl

# install python3, pip and postgresql
RUN apk add --no-cache python3 jpeg libpng postgresql-dev bash libxml2-dev libxslt-dev libcurl openssl\
  && rm /usr/lib/python*/EXTERNALLY-MANAGED \
  && python3 -m ensurepip \
  && rm -r /usr/lib/python*/ensurepip \
  && python3 -m pip install --upgrade pip wheel setuptools && \
  if [ ! -e /usr/bin/pip ]; then ln -s pip3 /usr/bin/pip ; fi && \
  if [[ ! -e /usr/bin/python ]]; then ln -sf /usr/bin/python3 /usr/bin/python; fi && \
  rm -r /root/.cache

# Check basic python setup
RUN python3 -m pip list

# Need to update python3 main packages again, since overwritten
RUN python3 -m pip install --upgrade pip wheel setuptools
RUN python3 -m pip list

# change the directory
WORKDIR /app

# copy Happyface core and analyses to image
COPY Happyface4 /app/Happyface4
COPY HF4-Analyses /app/HF4-Analyses

# copy requirements.txt to server image
COPY config/requirements.txt /app/requirements.txt

# install all listed python packages
RUN python3 -m pip install -r requirements.txt
RUN find HF4-Analyses -name "requirement*" -type f -exec python3 -m pip install -r {} ';'
RUN apk del build-deps

# Check final python setup
RUN python3 -m pip list

# Install Node.js and front-end dependencies
RUN apk add --no-cache nodejs npm
COPY package.json /app/package.json
COPY package-lock.json /app/package-lock.json
RUN cd /app && npm ci --omit=dev

# Copy vendor JS files from node_modules to static directory
RUN mkdir -p /app/Happyface4/Happyface4/static/vendor/js /app/Happyface4/Happyface4/static/vendor/css
RUN cp /app/node_modules/jquery/dist/jquery.min.js /app/Happyface4/Happyface4/static/vendor/js/jquery.min.js
RUN cp /app/node_modules/bootstrap/dist/js/bootstrap.bundle.min.js /app/Happyface4/Happyface4/static/vendor/js/bootstrap.bundle.min.js
RUN cp /app/node_modules/bootstrap/dist/js/bootstrap.bundle.min.js.map /app/Happyface4/Happyface4/static/vendor/js/bootstrap.bundle.min.js.map
RUN cp /app/node_modules/d3/dist/d3.min.js /app/Happyface4/Happyface4/static/vendor/js/d3.min.js
RUN cp /app/node_modules/chart.js/dist/chart.umd.min.js /app/Happyface4/Happyface4/static/vendor/js/chart.min.js
RUN cp /app/node_modules/chartjs-adapter-date-fns/dist/chartjs-adapter-date-fns.bundle.min.js /app/Happyface4/Happyface4/static/vendor/js/chartjs-adapter-date-fns.bundle.min.js
RUN cp /app/node_modules/datatables.net-bs5/js/dataTables.bootstrap5.min.js /app/Happyface4/Happyface4/static/vendor/js/dataTables.bootstrap5.min.js
RUN cp /app/node_modules/datatables.net/js/dataTables.min.js /app/Happyface4/Happyface4/static/vendor/js/jquery.dataTables.min.js
RUN cp /app/node_modules/datatables.net-responsive/js/dataTables.responsive.min.js /app/Happyface4/Happyface4/static/vendor/js/dataTables.responsive.min.js
RUN cp /app/node_modules/datatables.net-responsive-bs5/js/responsive.bootstrap5.min.js /app/Happyface4/Happyface4/static/vendor/js/responsive.bootstrap5.min.js
RUN cp /app/node_modules/bootstrap-select/dist/js/bootstrap-select.min.js /app/Happyface4/Happyface4/static/vendor/js/bootstrap-select.min.js

# Copy vendor CSS files from node_modules to static directory
RUN cp /app/node_modules/bootstrap/dist/css/bootstrap.min.css /app/Happyface4/Happyface4/static/vendor/css/bootstrap.min.css
RUN cp /app/node_modules/bootstrap/dist/css/bootstrap.min.css.map /app/Happyface4/Happyface4/static/vendor/css/bootstrap.min.css.map
RUN cp /app/node_modules/datatables.net-bs5/css/dataTables.bootstrap5.min.css /app/Happyface4/Happyface4/static/vendor/css/dataTables.bootstrap5.min.css
RUN cp /app/node_modules/datatables.net-responsive-bs5/css/responsive.bootstrap5.min.css /app/Happyface4/Happyface4/static/vendor/css/responsive.bootstrap5.min.css
RUN cp /app/node_modules/bootstrap-select/dist/css/bootstrap-select.min.css /app/Happyface4/Happyface4/static/vendor/css/bootstrap-select.min.css
RUN cp -r /app/node_modules/bootstrap-icons/font /app/Happyface4/Happyface4/static/vendor/css/bootstrap-icons

# Clean up node_modules and npm to reduce image size
RUN rm -rf /app/node_modules /app/package.json /app/package-lock.json /root/.npm

# Download jquery.timepicker (not available on npm, only on GitHub)
# Pinned to tag 1.14.1 from jonthornton/jquery-timepicker
RUN curl -sL https://raw.githubusercontent.com/jonthornton/jquery-timepicker/1.14.1/jquery.timepicker.min.js \
      -o /app/Happyface4/Happyface4/static/vendor/js/jquery.timepicker.min.js
RUN curl -sL https://raw.githubusercontent.com/jonthornton/jquery-timepicker/1.14.1/jquery.timepicker.min.css \
      -o /app/Happyface4/Happyface4/static/vendor/css/jquery.timepicker.min.css

# Keep a backup of vendor files for dev mode (volume mount overwrites /app/Happyface4)
RUN cp -r /app/Happyface4/Happyface4/static/vendor /app/vendor_backup

# install CERN GRID CA certificates
# Append to system CA bundle, cert.pem symlink, and certifi's bundle
# (Python requests uses certifi by default, not the system CA bundle)
RUN curl -fsSL https://ca.cern.ch/cafiles/certificates/CERN%20Grid%20Certification%20Authority\(1\).crt | openssl x509 -outform PEM >> /etc/ssl/certs/ca-certificates.crt
RUN curl -fsSL https://ca.cern.ch/cafiles/certificates/CERN%20Root%20Certification%20Authority%202.crt | openssl x509 -outform PEM >> /etc/ssl/certs/ca-certificates.crt
RUN CERITFI_BUNDLE=$(python3 -c "import certifi; print(certifi.where())") && \
    curl -fsSL https://ca.cern.ch/cafiles/certificates/CERN%20Grid%20Certification%20Authority\(1\).crt | openssl x509 -outform PEM >> "$CERITFI_BUNDLE" && \
    curl -fsSL https://ca.cern.ch/cafiles/certificates/CERN%20Root%20Certification%20Authority%202.crt | openssl x509 -outform PEM >> "$CERITFI_BUNDLE"

# copy files and folders needed by this application
COPY config/gunicorn.conf.py /app/gunicorn.conf.py
COPY config/rucio.cfg /app/rucio.cfg
COPY config/nginx.conf /etc/nginx/nginx.conf.template
COPY config/error_pages/500.html /app/error_pages/500.html
COPY scripts/startup.sh /app/startup.sh
RUN chmod +x /app/startup.sh
# STOPSIGNAL SIGTERM — EXPLICIT: FROM nginx:alpine inherits STOPSIGNAL SIGQUIT
# (the nginx base image's stop convention). The getDataRoutine handles only
# SIGINT/SIGTERM, and PID 1 of a PID namespace ignores default-disposition
# signals, so a SIGQUIT stop would burn the whole stop_grace_period and end in
# SIGKILL. Compose stop_signal keys are the operative override per service;
# this image default keeps bare-docker runs sane too.
STOPSIGNAL SIGTERM
# Split entrypoints: the compose entrypoint: override picks which script runs
# (web -> startup-web.sh, getData -> startup-getdata.sh); the image CMD stays
# /app/startup.sh as the bare-image fallback (the monolith). mkdir -p /app/run
# makes the shared-socket directory explicit with known ownership in this image.
COPY scripts/startup-web.sh /app/startup-web.sh
COPY scripts/startup-getdata.sh /app/startup-getdata.sh
RUN chmod +x /app/startup-web.sh /app/startup-getdata.sh \
    && mkdir -p /app/run
RUN mkdir -p /app/logging

# Create non-root user for gunicorn/Django process
RUN addgroup -S app && adduser -S -G app app
# Add nobody (nginx worker user) to app group so it can access gunicorn socket
RUN addgroup nobody app
RUN chown app:app /app

# execute the startup script which loads nginx and runs some django commands
CMD /app/startup.sh
