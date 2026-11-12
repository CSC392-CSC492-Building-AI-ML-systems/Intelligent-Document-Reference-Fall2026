# syntax=docker/dockerfile:1
# Acceptance sandbox procedure: generated from recorded terminal sessions (python -m generate dockerfile). Review before building.
FROM ubuntu:24.04
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]
ARG HOST_1
RUN apt-get update && apt-get install -y --no-install-recommends patch && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/app
COPY . .
# Step 1: Move the service to port 8080.  [s_acceptance_sandbox#f1]
RUN <<AUTODOCS_PATCH_EOF patch --forward -p1 -d /srv/app
--- a/app.cfg
+++ b/app.cfg
@@ -1,3 +1,3 @@
 name = demo
-price = \$5 \`not a command\`
-port = 80
+price = \$6 \`not a command\`
+port = 8080
AUTODOCS_PATCH_EOF
# Step 2: The start script reads GREETING.  [s_acceptance_sandbox#c2]
ENV GREETING=hello
# Step 3  [s_acceptance_sandbox#c3]
RUN mkdir -p out && echo "$GREETING from $(pwd)" > out/msg.txt
# Step 4: Record the upstream host (scrubbed).  [s_acceptance_sandbox#c4]
RUN echo "${HOST_1}" > out/host.txt
# Step 5  [s_acceptance_sandbox#c5]
# not available in containers: systemctl reload app
# Step 6  [s_acceptance_sandbox#c6]
# interactive, not automated: vim app.cfg
# Step 7  [s_acceptance_sandbox#c7]
# verification against a running service, see HEALTHCHECK idea: curl -sf http://localhost:8080/health
