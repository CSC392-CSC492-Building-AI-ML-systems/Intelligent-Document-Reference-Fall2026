"""Build the SYNTHETIC_v2 mock corpus: made-up Linux terminal sessions of DevOps / sysadmin work.

    python data/samples/SYNTHETIC_v2/make_corpus.py            # rewrite the corpus in place
    python data/samples/SYNTHETIC_v2/make_corpus.py --check    # exit 1 if the committed files differ
    python data/samples/SYNTHETIC_v2/make_corpus.py --xml-out DIR   # also write the event XML (outside the repo)

SYNTHETIC. Nothing here was recorded: every command, output, user and host is invented by this script
from a fixed seed, so a rerun gives the same bytes. Users are alice / bob / carol / deploy, hosts are
*.example.com and 10.0.0.x. Results computed on this corpus are mock results and never count as a
project result (see README.md).

Outputs, all under this folder:

* ``sessions/<id>.events.jsonl``: events-v1 session files (``contracts.loads_session``), the format
  ``understanding.procedures.evaluate`` and ``artifacts.trainrec dataset`` read. One annotation per
  event, on the event's main command, carries the gold tags.
* ``<xml-out>/<id>_parsed.xml``: the same sessions as Parser 0 event XML (``understanding/tagging/events.py``,
  ``tagging.model1``): keystrokes in ``<user_input>``, echo and output in ``<system_output>``. Written only with
  ``--xml-out DIR`` and never committed: the repo keeps event XML out of ``data/`` (artifacts/acceptance/
  test_model2.py checks it), so point ``AUTODOCS_EVENT_XML_DIR`` at DIR instead.
* ``corpus_SYNTHETIC_v2.json``: the manifest. Per session: task, project, user, length class, split
  and per-event gold tags. The pair labels, the tag split and the gold label file used by the tickets
  are derived from it by the same script (``--derive``), into the paths named in README.md.

Gold tags are known by construction: each command is generated from a step whose tool, result and
mistake (the 8-value cause enum of AnnotationStandard v1.0) the script chose.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SEED = 20261125
VERSION = "SYNTHETIC_v2"
PREFIX = "SYNTHETIC_v2-"
XML = "<xml>"  # key prefix for the event XML, which is written to --xml-out, not committed
MISTAKES = ("none", "typo", "wrong_usage", "permission", "missing_dependency", "version_mismatch",
            "environment", "other")
USERS = ("alice", "bob", "carol", "deploy")
HOSTS = {"alice": "web-01", "bob": "build-02", "carol": "ops-03", "deploy": "app-04"}

# Paths the derived files go to (relative to the repo root). None of them is a real data slot.
DERIVED = {
    "pairs": "understanding/procedures/data/same_task_SYNTHETIC_v2.json",
    "split": "understanding/tagging/data/split_SYNTHETIC_v2.json",
    "labels": "understanding/tagging/data/labels_SYNTHETIC_v2.jsonl",
}


# --------------------------------------------------------------------------- #
# steps and tasks
# --------------------------------------------------------------------------- #

@dataclass
class Cmd:
    text: str
    output: str = ""
    exit_code: int = 0
    cwd: str = "~"


@dataclass
class Mistake:
    """A realistic wrong attempt before the right command: its cause and what the shell printed."""
    cause: str
    text: str
    output: str
    exit_code: int = 1


@dataclass
class Block:
    """One event's worth of work: look around, maybe get it wrong, then the main command."""
    goal: str
    tool: str
    main: Cmd
    look: list[Cmd] = field(default_factory=list)  # read-only investigation the user may run first
    mistakes: list[Mistake] = field(default_factory=list)
    essential: bool = True  # kept in the shortest run
    result: str | None = None  # gold result of the main step when its exit code alone would mislead
    cause: str = "none"  # gold mistake when the main step itself fails and no wrong attempt came first
    swap_with_next: bool = False  # independent of the next block, so runs may do them in either order


@dataclass
class Task:
    task_id: str
    project: str | None
    note: str
    blocks: list[Block]
    runs: int


def _t(home: str) -> dict[str, str]:
    return {"home": home}


def task_nginx_port(h: str) -> Task:
    return Task("nginx-port-conflict", "web-frontend", "nginx will not start because another process holds port 80", [
        Block("Check why nginx failed to start", "systemctl",
              Cmd("systemctl status nginx", "nginx.service - A high performance web server\n   Active: failed (Result: exit-code)\n"
                  "nginx: [emerg] bind() to 0.0.0.0:80 failed (98: Address already in use)", 3),
              look=[Cmd("journalctl -u nginx -n 20", "nginx[812]: nginx: [emerg] bind() to 0.0.0.0:80 failed (98: Address already in use)")],
              mistakes=[Mistake("typo", "systemctl stauts nginx", "Unknown command verb stauts.")], result="success"),
        Block("Find the process holding port 80", "ss",
              Cmd("sudo ss -ltnp 'sport = :80'", "State  Recv-Q Send-Q Local Address:Port  Peer Address:Port Process\n"
                  "LISTEN 0      511    0.0.0.0:80          0.0.0.0:*     users:((\"apache2\",pid=731,fd=4))"),
              look=[Cmd("ps aux | grep -c nginx", "1")],
              mistakes=[Mistake("permission", "ss -ltnp 'sport = :80'",
                                "State  Recv-Q Send-Q Local Address:Port Peer Address:Port Process\n"
                                "LISTEN 0      511    0.0.0.0:80         0.0.0.0:*", 0),
                        Mistake("missing_dependency", "netstat -tlnp", "bash: netstat: command not found", 127)]),
        Block("Stop and disable the old apache2 service", "systemctl",
              Cmd("sudo systemctl disable --now apache2", "Removed /etc/systemd/system/multi-user.target.wants/apache2.service."),
              mistakes=[Mistake("permission", "systemctl stop apache2",
                                "Failed to stop apache2.service: Access denied\nSee system logs and 'systemctl status apache2.service' for details.")],
              essential=False),
        Block("Test the nginx configuration", "nginx",
              Cmd("sudo nginx -t", "nginx: the configuration file /etc/nginx/nginx.conf syntax is ok\nnginx: configuration file /etc/nginx/nginx.conf test is successful"),
              look=[Cmd("cat /etc/nginx/sites-enabled/default", "server {\n    listen 80 default_server;\n    server_name app.example.com;\n    root /var/www/html;\n}")],
              mistakes=[Mistake("wrong_usage", "sudo nginx --test", "nginx: invalid option: \"-\"")],
              essential=False),
        Block("Start nginx", "systemctl",
              Cmd("sudo systemctl start nginx", ""),
              look=[Cmd("sudo systemctl is-enabled nginx", "enabled")]),
        Block("Check that the site answers on port 80", "curl",
              Cmd("curl -sI http://localhost", "HTTP/1.1 200 OK\nServer: nginx/1.24.0\nContent-Type: text/html"),
              mistakes=[Mistake("typo", "crul -sI http://localhost", "bash: crul: command not found", 127)]),
    ], runs=4)


def task_systemd_config(h: str) -> Task:
    return Task("systemd-restart-after-config-error", "web-frontend",
                "nginx reload fails after an edit to the site config; fix the typo and restart", [
        Block("Reload nginx after the config change", "systemctl",
              Cmd("sudo systemctl reload nginx", "Job for nginx.service failed.\nSee \"systemctl status nginx.service\" and \"journalctl -xeu nginx.service\" for details.", 1),
              mistakes=[Mistake("permission", "systemctl reload nginx", "Failed to reload nginx.service: Access denied", 1)],
              cause="environment"),
        Block("Read why the reload failed", "journalctl",
              Cmd("journalctl -xeu nginx.service --no-pager -n 15",
                  "nginx[1402]: nginx: [emerg] unexpected \"}\" in /etc/nginx/sites-enabled/app.conf:14"),
              look=[Cmd("systemctl status nginx --no-pager", "Active: active (running) since Tue 2026-11-24 09:12:01 UTC")],
              mistakes=[Mistake("wrong_usage", "journalctl -u nginx --lines", "journalctl: option '--lines' requires an argument")],
              essential=False),
        Block("Find the broken line in the site config", "nginx",
              Cmd("sudo nginx -t", "nginx: [emerg] unexpected \"}\" in /etc/nginx/sites-enabled/app.conf:14\nnginx: configuration file /etc/nginx/nginx.conf test failed", 1),
              look=[Cmd("sed -n '8,16p' /etc/nginx/sites-enabled/app.conf", "    location /api {\n        proxy_pass http://10.0.0.12:8080\n    }\n}")],
              essential=False, result="success"),
        Block("Add the missing semicolon to proxy_pass", "sed",
              Cmd("sudo sed -i 's|proxy_pass http://10.0.0.12:8080$|proxy_pass http://10.0.0.12:8080;|' /etc/nginx/sites-enabled/app.conf", ""),
              mistakes=[Mistake("permission", "sed -i 's|8080$|8080;|' /etc/nginx/sites-enabled/app.conf",
                                "sed: couldn't open temporary file /etc/nginx/sites-enabled/sedX1a2b3: Permission denied", 4)]),
        Block("Check the configuration again", "nginx",
              Cmd("sudo nginx -t", "nginx: the configuration file /etc/nginx/nginx.conf syntax is ok\nnginx: configuration file /etc/nginx/nginx.conf test is successful"),
              swap_with_next=False),
        Block("Restart nginx with the fixed config", "systemctl",
              Cmd("sudo systemctl restart nginx", ""),
              look=[Cmd("systemctl is-active nginx", "active")],
              mistakes=[Mistake("typo", "sudo systemctl restart ngnix", "Failed to restart ngnix.service: Unit ngnix.service not found.", 5)]),
    ], runs=3)


def task_docker_build(h: str) -> Task:
    d = f"{h}/src/api"
    return Task("docker-build-missing-dependency", "api-service",
                "the image build fails because a Python dependency is missing from requirements.txt", [
        Block("Build the API image", "docker",
              Cmd("docker build -t api:dev .", "Step 5/7 : RUN python -c 'import app'\nModuleNotFoundError: No module named 'requests'\n"
                  "The command '/bin/sh -c python -c 'import app'' returned a non-zero code: 1", 1, d),
              look=[Cmd("cat Dockerfile", "FROM python:3.12-slim\nWORKDIR /app\nCOPY requirements.txt .\nRUN pip install -r requirements.txt\nCOPY . .\nRUN python -c 'import app'\nCMD [\"python\", \"app.py\"]", 0, d)],
              mistakes=[Mistake("permission", "docker build -t api:dev .",
                                "permission denied while trying to connect to the Docker daemon socket at unix:///var/run/docker.sock")],
              cause="missing_dependency"),
        Block("Check which packages the app imports", "grep",
              Cmd("grep -n '^import\\|^from' app.py", "1:import os\n2:import requests\n3:from flask import Flask", 0, d),
              look=[Cmd("cat requirements.txt", "flask==3.0.3\ngunicorn==22.0.0", 0, d)],
              essential=False),
        Block("Add the missing requests dependency", "echo",
              Cmd("echo 'requests==2.32.3' >> requirements.txt", "", 0, d),
              mistakes=[Mistake("other", "echo 'requests==2.32.3' > requirements.txt", "", 0)]),
        Block("Rebuild the image without the cache", "docker",
              Cmd("docker build --no-cache -t api:dev .", "Step 4/7 : RUN pip install -r requirements.txt\nSuccessfully installed flask-3.0.3 gunicorn-22.0.0 requests-2.32.3\n"
                  "Successfully built 4f2a9c1e7b3d\nSuccessfully tagged api:dev", 0, d),
              mistakes=[Mistake("wrong_usage", "docker build -t api:dev", "ERROR: \"docker buildx build\" requires exactly 1 argument.", 1),
                        Mistake("typo", "docker biuld -t api:dev .", "docker: 'biuld' is not a docker command.\nSee 'docker --help'", 1)]),
        Block("Run the new image", "docker",
              Cmd("docker run --rm -p 8080:8080 api:dev", " * Serving Flask app 'app'\n * Running on http://0.0.0.0:8080", 0, d),
              look=[Cmd("docker images api", "REPOSITORY   TAG   IMAGE ID       CREATED          SIZE\napi          dev   4f2a9c1e7b3d   10 seconds ago   162MB", 0, d)]),
        Block("Check the health endpoint", "curl",
              Cmd("curl -s http://localhost:8080/health", "{\"status\": \"ok\"}", 0, d),
              mistakes=[Mistake("wrong_usage", "curl -s localhost:8080/healthz", "404 Not Found", 0)], essential=False),
    ], runs=4)


def task_docker_compose(h: str) -> Task:
    d = f"{h}/src/api"
    return Task("docker-compose-up", "api-service", "bring up the API with its database using docker compose", [
        Block("Start the API stack in the background", "docker",
              Cmd("docker compose up -d", "[+] Running 3/3\n ✔ Network api_default  Created\n ✔ Container api-db-1   Started\n ✔ Container api-web-1  Started", 0, d),
              look=[Cmd("cat compose.yaml", "services:\n  web:\n    build: .\n    ports: [\"8080:8080\"]\n    env_file: .env\n  db:\n    image: postgres:16", 0, d)],
              mistakes=[Mistake("environment", "docker compose up -d", "env file /home/x/src/api/.env not found: stat .env: no such file or directory", 1),
                        Mistake("missing_dependency", "docker-compose up -d", "bash: docker-compose: command not found", 127)]),
        Block("Create the .env file from the example", "cp",
              Cmd("cp .env.example .env", "", 0, d),
              look=[Cmd("ls -a", ".  ..  .env.example  Dockerfile  app.py  compose.yaml  requirements.txt", 0, d)],
              essential=False, swap_with_next=False),
        Block("List the running containers", "docker",
              Cmd("docker compose ps", "NAME        IMAGE        SERVICE   STATUS         PORTS\napi-db-1    postgres:16  db        Up 8 seconds   5432/tcp\napi-web-1   api-web      web       Up 7 seconds   0.0.0.0:8080->8080/tcp", 0, d)),
        Block("Read the web container logs", "docker",
              Cmd("docker compose logs web --tail 20", "web-1  | [INFO] Listening at: http://0.0.0.0:8080", 0, d),  # router-exempt: mock terminal output text, no model call
              mistakes=[Mistake("wrong_usage", "docker compose logs --tail web", "invalid argument \"web\" for \"-n, --tail\" flag", 1)]),
        Block("Check the API answers", "curl",
              Cmd("curl -s http://localhost:8080/health", "{\"status\": \"ok\"}", 0, d)),
    ], runs=3)


def task_venv(h: str) -> Task:
    d = f"{h}/src/report-tool"
    return Task("python-venv-pip-install", "py-tools", "create a virtualenv and install the project's requirements", [
        Block("Create a virtual environment", "python",
              Cmd("python3 -m venv .venv", "", 0, d),
              look=[Cmd("python3 --version", "Python 3.12.3", 0, d)],
              mistakes=[Mistake("missing_dependency", "python3 -m venv .venv",
                                "The virtual environment was not created successfully because ensurepip is not\navailable. On Debian/Ubuntu systems, you need to install the python3-venv package", 1),
                        Mistake("typo", "pyhton3 -m venv .venv", "bash: pyhton3: command not found", 127)]),
        Block("Install the venv package", "apt",
              Cmd("sudo apt install -y python3.12-venv", "Setting up python3.12-venv (3.12.3-1ubuntu0.2) ...", 0, d),
              mistakes=[Mistake("permission", "apt install -y python3.12-venv",
                                "E: Could not open lock file /var/lib/dpkg/lock-frontend - open (13: Permission denied)", 100)],
              essential=False),
        Block("Activate the environment", "source",
              Cmd("source .venv/bin/activate", "", 0, d),
              mistakes=[Mistake("other", "source venv/bin/activate", "bash: venv/bin/activate: No such file or directory", 1)]),
        Block("Install the requirements", "pip",
              Cmd("pip install -r requirements.txt", "Successfully installed click-8.1.7 jinja2-3.1.4 markupsafe-2.1.5 pyyaml-6.0.2", 0, d),
              look=[Cmd("cat requirements.txt", "click==8.1.7\njinja2==3.1.4\npyyaml==6.0.2", 0, d)],
              mistakes=[Mistake("typo", "pip install -r requirement.txt", "ERROR: Could not open requirements file: [Errno 2] No such file or directory: 'requirement.txt'", 1),
                        Mistake("version_mismatch", "pip install -r requirements.txt",
                                "ERROR: Package 'report-tool' requires a different Python: 3.8.10 not in '>=3.10'", 1)]),
        Block("Check the tool runs", "python",
              Cmd("python -m report_tool --help", "Usage: python -m report_tool [OPTIONS] COMMAND [ARGS]...", 0, d),
              look=[Cmd("pip list --format=freeze", "click==8.1.7\nJinja2==3.1.4\nMarkupSafe==2.1.5\nPyYAML==6.0.2", 0, d)]),
    ], runs=4)


def task_cleanup(h: str) -> Task:
    return Task("package-cleanup", None, "remove packages and Python libraries nothing uses any more", [
        Block("List packages that are no longer needed", "apt",
              Cmd("apt list --installed 2>/dev/null | grep -c automatic", "214"),
              look=[Cmd("df -h /", "Filesystem      Size  Used Avail Use% Mounted on\n/dev/vda1        40G   31G  7.2G  82% /")],
              essential=False),
        Block("Remove packages installed as dependencies only", "apt",
              Cmd("sudo apt autoremove -y", "The following packages will be REMOVED:\n  linux-headers-6.8.0-45 linux-image-6.8.0-45-generic\n0 upgraded, 0 newly installed, 2 to remove and 0 not upgraded."),
              mistakes=[Mistake("permission", "apt autoremove -y", "E: Could not open lock file /var/lib/dpkg/lock-frontend - open (13: Permission denied)", 100),
                        Mistake("typo", "sudo apt autormeove -y", "E: Invalid operation autormeove", 100)]),
        Block("Purge leftover config files", "apt",
              Cmd("sudo apt purge -y '~c'", "The following packages will be REMOVED:\n  apache2*\n0 upgraded, 0 newly installed, 1 to remove and 0 not upgraded."),
              mistakes=[Mistake("wrong_usage", "sudo apt purge -y ~c", "E: Unable to locate package ~c", 100)],
              essential=False, swap_with_next=True),
        Block("Uninstall unused Python libraries", "pip",
              Cmd("pip uninstall -y pandas numpy", "Successfully uninstalled pandas-2.2.2\nSuccessfully uninstalled numpy-1.26.4"),
              look=[Cmd("pip list --not-required", "Package Version\n------- -------\npandas  2.2.2\npip     24.0")],
              mistakes=[Mistake("wrong_usage", "pip remove pandas", "ERROR: unknown command \"remove\" - maybe you meant \"uninstall\"", 1)]),
        Block("Clean the apt cache", "apt",
              Cmd("sudo apt clean", "")),
        Block("Check the free space", "df",
              Cmd("df -h /", "Filesystem      Size  Used Avail Use% Mounted on\n/dev/vda1        40G   26G   12G  69% /")),
    ], runs=3)


def task_git_merge(h: str) -> Task:
    d = f"{h}/src/site"
    return Task("git-merge-conflict", None, "merge a feature branch into main and resolve the conflict in config.yaml", [
        Block("Merge the feature branch into main", "git",
              Cmd("git merge feature/footer", "Auto-merging config.yaml\nCONFLICT (content): Merge conflict in config.yaml\nAutomatic merge failed; fix conflicts and then commit the result.", 1, d),
              look=[Cmd("git status -sb", "## main...origin/main", 0, d), Cmd("git log --oneline -3", "9c1d2e4 Update header text\n7a8b9c0 Add contact page\n1f2e3d4 Initial site", 0, d)],
              mistakes=[Mistake("typo", "git merge featrue/footer", "merge: featrue/footer - not something we can merge", 1),
                        Mistake("other", "git merge feature/footer", "error: Your local changes to the following files would be overwritten by merge:\n\tconfig.yaml\nPlease commit your changes or stash them before you merge.\nAborting", 1)],
              cause="other"),
        Block("See which files conflict", "git",
              Cmd("git diff --name-only --diff-filter=U", "config.yaml", 0, d),
              look=[Cmd("git status", "On branch main\nYou have unmerged paths.\n\tboth modified:   config.yaml", 0, d)],
              essential=False),
        Block("Keep both footer settings in config.yaml", "sed",
              Cmd("sed -i '/^<<<<<<< /d;/^=======$/d;/^>>>>>>> /d' config.yaml", "", 0, d),
              look=[Cmd("grep -n -A3 '<<<<<<<' config.yaml", "4:<<<<<<< HEAD\n5:footer: \"(c) 2026 Example\"\n6:=======\n7:footer_links: true", 0, d)]),
        Block("Stage the resolved file", "git",
              Cmd("git add config.yaml", "", 0, d),
              mistakes=[Mistake("wrong_usage", "git commit -m 'Merge feature/footer'", "error: Committing is not possible because you have unmerged files.", 128)]),
        Block("Commit the merge", "git",
              Cmd("git commit --no-edit", "[main 3e4f5a6] Merge branch 'feature/footer'", 0, d)),
        Block("Push main", "git",
              Cmd("git push origin main", "To git.example.com:team/site.git\n   9c1d2e4..3e4f5a6  main -> main", 0, d),
              mistakes=[Mistake("other", "git push", "fatal: The current branch main has no upstream branch.", 128)],
              essential=False),
    ], runs=4)


def task_ssh_key(h: str) -> Task:
    return Task("ssh-key-setup", None, "create an SSH key and log in to the build server without a password", [
        Block("Generate a new ed25519 key", "ssh-keygen",
              Cmd("ssh-keygen -t ed25519 -C 'build-access' -f ~/.ssh/id_build -N ''",
                  "Generating public/private ed25519 key pair.\nYour identification has been saved in /home/x/.ssh/id_build\nThe key fingerprint is:\nSHA256:EXAMPLEFINGERPRINTONLYxxxxxxxxxxxxxxxxxxxxxx build-access"),
              look=[Cmd("ls -la ~/.ssh", "total 12\ndrwx------ 2 x x 4096 Nov 24 09:00 .\n-rw-r--r-- 1 x x  444 Nov 24 09:00 known_hosts")],
              mistakes=[Mistake("wrong_usage", "ssh-keygen -t ed25519 -b 4096 -f ~/.ssh/id_build -N ''", "Invalid key length for ed25519", 1)]),
        Block("Copy the public key to the build server", "ssh-copy-id",
              Cmd("ssh-copy-id -i ~/.ssh/id_build.pub deploy@10.0.0.21", "Number of key(s) added: 1\n\nNow try logging into the machine, with:   \"ssh 'deploy@10.0.0.21'\""),
              mistakes=[Mistake("typo", "ssh-copy-id -i ~/.ssh/id_biuld.pub deploy@10.0.0.21", "/usr/bin/ssh-copy-id: ERROR: failed to open ID file '/home/x/.ssh/id_biuld.pub': No such file", 1)]),
        Block("Tighten the key file permissions", "chmod",
              Cmd("chmod 600 ~/.ssh/id_build", ""),
              look=[Cmd("ls -l ~/.ssh/id_build", "-rw-rw-r-- 1 x x 411 Nov 24 09:01 /home/x/.ssh/id_build")],
              essential=False, swap_with_next=True),
        Block("Add a host entry to the SSH config", "tee",
              Cmd("printf 'Host build\\n  HostName 10.0.0.21\\n  User deploy\\n  IdentityFile ~/.ssh/id_build\\n' | tee -a ~/.ssh/config",
                  "Host build\n  HostName 10.0.0.21\n  User deploy\n  IdentityFile ~/.ssh/id_build"),
              essential=False),
        Block("Log in with the new key", "ssh",
              Cmd("ssh -i ~/.ssh/id_build deploy@10.0.0.21 hostname", "build-02.example.com"),
              mistakes=[Mistake("permission", "ssh -i ~/.ssh/id_build deploy@10.0.0.21 hostname",
                                "WARNING: UNPROTECTED PRIVATE KEY FILE!\nPermissions 0664 for '/home/x/.ssh/id_build' are too open.\ndeploy@10.0.0.21: Permission denied (publickey).", 255)]),
        Block("Check the login works without a password", "ssh",
              Cmd("ssh -o BatchMode=yes build 'uptime'", " 09:03:11 up 12 days,  3:14,  1 user,  load average: 0.08, 0.05, 0.01")),
    ], runs=3)


def task_disk_full(h: str) -> Task:
    return Task("disk-full-cleanup", None, "the root disk is full; find what uses the space and free it", [
        Block("Check how full the disks are", "df",
              Cmd("df -h", "Filesystem      Size  Used Avail Use% Mounted on\n/dev/vda1        40G   40G     0 100% /\ntmpfs           2.0G     0  2.0G   0% /dev/shm"),
              mistakes=[Mistake("wrong_usage", "df -h -x", "df: option requires an argument -- 'x'", 1)]),
        Block("Find the biggest folders under /var", "du",
              Cmd("sudo du -xh /var --max-depth=2 | sort -rh | head -5", "21G\t/var\n14G\t/var/log\n12G\t/var/log/journal\n5.1G\t/var/lib/docker\n1.2G\t/var/cache/apt"),
              look=[Cmd("sudo du -sh /home/*", "1.1G\t/home/alice\n240M\t/home/deploy")],
              mistakes=[Mistake("permission", "du -sh /var/log", "du: cannot read directory '/var/log/private': Permission denied\n14G\t/var/log", 1),
                        Mistake("wrong_usage", "sudo du -h --max-depth 2 /var | sort -h | tail -1", "sort: write failed: /tmp/sortXyZ12: No space left on device", 2)]),
        Block("Check how much the journal uses", "journalctl",
              Cmd("journalctl --disk-usage", "Archived and active journals take up 12.0G in the file system."),
              essential=False),
        Block("Shrink the journal to 500M", "journalctl",
              Cmd("sudo journalctl --vacuum-size=500M", "Vacuuming done, freed 11.5G of archived journals from /var/log/journal/0a1b2c3d."),
              mistakes=[Mistake("permission", "journalctl --vacuum-size=500M", "Failed to open file /var/log/journal: Permission denied"),
                        Mistake("typo", "sudo journalctl --vaccum-size=500M", "journalctl: unrecognized option '--vaccum-size=500M'")]),
        Block("Remove unused Docker data", "docker",
              Cmd("docker system prune -af", "Deleted Images:\nuntagged: api:old\nTotal reclaimed space: 3.9GB"),
              essential=False),
        Block("Check the free space again", "df",
              Cmd("df -h /", "Filesystem      Size  Used Avail Use% Mounted on\n/dev/vda1        40G   24G   15G  62% /")),
    ], runs=3)


TASKS = (task_nginx_port, task_systemd_config, task_docker_build, task_docker_compose, task_venv, task_cleanup,
         task_git_merge, task_ssh_key, task_disk_full)

# read-only commands anyone might type while working (never the main step of an event)
GENERIC_LOOK = [Cmd("pwd", ""), Cmd("ls", ""), Cmd("whoami", ""), Cmd("date", "Tue Nov 24 09:00:00 UTC 2026"),
                Cmd("uptime", " 09:00:00 up 12 days,  3:11,  1 user,  load average: 0.10, 0.06, 0.02")]


# --------------------------------------------------------------------------- #
# building one run
# --------------------------------------------------------------------------- #

@dataclass
class Event:
    goal: str
    tool: str
    result: str
    mistake: str
    commands: list[Cmd]


def _fix_home(text: str, user: str) -> str:
    return text.replace("/home/x/", f"/home/{user}/").replace(" x x ", f" {user} {user} ")


def build_run(task: Task, user: str, length: str, rng: random.Random) -> list[Event]:
    """One run of ``task``. length: 'short' (4 commands), 'medium', or 'long' (30+ commands)."""
    blocks = list(task.blocks)
    if length == "short":
        blocks = [b for b in blocks if b.essential][:4]
    # independent neighbours may be done in either order
    i = 0
    while i < len(blocks) - 1:
        if blocks[i].swap_with_next and rng.random() < 0.5:
            blocks[i], blocks[i + 1] = blocks[i + 1], blocks[i]
            i += 2
        else:
            i += 1
    events: list[Event] = []
    for b in blocks:
        cmds: list[Cmd] = []
        mistake = "none"
        if length == "long":
            cmds += [b.look[k] for k in range(len(b.look))] + rng.sample(GENERIC_LOOK, 2 if b.look else 3)
        elif length == "medium" and b.look and rng.random() < 0.6:
            cmds.append(rng.choice(b.look))
        tries: list[Mistake] = []
        if length == "long" and b.mistakes:
            tries = rng.sample(b.mistakes, min(2, len(b.mistakes)))
        elif length == "medium" and b.mistakes and rng.random() < 0.45:
            tries = [rng.choice(b.mistakes)]
        for m in tries:
            cmds.append(Cmd(m.text, m.output, m.exit_code, b.main.cwd))
        if tries:
            mistake = tries[0].cause
        elif b.main.exit_code != 0:
            mistake = b.cause
        # a long run sometimes checks the same thing twice after the fix
        cmds.append(b.main)
        if length == "long" and b.look:
            cmds.append(b.look[0])
        result = b.result or ("success" if b.main.exit_code == 0 else "failure")
        events.append(Event(b.goal, b.tool, result, mistake,
                            [Cmd(_fix_home(c.text, user), _fix_home(c.output, user), c.exit_code, c.cwd) for c in cmds]))
    if length == "long":
        # a long run is 30+ commands: whoever ran it kept checking where they were
        while sum(len(e.commands) for e in events) < 32:
            ev = rng.choice(events)
            ev.commands.insert(rng.randrange(len(ev.commands)), _fix_cmd(rng.choice(GENERIC_LOOK), user))
    return events


def _fix_cmd(c: Cmd, user: str) -> Cmd:
    return Cmd(_fix_home(c.text, user), _fix_home(c.output, user), c.exit_code, c.cwd)


# --------------------------------------------------------------------------- #
# writers
# --------------------------------------------------------------------------- #

def _cwd(cwd: str, user: str) -> str:
    home = f"/home/{user}"
    return home if cwd in ("~", "") else cwd.replace("{home}", home)


def session_lines(sid: str, user: str, day: int, events: list[Event]) -> list[str]:
    header = {"type": "session", "schema": "events-v1", "id": sid, "origin": "mock",
              "started": f"2026-11-{day:02d}T09:00:00+00:00", "shell": "bash", "term": {"cols": 120, "rows": 32},
              "provenance": {"source": "SYNTHETIC_v2 make_corpus.py", "consent": "synthetic", "license": "CC0-1.0"},
              "redaction": {"version": "synthetic", "replaced": {}}}
    lines = [header]
    t, n = 2.0, 0
    for ev in events:
        last_id = None
        for c in ev.commands:
            n += 1
            dur = 1.0 if not c.output else 2.0
            last_id = f"c{n}"
            lines.append({"type": "command", "id": last_id, "t": t, "t_end": t + dur, "duration": dur,
                          "command": c.text, "cwd": _cwd(c.cwd, user), "exit_code": c.exit_code,
                          "output": c.output, "output_truncated": False, "term": {"cols": 120, "rows": 32}})
            t += dur + 3.0
        n += 1
        lines.append({"type": "annotation", "id": f"a{n}", "target": last_id, "goal": ev.goal, "tool": ev.tool,
                      "result": ev.result, "mistake": ev.mistake, "summary": ev.goal + ".", "depth": 0,
                      "schema_version": "1.0", "model": "SYNTHETIC_v2-gold"})
    return [json.dumps(x, ensure_ascii=False) for x in lines]


def event_xml(sid: str, user: str, events: list[Event]) -> str:
    """Parser 0 shape: prompt and echo in <system_output>, keystrokes in <user_input>. Enter is written as
    a newline, since XML turns a bare carriage return into one anyway."""
    root = ET.Element("recording", {"id": sid, "synthetic": "true"})
    t = 1.0
    for ev in events:
        node = ET.SubElement(root, "event")
        for c in ev.commands:
            cwd = _cwd(c.cwd, user).replace(f"/home/{user}", "~")
            for tag, text in (("system_output", f"{user}@{HOSTS[user]}:{cwd}$ "), ("user_input", c.text),
                              ("system_output", c.text), ("user_input", "\n"),
                              ("system_output", "\n" + (c.output + "\n" if c.output else ""))):
                el = ET.SubElement(node, tag, {"timestamp": f"{t:.2f}"})
                el.text = text
                t += 0.05
            t += 2.0
    ET.indent(root)
    return ET.tostring(root, encoding="unicode") + "\n"


def plan() -> list[dict]:
    """Which runs exist: task, user, length. Fixed, so ids never move between regenerations."""
    rng = random.Random(SEED)
    out = []
    for make in TASKS:
        task = make("{home}")
        lengths = ["short", "long"] + ["medium"] * (task.runs - 2)
        users = rng.sample(USERS, task.runs) if task.runs <= len(USERS) else [USERS[i % 4] for i in range(task.runs)]
        for k in range(task.runs):
            out.append({"task": task, "user": users[k], "length": lengths[k], "run": k + 1})
    return out


def split_for(index_in_task: int, task_no: int) -> str:
    """Session-level split by construction (12 test, 4 dev, the rest train). For the first six tasks,
    run 1 (short) and run 2 (long) are test, so the held-out set has both extremes; the later runs
    rotate between dev and train."""
    if index_in_task in (1, 2):
        return "test" if task_no < 6 else "train"
    return ("dev", "train", "train")[(task_no + index_in_task) % 3]


def build() -> dict[str, str | bytes]:
    files: dict[str, str] = {}
    manifest = {"version": VERSION, "synthetic": True, "counts_as_result": False, "seed": SEED,
                "what": "SYNTHETIC mock corpus. Invented terminal sessions; never a project result. See README.md.",
                "sessions": {}}
    by_task: dict[str, int] = {}
    task_order = {make("{home}").task_id: i for i, make in enumerate(TASKS)}
    for p in plan():
        task: Task = p["task"]
        by_task[task.task_id] = by_task.get(task.task_id, 0) + 1
        sid = f"{PREFIX}{task.task_id}-{p['run']:02d}"
        rng = random.Random(f"{SEED}:{sid}")
        user = p["user"]
        events = build_run(task, user, p["length"], rng)
        # the home placeholder in cwd fields
        for ev in events:
            for c in ev.commands:
                c.cwd = c.cwd.replace("{home}", f"/home/{user}")
        files[f"sessions/{sid}.events.jsonl"] = "\n".join(session_lines(sid, user, 10 + by_task[task.task_id], events)) + "\n"
        files[f"{XML}/{sid}_parsed.xml"] = event_xml(sid, user, events)
        n_cmds = sum(len(e.commands) for e in events)
        manifest["sessions"][sid] = {
            "task": task.task_id, "project": task.project, "note": task.note, "user": user,
            "length": p["length"], "commands": n_cmds,
            "split": split_for(p["run"], task_order[task.task_id]),
            "events": [{"idx": i, "goal": e.goal, "tool": e.tool, "result": e.result, "mistake": e.mistake,
                        "commands": [c.text for c in e.commands]} for i, e in enumerate(events)],
        }
    files["corpus_SYNTHETIC_v2.json"] = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    return files


def derive(manifest: dict) -> dict[str, str]:
    """The pair labels, the tag split and the gold tag labels, in the formats the real tools read."""
    s = manifest["sessions"]
    pairs = {
        "version": VERSION, "synthetic": True, "counts_as_result": False,
        "description": "SYNTHETIC mock same-task labels (KAN-48 mock run, 2026-11-25). Generated by "
                       "data/samples/SYNTHETIC_v2/make_corpus.py from the generator's task ids: two sessions with the "
                       "same task are a 'same' pair; same project but different task is 'related' (hard negative: same "
                       "tools, different goal); every other pair is 'different'. Not a labelled real set.",
        "labelled_by": "make_corpus.py (by construction, not a person)",
        "sessions": {sid: {"task": v["task"], "project": v["project"], "note": f"{v['length']} run, {v['commands']} commands, user {v['user']}"}
                     for sid, v in sorted(s.items())},
        "excluded": {},
    }
    split = {
        "description": "SYNTHETIC mock split for the KAN-40 / KAN-52 mock runs (2026-11-25). Session-level, made by "
                       "data/samples/SYNTHETIC_v2/make_corpus.py. Not the real split (that is split_v1.json).",
        "synthetic": True, "counts_as_result": False,
        "dev": sorted(k for k, v in s.items() if v["split"] == "dev"),
        "test": sorted(k for k, v in s.items() if v["split"] == "test"),
        "train": sorted(k for k, v in s.items() if v["split"] == "train"),
        "excluded": {},
    }
    labels = []
    for sid in sorted(s):
        for e in s[sid]["events"]:
            labels.append({"schema_version": "1.0", "recording_id": sid, "idx": e["idx"], "goal": e["goal"],
                           "tool": e["tool"], "result": e["result"], "mistake": e["mistake"], "synthetic": True,
                           "meta": {"status": "synthetic", "source": "make_corpus.py (gold by construction)"}})
    return {
        DERIVED["pairs"]: json.dumps(pairs, indent=2, ensure_ascii=False) + "\n",
        DERIVED["split"]: json.dumps(split, indent=2) + "\n",
        DERIVED["labels"]: "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in labels),
    }


def xml_files(corpus: dict[str, str] | None = None) -> dict[str, str]:
    """``<id>_parsed.xml`` -> text, for --xml-out."""
    corpus = corpus or build()
    return {k[len(XML) + 1:]: v for k, v in corpus.items() if k.startswith(XML + "/")}


def all_files() -> dict[Path, str]:
    """Every committed file (the event XML is not one of them)."""
    corpus = {k: v for k, v in build().items() if not k.startswith(XML + "/")}
    out = {HERE / k: v for k, v in corpus.items()}
    out.update({REPO / k: v for k, v in derive(json.loads(corpus["corpus_SYNTHETIC_v2.json"])).items()})
    return out


def mark_result(path: Path) -> None:
    """Results computed on this corpus never count: say so inside the file, keeping its key order sorted."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc.update({"synthetic": True, "counts_as_result": False, "corpus": f"data/samples/{VERSION}"})
    path.write_text(json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if any committed file differs from a fresh build")
    ap.add_argument("--xml-out", type=Path, metavar="DIR",
                    help="also write the event XML here (keep it outside data/; set AUTODOCS_EVENT_XML_DIR to it)")
    ap.add_argument("--mark-result", type=Path, metavar="JSON",
                    help="label a results file written by a real tool on this corpus as mock: adds synthetic=true, "
                         "counts_as_result=false and the corpus name, then exits")
    a = ap.parse_args(argv)
    if a.mark_result:
        mark_result(a.mark_result)
        return 0
    files = all_files()
    if a.check:
        stale = [str(p.relative_to(REPO)) for p, text in files.items()
                 if not p.is_file() or p.read_text(encoding="utf-8") != text]
        for p in stale:
            print(f"stale: {p}")
        return 1 if stale else 0
    for old in (HERE / "sessions").glob("*") if (HERE / "sessions").is_dir() else ():
        old.unlink()
    for p, text in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    print(f"wrote {len(files)} files ({sum(1 for p in files if p.parent.name == 'sessions')} sessions)")
    if a.xml_out:
        a.xml_out.mkdir(parents=True, exist_ok=True)
        for name, text in xml_files().items():
            (a.xml_out / name).write_text(text, encoding="utf-8")
        print(f"wrote {len(xml_files())} event XML files to {a.xml_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
