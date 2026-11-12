# Building the docs site

The invented docs site in this corpus is a Docusaurus project.

## Node version requirement

The project declares a minimum Node release in its package metadata. Anything
older is rejected before a single dependency is fetched, so check the installed
release first.

## Installing dependencies

Use the clean-install command, which installs exactly what the lock file
records and deletes any existing module tree. It refuses to run at all when the
Node release does not satisfy the declared range, and nothing is installed when
it refuses.

## Running the build

The build renders every locale. A failure names the locale it was rendering, so
a single broken page fails the whole build rather than producing a half-built
site.

## Broken links

The build fails when a page links to a path that no longer resolves. The error
names the source page and the target it could not reach. Search the docs tree
for the dead target, fix or remove the link, and build again. Renaming a page
without updating the pages that pointed at it is the usual cause.
