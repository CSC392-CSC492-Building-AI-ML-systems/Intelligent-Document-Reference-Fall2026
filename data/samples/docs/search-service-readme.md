# search-service

Invented service README for the retrieval eval corpus. The service indexes
terminal events and documents and answers queries over both.

## Requirements

A Python interpreter of the version pinned in the requirements file, and the
build tools the vendor wheels expect. No database server is needed; the index is
a local file.

## Setup

Create the virtual environment inside the service directory, activate it, and
install from the requirements file. The pinned CPU build of torch only exists on
the vendor index, so the install needs that index passed as an extra index.

## Running the tests

Run the test suite from the service directory with the environment activated.
The suite is quiet by default and takes a few seconds; it needs no network and
no model download.

## Configuration

Every setting has a default that works for a local run. The index path, the
embedding model name and the number of results are the three worth changing.
