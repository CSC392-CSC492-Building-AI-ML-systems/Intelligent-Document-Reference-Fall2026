# The shells the SYNTHETIC step recordings are typed into (KAN-153). Nothing here ships with AutoDocs:
# the image only records made-up sessions. Three bash versions come from the official bash images
# (bash 5.1 turned bracketed paste on by default, so 4.4 and 5.0 print prompts differently from 5.2).
FROM bash:4.4 AS bash44
FROM bash:5.0 AS bash50
FROM bash:5.2 AS bash52

FROM python:3.11-alpine
RUN apk add --no-cache zsh less git
COPY --from=bash44 /usr/local/bin/bash /opt/bash-4.4/bash
COPY --from=bash50 /usr/local/bin/bash /opt/bash-5.0/bash
COPY --from=bash52 /usr/local/bin/bash /opt/bash-5.2/bash
RUN adduser -D dev
USER dev
WORKDIR /home/dev
