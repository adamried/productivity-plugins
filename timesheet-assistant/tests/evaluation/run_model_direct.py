#!/usr/bin/env python3
"""Run one frozen-evidence timesheet benchmark via direct API call (no agent overhead)."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.request
import urllib.error
from pathlib import Path
from typing import Any

START_TAG = "<candidate-json>"
END_TAG = "</candidate-json>"

# Provider routing. The endpoint and the name of the key variable come from the
# environment, so no organisation's gateway address is committed here. Point
# the *_BASE_URL variables at a gateway to route through one; the defaults are
# the public vendor endpoints.
PROVIDERS = {
    "anthropic-api": {
        "base_url_env": "TIMESHEET_EVAL_ANTHROPIC_BASE_URL",
        "default_base_url": "https://api.anthropic.com",
        "key_env": "TIMESHEET_EVAL_ANTHROPIC_KEY",
        "transport": "anthropic",
    },
    "openai-api": {
        "base_url_env": "TIMESHEET_EVAL_OPENAI_BASE_URL",
        "default_base_url": "https://api.openai.com/v1",
        "key_env": "TIMESHEET_EVAL_OPENAI_KEY",
        "transport": "openai",
    },
}


def extract_candidate(output: str) -> dict[str, Any]:
    pattern = re.escape(START_TAG) + r"\s*(.*?)\s*" + re.escape(END_TAG)
    matches = re.findall(pattern, output, flags=re.DOTALL)
    if not matches:
        raise ValueError("model output is missing <candidate-json> tags")
    candidate = json.loads(matches[-1])
    if not isinstance(candidate, dict):
        raise ValueError("candidate JSON must be an object")
    return candidate


def _call_anthropic(
    base_url: str, api_key: str, model: str, prompt: str, timeout: int
) -> tuple[str, dict[str, Any]]:
    body: dict[str, Any] = {
        "model": model,
        "max_tokens": 32768,
        "messages": [{"role": "user", "content": prompt}],
    }
    # Models with extended thinking need a larger budget so thinking
    # tokens don't crowd out the visible response.
    if "sonnet-5" in model or "opus-5" in model:
        body["max_tokens"] = 65536
        body["thinking"] = {"type": "enabled", "budget_tokens": 32768}
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        f"{base_url}/v1/messages",
        data=data,
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
    )
    resp = urllib.request.urlopen(req, timeout=timeout)
    result = json.loads(resp.read())
    text = "".join(
        block.get("text", "")
        for block in result.get("content", [])
        if block.get("type") == "text"
    )
    usage = result.get("usage", {})
    return text, usage


def _call_openai(
    base_url: str, api_key: str, model: str, prompt: str, timeout: int
) -> tuple[str, dict[str, Any]]:
    data = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 16384,
    }).encode()
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    resp = urllib.request.urlopen(req, timeout=timeout)
    result = json.loads(resp.read())
    text = result["choices"][0]["message"]["content"]
    usage = result.get("usage", {})
    return text, usage


def call_model(
    provider: str, model: str, prompt: str, timeout: int
) -> tuple[str, float, dict[str, Any]]:
    cfg = PROVIDERS[provider]
    api_key = os.environ[cfg["key_env"]]
    fn = _call_anthropic if cfg["transport"] == "anthropic" else _call_openai
    started = time.monotonic()
    base_url = os.environ.get(cfg["base_url_env"], cfg["default_base_url"]).rstrip("/")
    text, usage = fn(base_url, api_key, model, prompt, timeout)
    elapsed = round(time.monotonic() - started, 3)
    return text, elapsed, usage


# Reuse the same prompt-building logic from run_model.py.
def _import_prompt_builder():
    import sys
    eval_dir = Path(__file__).resolve().parent
    sys.path.insert(0, str(eval_dir))
    from run_model import build_prompt  # noqa: E402
    return build_prompt


def run(
    *,
    provider: str,
    model: str,
    evidence_path: Path,
    output_path: Path,
    plugin_root: Path,
    timeout: int,
) -> dict[str, Any]:
    build_prompt = _import_prompt_builder()
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    prompt = build_prompt(plugin_root, evidence)

    raw_text, elapsed, usage = call_model(provider, model, prompt, timeout)

    raw_path = output_path.with_suffix(".raw.txt")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(raw_text, encoding="utf-8")

    candidate = extract_candidate(raw_text)
    candidate["run"] = {
        **candidate.get("run", {}),
        "provider": provider,
        "model_requested": model,
        "generation_seconds": elapsed,
        "evidence_file": evidence_path.name,
        "runner": "direct",
        "usage": usage,
    }
    output_path.write_text(
        json.dumps(candidate, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return candidate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True, choices=list(PROVIDERS))
    parser.add_argument("--model", required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--plugin-root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
    )
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()

    run(
        provider=args.provider,
        model=args.model,
        evidence_path=args.evidence,
        output_path=args.output,
        plugin_root=args.plugin_root,
        timeout=args.timeout,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
