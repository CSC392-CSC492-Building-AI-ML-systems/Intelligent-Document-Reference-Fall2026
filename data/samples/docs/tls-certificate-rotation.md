# Rotating TLS certificates

Invented procedure for the example web tier.

## Where certificates live

Public certificates sit in the certificates directory and private material in
the private directory, which only the administrator can read. The site
configuration names both files explicitly rather than following a symlink, so a
rotation touches the configuration unless you reuse the filenames.

## Rotation steps

Copy the new certificate and its private material to the host, point the site
configuration at the new filenames, run the configuration test, and only then
reload. Keep the previous files on disk until the new certificate has served
traffic for a day.

## Verifying the new certificate

Request the site over TLS and read back the subject and the expiry. A reload
that succeeded does not prove the right certificate is being served, because an
unchanged filename with stale contents reloads happily.

## Common mistakes

Reusing a filename but forgetting to reload leaves the old certificate serving.
Pointing the configuration at the private directory for the public certificate
makes the configuration test fail with a load error. Rotating the public
certificate without its matching private material fails the same way.
