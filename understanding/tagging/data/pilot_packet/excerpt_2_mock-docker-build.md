# Excerpt 2 of 4: `mock-docker-build`

Synthetic session (CC0-1.0), shell `bash`. 6 commands to label, rows `excerpt = 2` in your form. Model annotations in the source file are left out on purpose.

Read the whole excerpt once before labelling: a later command often shows whether an earlier one worked.

## idx 0 · `mock-docker-build#c1` · t = 3s

cwd `/home/<USER_1>/src/api` · exit code **0**

```
$ cd ~/src/api
```

## idx 1 · `mock-docker-build#c2` · t = 7s

cwd `/home/<USER_1>/src/api` · exit code **1**

```
$ docker build -t api:dev .
Step 4/5 : RUN pip install -r requirement.txt
ERROR: Could not open requirements file: [Errno 2] No such file or directory: 'requirement.txt'
The command '/bin/sh -c pip install -r requirement.txt' returned a non-zero code: 1
```

## idx 2 · `mock-docker-build#c4` · t = 22s

cwd `/home/<USER_1>/src/api` · exit code **0**

```
$ ls
Dockerfile  app.py  requirements.txt
```

## idx 3 · `mock-docker-build#c6` · t = 26s

cwd `/home/<USER_1>/src/api` · exit code **0**

```
$ vim Dockerfile
```

This command modified `Dockerfile` with `vim`:

```
--- a/Dockerfile
+++ b/Dockerfile
@@ -1,5 +1,5 @@
 FROM python:3.12-slim
 WORKDIR /app
 COPY . .
-RUN pip install -r requirement.txt
+RUN pip install -r requirements.txt
 CMD ["python", "app.py"]
```

## idx 4 · `mock-docker-build#c9` · t = 49s

cwd `/home/<USER_1>/src/api` · exit code **0**

```
$ docker build -t api:dev .
Successfully built 9c1e2f7a0b3d
Successfully tagged api:dev
```

## idx 5 · `mock-docker-build#c11` · t = 92s

cwd `/home/<USER_1>/src/api` · exit code **130**

```
$ docker run --rm -p 8000:8000 api:dev
INFO:     Uvicorn running on http://0.0.0.0:8000
```
