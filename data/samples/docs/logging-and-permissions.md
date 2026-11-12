# Log directories and permissions

Invented conventions for the example hosts in this corpus.

## Standard locations

Every service writes under the system log directory in a folder named after the
service. Nothing writes to a home directory, so a host can be rebuilt without
hunting for stray logs.

## Ownership and groups

A service's log folder is owned by the user the service runs as and belongs to
the shared log-reading group. The service user needs write access because the
process opens its own files; the group exists so an operator can read them
without privileges.

## Rotation

Rotation is daily with two weeks kept and compression on everything older than a
day. Rotation recreates the file with the same owner and group, which is the
whole reason the ownership convention matters.

## After a manual cleanup

Deleting a log folder by hand and letting the service recreate it does not work:
the folder comes back owned by whoever ran the delete, usually root, and the
service then cannot open its own error log. Recreate the folder with the service
user and the log group, or restore the ownership before restarting.
