# Installing CPU-only torch

Why the search service pins a CPU build, in the invented example corpus.

## Why the plain index fails

The public package index publishes the default builds of torch under plain
version numbers. Builds with a local version suffix, such as the CPU-only
build, are never uploaded there. Asking the public index for one fails with
`No matching distribution found`, and the error lists the versions that do
exist, which is confusing because the version you asked for is among them
without the suffix.

## Use the PyTorch CPU index

Pass the vendor's CPU wheel index as an extra index. The resolver then sees both
indexes and can satisfy the suffixed pin. Keep it as an extra index rather than
the only index so the remaining dependencies still come from the public one.

## Pinning the version in requirements.txt

Pin the suffixed version in the requirements file and record the extra index in
the service README next to the install command. A pin with no note about the
index is the single most common reason a fresh checkout cannot install this
service.
