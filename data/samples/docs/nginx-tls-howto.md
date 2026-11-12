# Deploy nginx with TLS

The web tier terminates TLS in nginx. This runbook is the invented example used
by the retrieval eval; the hosts, paths and certificate names are not real.

## Install nginx

Install from the distribution packages so unattended upgrades keep it patched.
After the install, confirm the unit came up before changing any configuration.

## Add the TLS server block

Edit the default site under `sites-available` and add a `listen 443 ssl`
directive next to the plain `listen 80` lines. Keep both listeners while you
migrate, then drop port 80 to a redirect once the certificate is trusted.

## Certificate and key paths

The public certificate lives in the certificates directory and the private key
in the private directory. Spell both paths exactly: nginx fails its
configuration test with `cannot load certificate` when the file is missing, and
a single transposed letter in the filename looks identical at a glance.

## Test the configuration

Always run the configuration test before reloading. A failed test means the
running process is untouched, which is what you want: the old configuration
keeps serving while you fix the new one.

## Restart and check the log directory

Restart the service last. If the restart fails with no obvious configuration
error, look at the journal: nginx needs write access to its own log directory,
and a manual cleanup that recreates that directory as root leaves it unwritable.
