# Node version policy

Invented policy for the example repositories in this corpus.

## Supported versions

We build on the current long-term-support release and nothing older. Hosts that
still carry the previous release are expected to install the supported one
alongside it rather than downgrade the project.

## Switching versions with nvm

Use the version manager to install and select a release per shell. Installing a
release also makes it the active one in that shell, so the next install command
runs under it without any further step.

## The engines field

The engines field in the package metadata records the supported range. The
package manager treats a mismatch as a hard error rather than a warning, which
is deliberate: it is cheaper to fail at install time than to debug a build that
only breaks on one developer's machine.
