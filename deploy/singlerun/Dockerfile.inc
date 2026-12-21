# (C) Copyright 2026, by Ross Richardson
# Optional UK SingleRun worker. Inherit the model CMD and keep results on the session quota.
# @author ross richardson
USER root
# The runtime uses a numeric UID and GID without a corresponding named account.
RUN apt-get update && apt-get install -y --no-install-recommends python3 libstdc++6 \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -m 0700 /app/.simpaths-visualiser \
    && chown 10001:10001 /app/.simpaths-visualiser
COPY --chown=0:0 worker/ /opt/simpaths-visualiser/
RUN chmod -R a+rX,a-w /opt/simpaths-visualiser && chmod 0555 /opt/simpaths-visualiser/node
ENV SIMPATHS_VISUALISER_HOME=/opt/simpaths-visualiser
ENV PATH="/opt/simpaths-visualiser:${PATH}"
USER 10001:10001
RUN test "$(stat -c '%u:%g:%a' /app/.simpaths-visualiser)" = 10001:10001:700 \
    && test -w /app/.simpaths-visualiser && test ! -w "$SIMPATHS_VISUALISER_HOME" \
    && test "$(node --version)" = v22.23.1 \
    && python3 -I -B -S -c 'import os,sys; sys.path.insert(0,os.environ["SIMPATHS_VISUALISER_HOME"]); import prepare,read; prepare.verify_calculator(prepare.HOME); from jasmine_web.batch import aggregate_sections,aggregate_limits,visualiser'
