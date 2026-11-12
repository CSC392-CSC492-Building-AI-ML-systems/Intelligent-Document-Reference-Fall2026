# Install Postgres for the app

Invented setup notes for the application database used by the retrieval eval.

## Install the server packages

Install the distribution's server package. The package starts a cluster on the
default port and creates the administrative role, so nothing else is needed
before you can connect as the administrator.

## Create the app role

Create a role with login rights for the application, then set its password. The
password itself never belongs in a runbook, a session transcript or the search
index; take it from the secret manager at deploy time.

## Create the database

Create the database with the app role as its owner. Do this before any grant:
running a grant against a database that does not exist yet fails with
`database "appdb" does not exist`, and the grant is simply not applied.

## Grant schema privileges

Grant the app role full rights on the public schema of its own database. Owning
the database is not the same as owning the schema, so this step is still
required on current releases.

## Connect as the app role

Finish by connecting as the application role and running a trivial query. If the
connection is refused with a peer authentication error, the host-based
authentication rules still expect the operating-system user to match; see the
pg_hba reference, change the local line and reload.
