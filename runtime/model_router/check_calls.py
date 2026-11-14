"""Flag model calls that bypass the router. From runtime/, on the whole repo:

    python -m model_router.check_calls .. --exclude .      # the router's own folder is skipped

A line is allowed if it carries `# router-exempt: <reason>` (e.g. the Model 0 boundary
classifier, which is a small in-process classifier rather than an LLM call).
Exit code 1 when violations are found.
"""

import argparse
import re
import sys
from pathlib import Path

# addresses a local model server listens on: loopback, IPv6 loopback, any interface
_LOCAL = r"(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])"

RULES: list[tuple[str, re.Pattern[str]]] = [
    ("hosted LLM endpoint", re.compile(
        r"api\.openai\.com|api\.anthropic\.com|generativelanguage\.googleapis\.com|openrouter\.ai"
        r"|api\.together\.(?:ai|xyz)|api\.groq\.com|api\.mistral\.ai|api\.typesafe\.ai")),
    ("tunnel / notebook endpoint", re.compile(r"ngrok(?:-free)?\.(?:io|app|dev)|\.trycloudflare\.com|colab\.research")),
    # 11434 is Ollama's port and 11435/11436 the Jev classifier's (old and current default, Laya), so any use
    # is a model call. 8080 is llama.cpp's default but also every demo web server's (the nginx fixtures,
    # golden script, planted-secret set), so it counts when
    #  - a llama-server API path follows it: /v1 (the router's own local_base_url), /completion(s),
    #    /chat/completions, /generate, /infill, /tokenize, /detokenize, /embedding(s), /rerank(ing),
    #    /apply-template, /api/; or
    #  - the address is a whole value, i.e. a base URL stored for later. It starts after a quote, `=`,
    #    a backtick, `:-` or a YAML `key: `, and ends at a quote, `}`, a backtick or the end of the line:
    #    "http://localhost:8080", BASE='127.0.0.1:8080', ${LLAMA_URL:-http://localhost:8080},
    #    LLAMA_URL=http://localhost:8080 (.env, export), base_url: http://localhost:8080 (YAML), and a JS
    #    `http://localhost:8080`. A demo `curl http://localhost:8080 | head` uses the address inside a
    #    command, so it isn't one.
    ("direct local model port", re.compile(
        _LOCAL + r":(?:11434|11435|11436)\b"
        r"|" + _LOCAL + r":8080/(?:v1\b|completions?\b|chat/completions\b|generate\b|infill\b|(?:de)?tokenize\b"
        r"|embeddings?\b|rerank(?:ing)?\b|apply-template\b|api/)"
        r"|(?:[\"'=`]|:-|:[ \t]+)(?:https?://)?" + _LOCAL + r":8080/?(?:[\"'}`]|[ \t]*(?:#.*)?$)")),
    ("LLM SDK client", re.compile(
        r"\b(?:Async)?(?:OpenAI|AzureOpenAI|Anthropic|TypeSafeClient)\s*\(|\blitellm\.(?:a?completion)\b"
        r"|\bollama\.(?:chat|generate)\b")),
    ("in-process LLM", re.compile(
        r"\bllama_cpp\b|\bfrom vllm(?:\.\w+)* import\b|^\s*import vllm\b|\bAutoModelFor(?:CausalLM|Seq2SeqLM)\b"
        r"|pipeline\(\s*[\"'](?:text-generation|text2text-generation|summarization)")),
]
EXEMPT = re.compile(r"#\s*router-exempt:\s*\S")
SUFFIXES = {".py", ".ipynb", ".js", ".ts", ".mjs", ".yaml", ".yml", ".toml", ".env", ".sh"}
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "site-packages"}


def scan(root: Path, exclude: list[Path]) -> list[tuple[Path, int, str, str]]:
    excluded = [p.resolve() for p in exclude]
    files = [root] if root.is_file() else sorted(root.rglob("*"))
    hits = []
    for path in files:
        if not path.is_file() or (path.suffix not in SUFFIXES and path.name != ".env"):
            continue
        if SKIP_DIRS.intersection(path.parts) or any(path.resolve().is_relative_to(e) for e in excluded):
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if EXEMPT.search(line):
                continue
            for label, pattern in RULES:
                if pattern.search(line):
                    hits.append((path, lineno, label, line.strip()[:120]))
                    break
    return hits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--exclude", action="append", type=Path, default=[], help="path to skip (e.g. the router itself)")
    args = parser.parse_args(argv)
    hits = [hit for root in args.paths for hit in scan(root, args.exclude)]
    for path, lineno, label, line in hits:
        print(f"{path}:{lineno}: {label}: {line}")
    if hits:
        print(f"\n{len(hits)} model call(s) bypass the router. Use model_router.client.RouterClient, "
              "or mark a deliberate exception with '# router-exempt: <reason>'.")
        return 1
    print("OK: no model calls bypass the router.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
