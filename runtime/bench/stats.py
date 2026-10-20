import math
import os
import platform
from typing import Dict, List, Sequence


def percentile(values: Sequence[float], pct: float) -> float:
    """Nearest-rank percentile."""
    if not values:
        return float("nan")
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def summarize(latencies: List[float], output_tokens: List[int]) -> Dict[str, float]:
    total = sum(latencies)
    return {
        "count": len(latencies),
        "mean_s": total / len(latencies) if latencies else float("nan"),
        "p50_s": percentile(latencies, 50),
        "p90_s": percentile(latencies, 90),
        "p95_s": percentile(latencies, 95),
        "p99_s": percentile(latencies, 99),
        "max_s": max(latencies, default=float("nan")),
        "total_s": total,
        "output_tokens_per_s": sum(output_tokens) / total if total else float("nan"),
    }


def hardware_info() -> Dict[str, object]:
    info: Dict[str, object] = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "processor": platform.processor() or platform.machine(),
        "cpu_count": os.cpu_count(),
    }
    try:
        import psutil

        info["ram_gb"] = round(psutil.virtual_memory().total / 1e9, 1)
    except ImportError:
        pass
    try:
        import torch

        info["torch"] = torch.__version__
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            info["gpu"] = props.name
            info["gpu_count"] = torch.cuda.device_count()
            info["vram_gb"] = round(props.total_memory / 1e9, 1)
            info["cuda"] = torch.version.cuda
    except ImportError:
        pass
    for pkg in ("transformers", "peft", "unsloth", "vllm", "bitsandbytes"):
        try:
            info[pkg] = __import__(pkg).__version__
        except Exception:
            pass
    return info
