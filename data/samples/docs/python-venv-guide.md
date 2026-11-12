# Python virtual environments

Conventions for the invented example services in this corpus.

## Why every service gets one

Each service pins its own dependency versions, and two services on the same host
will disagree sooner or later. A per-service environment keeps that disagreement
harmless and makes the dependency set reproducible from the requirements file
alone.

## Debian and Ubuntu need python3-venv

The Debian family splits the standard library: the module that bootstraps a new
environment is packaged separately. Without it, creating an environment stops
with a message that the environment was not created successfully because
ensurepip is not available, and suggests the package to install. Install the
matching version package and try again.

## Create and activate

Create the environment inside the service directory and activate it in the shell
you are working in. Activation only affects that shell; a new terminal starts
outside the environment again.

## Install the requirements

Install from the requirements file so the pinned versions are respected. Some
pins are only published on a vendor index rather than the public one, in which
case the install needs that index passed as an extra index; see the CPU wheel
notes.
