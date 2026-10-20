"""Generation backends. Each one takes a prompt and returns the model text
plus token counts, timing only the model call.

- echo:     no model; canned answers, for checking the harness on any laptop
- unsloth:  Model 0 the way the current pipeline loads it (4-bit, CUDA)
- hf:       Model 0 through plain transformers + peft (CUDA, or CPU for KAN-50)
- vllm:     Model 1 the way the current pipeline serves it
"""
import time
from dataclasses import dataclass
from typing import Optional

from . import model0_prompts, model1_prompts

MODEL0_ADAPTER = "Jaiccc/model_0_streaming_timestamp"


@dataclass
class Generation:
    text: str
    prompt_tokens: int
    output_tokens: int
    latency_s: float


class EchoBackend:
    def __init__(self, model: str):
        self.model = model

    def generate(self, prompt: str) -> Generation:
        start = time.perf_counter()
        text = "old event" if self.model == "model0" else '{"annotation": "echo", "depth": 0}'
        return Generation(text, len(prompt.split()), len(text.split()), time.perf_counter() - start)


class Model0TorchBackend:
    """Greedy decoding; the notebook passes temperature=0.1 without
    do_sample, which transformers also treats as greedy."""

    def __init__(
        self, loader: str, device: str, adapter: str = MODEL0_ADAPTER, base_model: Optional[str] = None
    ):
        import torch

        self.torch = torch
        self.device = device
        if loader == "unsloth":
            from unsloth import FastLanguageModel

            self.model, self.tokenizer = FastLanguageModel.from_pretrained(
                model_name=adapter, max_seq_length=4096, load_in_4bit=True
            )
            FastLanguageModel.for_inference(self.model)
        else:
            from peft import AutoPeftModelForCausalLM, PeftModel
            from transformers import AutoModelForCausalLM, AutoTokenizer

            self.tokenizer = AutoTokenizer.from_pretrained(adapter)
            if base_model:
                # e.g. microsoft/phi-4: the adapter's own base is bnb-4bit,
                # which needs CUDA, so CPU runs swap in the full-precision base.
                base = AutoModelForCausalLM.from_pretrained(
                    base_model, device_map=device, torch_dtype="auto"
                )
                self.model = PeftModel.from_pretrained(base, adapter)
            else:
                self.model = AutoPeftModelForCausalLM.from_pretrained(
                    adapter, device_map=device, torch_dtype="auto"
                )
        self.model.eval()

    def _sync(self):
        if self.device.startswith("cuda"):
            self.torch.cuda.synchronize()

    def generate(self, prompt: str) -> Generation:
        inputs = self.tokenizer(prompt, return_tensors="pt").to(self.device)
        input_ids = inputs.input_ids[:, -model0_prompts.MAX_PROMPT_TOKENS :]
        attention_mask = inputs.attention_mask[:, -model0_prompts.MAX_PROMPT_TOKENS :]

        self._sync()
        start = time.perf_counter()
        with self.torch.inference_mode():
            out = self.model.generate(
                input_ids=input_ids,
                attention_mask=attention_mask,
                max_new_tokens=model0_prompts.MAX_NEW_TOKENS,
                do_sample=False,
                use_cache=True,
                pad_token_id=self.tokenizer.eos_token_id,
            )
        self._sync()
        latency = time.perf_counter() - start

        new_tokens = out[0, input_ids.shape[1] :]
        text = self.tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
        return Generation(text, int(input_ids.shape[1]), int(new_tokens.shape[0]), latency)


class Model1VllmBackend:
    def __init__(self, model_id: str = model1_prompts.MODEL_ID, gpu_util: float = 0.6):
        from vllm import LLM, SamplingParams

        self.llm = LLM(
            model=model_id,
            trust_remote_code=True,
            dtype="bfloat16",
            max_model_len=model1_prompts.MAX_MODEL_LEN,
            gpu_memory_utilization=gpu_util,
            disable_log_stats=True,
        )
        self.tokenizer = self.llm.get_tokenizer()
        self.params = SamplingParams(
            temperature=0.0, max_tokens=model1_prompts.MAX_NEW_TOKENS, repetition_penalty=1.2
        )

    def generate(self, prompt: str) -> Generation:
        chat = self.tokenizer.apply_chat_template(
            [{"role": "user", "content": prompt}], tokenize=False, add_generation_prompt=True
        )
        start = time.perf_counter()
        out = self.llm.generate([chat], self.params, use_tqdm=False)[0]
        latency = time.perf_counter() - start
        completion = out.outputs[0]
        return Generation(
            completion.text.strip(), len(out.prompt_token_ids), len(completion.token_ids), latency
        )


def make_backend(
    model: str, backend: str, device: Optional[str] = None, base_model: Optional[str] = None
):
    if backend == "echo":
        return EchoBackend(model)
    if model == "model0" and backend in ("unsloth", "hf"):
        return Model0TorchBackend(backend, device or "cuda", base_model=base_model)
    if model == "model1" and backend == "vllm":
        return Model1VllmBackend()
    raise ValueError(f"backend {backend!r} does not support {model}")
