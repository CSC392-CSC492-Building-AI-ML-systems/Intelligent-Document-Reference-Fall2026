# Incident 2026-09-14: TLS rollout took the site down

Invented incident report for the retrieval eval corpus.

## Summary

Enabling TLS on the web tier left the site unreachable for about twenty minutes.
Two separate faults stacked: a mistyped certificate path, then an unwritable log
directory.

## Timeline

The TLS listener was added to the default site and the configuration test
failed, so nothing was reloaded and the site stayed up on port 80. The path was
corrected and the test passed. The restart that followed failed, reporting only
that the control process had exited with an error code, and the service stayed
down until the journal was read.

## Root cause

The certificate filename was transposed in the site configuration, which the
configuration test caught. The outage itself came from the second fault: the log
directory had been recreated by hand during an earlier cleanup and was owned by
root, so the worker could not open its error log.

## What we changed

The certificate path was corrected in the site configuration and the log
directory was given back to the service user and the log group. The service then
restarted cleanly.

## Follow-up actions

Run the configuration test in the deployment pipeline before any restart. Never
recreate a service's log directory by hand. Add the ownership check to the web
tier runbook.
