"""KAN-55: all model calls in the pipeline go through the router."""

import httpx
from fastapi.testclient import TestClient

from conftest import FakeClassifier, make_router, signals
from model_router.app import create_app
from model_router.check_calls import main as check_main, scan
from model_router.client import RouterClient

BYPASSES = {
    "openai_direct.py": "from openai import OpenAI\nclient = OpenAI()\n",
    "anthropic_url.py": 'URL = "https://api.anthropic.com/v1/messages"\n',
    "ngrok.py": 'MODEL_URL = "https://abcd-1234.ngrok-free.app/generate"\n',
    "llamacpp_port.py": 'requests.post("http://localhost:8080/v1/chat/completions", json=body)\n',
    "hf_local.py": "from transformers import AutoModelForCausalLM\n",
    "hf_pipe.py": 'gen = pipeline("text-generation", model="microsoft/phi-4")\n',
    "jev_direct.py": "from typesafe_sdk import TypeSafeClient\nc = TypeSafeClient()\n",
    "vllm_submodule.py": "from vllm.sampling_params import GuidedDecodingParams\n",
    "vllm_module.py": "    import vllm\n",
    "llamacpp_completion.py": 'requests.post("http://127.0.0.1:8080/completion", json=body)\n',
    "ollama_port.py": 'OLLAMA = "http://localhost:11434"\n',
    # a llama.cpp base URL stored for later, with the path added at the call (round-5 N14)
    "llamacpp_base.py": 'LLAMA = "http://localhost:8080"\nrequests.post(LLAMA + "/completion", json=body)\n',
    "llamacpp_fstring.py": 'base = "127.0.0.1:8080"\nrequests.post(f"http://{base}/completion", json=body)\n',
    "llamacpp_default.sh": 'LLAMA_URL=${LLAMA_URL:-http://localhost:8080}; curl "$LLAMA_URL/completion"\n',
    "llamacpp_any_interface.py": "URL = 'http://0.0.0.0:8080/'\n",
    # round 6 (R6-scrub-4): unquoted base URLs, JS templates and llama-server's routes without /v1
    ".env": "LLAMA_URL=http://localhost:8080\n",
    "llamacpp_export.sh": 'export LLAMA_URL=http://127.0.0.1:8080\ncurl "$LLAMA_URL/completion" -d @req.json\n',
    "llamacpp_yaml.yaml": "llm:\n  base_url: http://localhost:8080  # llama-server\n",
    "llamacpp_template.js": "const base = `http://localhost:8080`;\nfetch(`${base}/completion`, {method: 'POST'});\n",
    "llamacpp_chat.py": 'requests.post("http://localhost:8080/chat/completions", json=body)\n',
    "llamacpp_rerank.py": 'requests.post("http://localhost:8080/rerank", json=body)\n',
    "llamacpp_detokenize.py": 'requests.post("http://127.0.0.1:8080/detokenize", json=body)\n',
    # round 6 (R6-ci-9): Laya, the Jev-compatible classifier, on its current default port
    "laya_direct.py": 'httpx.post("http://localhost:11436/v1/systemone", json=body)\n',
}

# Port 8080 is also every demo web server's port. None of these is a model call.
NOT_MODEL_CALLS = {
    "nginx_fixture.py": 'c_curl = s.cmd("curl -sI http://localhost:8080 | head -1", "HTTP/1.1 200 OK")\n',
    "health.py": 'root("curl -s localhost:8080/health")\n',
    "script.sh": "sh_run 'curl -sI http://localhost:8080 | head -1'\n",
    # the other demo lines in the repo, as they are (planted set, golden script comment, procedures test)
    "planted.py": '                 "https://github.com/copyleft-ai/asciinema-annotator.git", "localhost:8080/health",\n',
    "golden_comment.sh": "# Step 4: Ran `curl -sI http://localhost:8080 | head -1`.  [imp-61f28cd04a26#c6]\n",
    "procedures.py": '        "edit", "sudo nginx -t", "sudo systemctl reload nginx", "curl -sI http://localhost:8080 | head -1"]\n',
    "docker_run.sh": "docker run -p 8080:80 nginx && curl -s localhost:8080/ | head\n",
    "readme_note.sh": "# open http://localhost:8080 in a browser\n",
}


def test_checker_flags_every_bypass(tmp_path):
    for name, code in BYPASSES.items():
        (tmp_path / name).write_text(code)
    flagged = {path.name for path, *_ in scan(tmp_path, [])}
    assert flagged == set(BYPASSES)
    assert check_main([str(tmp_path)]) == 1


def test_checker_ignores_port_8080_without_a_model_api_path(tmp_path):
    for name, code in NOT_MODEL_CALLS.items():
        (tmp_path / name).write_text(code)
    assert scan(tmp_path, []) == []
    assert check_main([str(tmp_path)]) == 0


def test_checker_accepts_router_calls_and_exemptions(tmp_path):
    (tmp_path / "tagger.py").write_text(
        "from model_router.client import RouterClient\n"
        "llm = RouterClient()\n"
        'reply = llm.chat(msgs, task="tag_event")\n'
    )
    (tmp_path / "model0.py").write_text(
        "from transformers import AutoModelForCausalLM  # router-exempt: Model 0 boundary classifier, CPU-only\n"
    )
    assert scan(tmp_path, []) == [] and check_main([str(tmp_path)]) == 0


def test_checker_exclude_skips_router_package(tmp_path):
    router_dir = tmp_path / "model_router"
    router_dir.mkdir()
    (router_dir / "classifier.py").write_text("c = TypeSafeClient()\n")
    assert scan(tmp_path, [router_dir]) == []


def test_router_client_round_trip():
    """A pipeline stage using RouterClient gets the reply plus the routing decision."""
    router, local, cloud, _ = make_router(classifier=FakeClassifier(signals(complexity=1.9)))
    app_client = TestClient(create_app(router))

    def forward(request: httpx.Request) -> httpx.Response:
        r = app_client.post(request.url.path, content=request.content, headers={"content-type": "application/json"})
        return httpx.Response(r.status_code, json=r.json(), headers=dict(r.headers))

    llm = RouterClient("http://router.test", transport=httpx.MockTransport(forward))
    reply = llm.chat([{"role": "user", "content": "Generate a Dockerfile"}], task="generate_artifact", temperature=0)
    assert (reply.text, reply.target, reply.rule, reply.model) == ("from cloud", "cloud", "complex", "cloud-model")
    assert cloud.payloads[0]["temperature"] == 0 and "task" not in cloud.payloads[0]
