# Incident 2026-09-28: the app could not log in to appdb

Invented incident report for the retrieval eval corpus.

## Summary

After the application database was created, the application role could not open
a local connection. No data was lost and no request was served incorrectly; the
deployment was simply blocked for about fifteen minutes.

## Timeline

A privilege grant was issued against the database before the database existed
and failed. The database was created, the grant was reissued and succeeded. The
first connection attempt as the application role was then refused.

## Root cause

Two unrelated mistakes. The grant ran early because the ordering in the setup
notes put it before the create step. The refused connection was the cluster's
default host-based authentication rule for local sockets, which compares the
operating-system user with the requested role and therefore rejects a service
account.

## What we changed

The local rule was changed to password authentication and the cluster was
reloaded, after which the application role connected. The setup notes were
reordered so the database is created before any grant.

## Follow-up actions

Keep the create-then-grant order in the setup notes. Treat the default local
authentication rule as something every new cluster must be changed away from
before an application is pointed at it.
