# Excerpt 1 of 4: `mock-nginx-port`

Synthetic session (CC0-1.0), shell `bash`. 8 commands to label, rows `excerpt = 1` in your form. Model annotations in the source file are left out on purpose.

Read the whole excerpt once before labelling: a later command often shows whether an earlier one worked.

## idx 0 · `mock-nginx-port#c1` · t = 3s

cwd `/etc/nginx/sites-available` · exit code **0**

```
$ cd /etc/nginx/sites-available
```

## idx 1 · `mock-nginx-port#c2` · t = 7s

cwd `/etc/nginx/sites-available` · exit code **0**

```
$ cat default
server {
	listen 80 default_server;
	root /var/www/html;
	server_name _;
	location / {
		try_files $uri $uri/ =404;
	}
}
```

## idx 2 · `mock-nginx-port#c4` · t = 11s

cwd `/etc/nginx/sites-available` · exit code **0**

```
$ sudo vim /etc/nginx/sites-available/default
```

This command modified `/etc/nginx/sites-available/default` with `vim`:

```
--- a/etc/nginx/sites-available/default
+++ b/etc/nginx/sites-available/default
@@ -1,5 +1,5 @@
 server {
-	listen 80 default_server;
+	listen 8080 default_server
 	root /var/www/html;
 	server_name _;
 	location / {
```

## idx 3 · `mock-nginx-port#c7` · t = 34s

cwd `/etc/nginx/sites-available` · exit code **1**

```
$ sudo nginx -t
nginx: [emerg] invalid parameter "root" in /etc/nginx/sites-enabled/default:3
nginx: configuration file /etc/nginx/nginx.conf test failed
```

## idx 4 · `mock-nginx-port#c9` · t = 38s

cwd `/etc/nginx/sites-available` · exit code **0**

```
$ sudo vim /etc/nginx/sites-available/default
```

This command modified `/etc/nginx/sites-available/default` with `vim`:

```
--- a/etc/nginx/sites-available/default
+++ b/etc/nginx/sites-available/default
@@ -1,5 +1,5 @@
 server {
-	listen 8080 default_server
+	listen 8080 default_server;
 	root /var/www/html;
 	server_name _;
 	location / {
```

## idx 5 · `mock-nginx-port#c12` · t = 61s

cwd `/etc/nginx/sites-available` · exit code **0**

```
$ sudo nginx -t
nginx: the configuration file /etc/nginx/nginx.conf syntax is ok
nginx: configuration file /etc/nginx/nginx.conf test is successful
```

## idx 6 · `mock-nginx-port#c14` · t = 65s

cwd `/etc/nginx/sites-available` · exit code **0**

```
$ sudo systemctl reload nginx
```

## idx 7 · `mock-nginx-port#c16` · t = 69s

cwd `/etc/nginx/sites-available` · exit code **0**

```
$ curl -sI http://localhost:8080 | head -1
HTTP/1.1 200 OK
```
