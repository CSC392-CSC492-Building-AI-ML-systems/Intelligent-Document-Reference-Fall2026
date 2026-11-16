# Excerpt 3 of 4: `mock-python-venv`

Synthetic session (CC0-1.0), shell `bash`. 6 commands to label, rows `excerpt = 3` in your form. Model annotations in the source file are left out on purpose.

Read the whole excerpt once before labelling: a later command often shows whether an earlier one worked.

## idx 0 · `mock-python-venv#c1` · t = 3s

cwd `/home/<USER_1>/projects/report-tool` · exit code **0**

```
$ cd ~/projects/report-tool
```

## idx 1 · `mock-python-venv#c2` · t = 7s

cwd `/home/<USER_1>/projects/report-tool` · exit code **1**

```
$ pip install -r requirements.txt
error: externally-managed-environment

× This environment is externally managed
╰─> To install Python packages system-wide, try apt install python3-xyz
```

## idx 2 · `mock-python-venv#c4` · t = 12s

cwd `/home/<USER_1>/projects/report-tool` · exit code **0**

```
$ python3 -m venv .venv
```

## idx 3 · `mock-python-venv#c6` · t = 18s

cwd `/home/<USER_1>/projects/report-tool` · exit code **0**

```
$ source .venv/bin/activate
```

## idx 4 · `mock-python-venv#c8` · t = 22s

cwd `/home/<USER_1>/projects/report-tool` · exit code **0**

```
$ pip install -r requirements.txt
Successfully installed jinja2-3.1.4 markupsafe-2.1.5 pandas-2.2.3
```

## idx 5 · `mock-python-venv#c10` · t = 50s

cwd `/home/<USER_1>/projects/report-tool` · exit code **0**

```
$ python report.py --month 2026-10
Wrote report-2026-10.html (14 pages)
```
