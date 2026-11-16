# Excerpt 4 of 4: `mock-git-conflict`

Synthetic session (CC0-1.0), shell `bash`. 5 commands to label, rows `excerpt = 4` in your form. Model annotations in the source file are left out on purpose.

Read the whole excerpt once before labelling: a later command often shows whether an earlier one worked.

## idx 0 · `mock-git-conflict#c1` · t = 3s

cwd `/home/<USER_1>/src/webapp` · exit code **0**

```
$ cd ~/src/webapp
```

## idx 1 · `mock-git-conflict#c2` · t = 7s

cwd `/home/<USER_1>/src/webapp` · exit code **1**

```
$ git pull origin main
Auto-merging src/config.js
CONFLICT (content): Merge conflict in src/config.js
Automatic merge failed; fix conflicts and then commit the result.
```

## idx 2 · `mock-git-conflict#c4` · t = 11s

cwd `/home/<USER_1>/src/webapp` · exit code **0**

```
$ git status --short
UU src/config.js
```

## idx 3 · `mock-git-conflict#c6` · t = 15s

cwd `/home/<USER_1>/src/webapp` · exit code **0**

```
$ vim src/config.js
```

This command modified `src/config.js` with `vim`:

```
--- a/src/config.js
+++ b/src/config.js
@@ -1,7 +1,2 @@
-<<<<<<< HEAD
-export const API_URL = 'https://<HOST_1>/v1';
-export const TIMEOUT = 5000;
-=======
 export const API_URL = 'https://<HOST_1>/v2';
 export const TIMEOUT = 5000;
->>>>>>> origin/main
```

## idx 4 · `mock-git-conflict#c9` · t = 38s

cwd `/home/<USER_1>/src/webapp` · exit code **0**

```
$ git add src/config.js && git commit --no-edit
[feature/login 3f2a91c] Merge branch 'main' of <HOST_2>:team/webapp
```
