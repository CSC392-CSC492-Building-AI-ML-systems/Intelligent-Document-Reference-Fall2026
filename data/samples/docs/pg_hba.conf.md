# pg_hba.conf reference

How the host-based authentication file is read, written for the invented example
cluster used by the retrieval eval.

## Line format

Each line is a rule: connection type, database, user, optional address, then the
authentication method. The first rule that matches a connection wins, so order
matters and a broad rule near the top hides everything below it.

## Authentication methods

`trust` accepts the connection with no check at all and belongs nowhere outside
a throwaway container. `peer` compares the operating-system user that opened the
socket with the database role being requested. `scram-sha-256` asks for a
password and is the method the application roles use.

## Local socket connections and peer authentication

A fresh cluster ships with `local all all peer`. That works for an
administrator logged in under the matching system account and fails for a
service account: the connection is refused with `Peer authentication failed`
because no operating-system user of that name opened the socket. Switch the
local line to `scram-sha-256` so the role authenticates with its password
instead.

## Applying a change

The file is read at startup and on reload. A reload is enough and keeps existing
sessions alive; a restart is not needed and should not be used on a busy
cluster.
