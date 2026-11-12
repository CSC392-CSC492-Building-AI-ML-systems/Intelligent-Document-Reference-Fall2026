# nginx troubleshooting

Symptoms we have actually hit on the invented example hosts, and what each one
turned out to be.

## nginx -t says it cannot load the certificate

The configuration test prints `cannot load certificate` and names the file it
tried to open. Nine times out of ten the file is simply not there: a typo in the
filename, a certificate that was never copied to the host, or a path that points
at the private directory instead of the certificates directory. List the
directory and compare the name character by character before editing anything.

## Job for nginx.service failed

`systemctl` reports that the control process exited with an error code and tells
you to read the journal. That message carries no detail of its own, so read the
journal for the unit; the real error is always in the last few lines.

## Permission denied on /var/log/nginx/error.log

The journal shows `open() "/var/log/nginx/error.log" failed (13: Permission
denied)`. The worker runs as an unprivileged user and cannot write to a log
directory owned by root. Give the directory back to the service user and its log
group, then restart.

## 502 Bad Gateway from the upstream

The proxy is healthy and the application behind it is not. Check the upstream
service first; nothing in the nginx configuration needs to change.
