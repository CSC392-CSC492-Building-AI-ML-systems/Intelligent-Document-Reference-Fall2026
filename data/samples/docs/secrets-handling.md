# Handling secrets in captured sessions

Invented policy for the retrieval eval corpus. It describes what is removed; it
contains no real or example credential of any kind.

## What counts as a secret

Anything that would let someone act as a person or a service: passwords typed at
a prompt or passed on a command line, API tokens, private key material, and
database connection strings that embed a password. Hostnames and usernames on
their own are not secrets under this policy.

## How capture redacts them

The capture layer rewrites the value in place before anything is written to
disk, leaving a placeholder that records only what kind of value was removed.
The redaction happens in the capture process, so an unredacted transcript never
exists on disk at all.

## What never gets indexed

An event tagged as carrying a secret is dropped before the index sees it, so no
query and no filter can return it. It is also excluded from runbooks and from
every evaluation set, which is why the retrieval eval asserts that no
secret-tagged event id appears as an expected answer.
