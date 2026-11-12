# New engineer onboarding

Invented checklist for the example team in this corpus.

## Accounts and access

Ask your lead for the ticket tracker, the package registry and read access to
the deployment hosts. Nothing on this list needs production credentials in week
one.

## Local toolchain

Install the supported Node release, a Python interpreter matching the services
you will touch, and the database client. Each service directory then creates its
own virtual environment; there is no shared one.

## Your first docs build

Clone the docs site, install its dependencies and run the build. If the install
is rejected over the Node release, fix the release rather than the project
metadata.

## Where the runbooks live

Every operational procedure lives in the runbook index in this folder. Incident
reports sit beside it and are named by date, so the index and the reports read
together.
