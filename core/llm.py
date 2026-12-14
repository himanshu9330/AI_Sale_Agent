"""
Unified LLM gateway for VoltRide AI Sales Agent.

Provides a single `chat()` entry point that:
1. Calls the primary Gemini model via `google-genai`.
2. Retries once with backoff on transient errors.
3. Automatically falls back to Groq (`LLM_FALLBACK_MODEL`) if primary fails.
4. Returns a safe graceful message and flags the lead for human follow-up if both fail.
5. Logs every attempt to `llm_calls` with latency, token counts, and estimated cost.
6. Honours DB-backed admin flags `SIMULATE_PRIMARY_FAILURE` and `SIMULATE_ALL_FAILURE`.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from core import config, db


GRACEFUL_FALLBACK_MESSAGE = (
    "I'm experiencing a brief technical hiccup right now. "
    "I've flagged your conversation for a VoltRide specialist to follow up with you shortly!"
)


def _normalize_schema_for_gemini(schema: dict[str, Any]) -> dict[str, Any]:
    """Strip unsupported JSON-schema keys (like additionalProperties) for Gemini."""
    if not isinstance(schema, dict):
        return schema
    cleaned: dict[str, Any] = {}
    for k, v in schema.items():
        if k in {"additionalProperties", "$schema"}:
            continue
        if k == "properties" and isinstance(v, dict):
            cleaned[k] = {pk: _normalize_schema_for_gemini(pv) for pk, pv in v.items()}
        elif k == "items" and isinstance(v, dict):
            cleaned[k] = _normalize_schema_for_gemini(v)
        else:
            cleaned[k] = v
    return cleaned


def _to_gemini_payload(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
) -> tuple[str | None, list[Any], list[Any] | None]:
    """Convert OpenAI-style messages & tool schemas to google-genai format."""
    from google.genai import types

    system_parts: list[str] = []
    contents: list[Any] = []

    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content") or ""

        if role == "system":
            if content:
                system_parts.append(content)
        elif role == "user":
            contents.append(
                types.Content(role="user", parts=[types.Part.from_text(text=content)])
            )
        elif role == "assistant":
            parts: list[Any] = []
            if content:
                parts.append(types.Part.from_text(text=content))
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function", tc)
                args = fn.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                parts.append(
                    types.Part.from_function_call(name=fn["name"], args=args)
                )
            if parts:
                contents.append(types.Content(role="model", parts=parts))
        elif role == "tool":
            tool_name = msg.get("name", "tool")
            try:
                resp_obj = json.loads(content) if isinstance(content, str) else content
                if not isinstance(resp_obj, dict):
                    resp_obj = {"result": resp_obj}
            except json.JSONDecodeError:
                resp_obj = {"result": content}
            contents.append(
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_function_response(
                            name=tool_name, response=resp_obj
                        )
                    ],
                )
            )

    gemini_tools = None
    if tools:
        declarations = []
        for t in tools:
            fn = t.get("function", t)
            params = _normalize_schema_for_gemini(fn.get("parameters", {}))
            declarations.append(
                types.FunctionDeclaration(
                    name=fn["name"],
                    description=fn.get("description", ""),
                    parameters=params if params else None,
                )
            )
        gemini_tools = [types.Tool(function_declarations=declarations)]

    system_instruction = "\n\n".join(system_parts) if system_parts else None
    return system_instruction, contents, gemini_tools


def _call_gemini(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    model: str,
) -> dict[str, Any]:
    """Execute a single Gemini call via google-genai."""
    if not config.GOOGLE_API_KEY:
        raise RuntimeError("GOOGLE_API_KEY is not configured.")

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=config.GOOGLE_API_KEY)
    system_instruction, contents, gemini_tools = _to_gemini_payload(messages, tools)

    gen_config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        tools=gemini_tools,
        temperature=0.3,
    )

    response = client.models.generate_content(
        model=model,
        contents=contents,
        config=gen_config,
    )

    text_parts: list[str] = []
    tool_calls: list[dict[str, Any]] = []

    candidates = getattr(response, "candidates", None) or []
    if candidates and getattr(candidates[0], "content", None):
        for idx, part in enumerate(candidates[0].content.parts or []):
            if getattr(part, "text", None):
                text_parts.append(part.text)
            fc = getattr(part, "function_call", None)
            if fc:
                tool_calls.append(
                    {
                        "id": f"gemini_call_{idx}",
                        "name": fc.name,
                        "arguments": dict(fc.args or {}),
                    }
                )

    usage = getattr(response, "usage_metadata", None)
    in_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
    out_tok = int(getattr(usage, "candidates_token_count", 0) or 0)

    return {
        "content": "\n".join(text_parts).strip(),
        "tool_calls": tool_calls,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
    }


def _parse_openai_tool_calls(raw_tool_calls: list[Any] | None) -> list[dict[str, Any]]:
    """Normalize OpenAI-compatible tool_calls into internal format."""
    tool_calls: list[dict[str, Any]] = []
    for idx, tc in enumerate(raw_tool_calls or []):
        if isinstance(tc, dict):
            tc_id = tc.get("id") or f"call_{idx}"
            fn = tc.get("function") or {}
            name = fn.get("name", "")
            raw_args = fn.get("arguments") or "{}"
        else:
            tc_id = getattr(tc, "id", None) or f"call_{idx}"
            name = tc.function.name
            raw_args = tc.function.arguments or "{}"

        if isinstance(raw_args, dict):
            parsed_args = raw_args
        else:
            try:
                parsed_args = json.loads(raw_args)
            except json.JSONDecodeError:
                parsed_args = {}

        tool_calls.append(
            {
                "id": tc_id,
                "name": name,
                "arguments": parsed_args,
            }
        )
    return tool_calls


def _call_openrouter(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    model: str,
) -> dict[str, Any]:
    """Execute a chat completion call via OpenRouter's OpenAI-compatible API."""
    if not config.OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not configured.")

    import httpx

    url = f"{config.OPENROUTER_BASE_URL.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/himanshu9330/AI_Sale_Agent",
        "X-Title": "VoltRide AI Sales Agent",
    }
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0.3,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    with httpx.Client(timeout=60.0) as client:
        resp = client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    if "error" in data and not data.get("choices"):
        raise RuntimeError(f"OpenRouter API error: {data['error']}")

    choice = data["choices"][0]["message"]
    tool_calls = _parse_openai_tool_calls(choice.get("tool_calls"))

    usage = data.get("usage") or {}
    in_tok = int(usage.get("prompt_tokens", 0) or 0)
    out_tok = int(usage.get("completion_tokens", 0) or 0)

    return {
        "content": (choice.get("content") or "").strip(),
        "tool_calls": tool_calls,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
    }


def _call_groq(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    model: str,
) -> dict[str, Any]:
    """Execute a fallback call via Groq."""
    if not config.GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is not configured.")

    from groq import Groq

    client = Groq(api_key=config.GROQ_API_KEY)
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0.3,
    }
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"

    response = client.chat.completions.create(**kwargs)
    choice = response.choices[0].message

    tool_calls: list[dict[str, Any]] = []
    for tc in getattr(choice, "tool_calls", None) or []:
        raw_args = tc.function.arguments or "{}"
        try:
            parsed_args = json.loads(raw_args)
        except json.JSONDecodeError:
            parsed_args = {}
        tool_calls.append(
            {
                "id": tc.id,
                "name": tc.function.name,
                "arguments": parsed_args,
            }
        )

    usage = getattr(response, "usage", None)
    in_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
    out_tok = int(getattr(usage, "completion_tokens", 0) or 0)

    return {
        "content": (choice.content or "").strip(),
        "tool_calls": tool_calls,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
    }


def _attempt_and_log(
    fn: Any,
    model: str,
    purpose: str,
    lead_id: int | None,
    simulated_error: str | None,
    db_path: Path | str | None,
) -> tuple[dict[str, Any] | None, float, str | None]:
    """Run an LLM call (or raise simulated error) and log to llm_calls."""
    start = time.perf_counter()
    try:
        if simulated_error:
            raise RuntimeError(simulated_error)
        res = fn()
        latency_ms = (time.perf_counter() - start) * 1000.0
        cost = config.estimate_cost_usd(model, res["input_tokens"], res["output_tokens"])
        db.log_llm_call(
            lead_id=lead_id,
            purpose=purpose,
            model=model,
            latency_ms=latency_ms,
            input_tokens=res["input_tokens"],
            output_tokens=res["output_tokens"],
            cost_usd=cost,
            success=True,
            error=None,
            db_path=db_path,
        )
        return {**res, "cost_usd": cost, "latency_ms": latency_ms}, latency_ms, None
    except Exception as exc:
        latency_ms = (time.perf_counter() - start) * 1000.0
        err_msg = f"{type(exc).__name__}: {exc}"
        db.log_llm_call(
            lead_id=lead_id,
            purpose=purpose,
            model=model,
            latency_ms=latency_ms,
            input_tokens=0,
            output_tokens=0,
            cost_usd=0.0,
            success=False,
            error=err_msg,
            db_path=db_path,
        )
        return None, latency_ms, err_msg


def chat(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    purpose: str = "sales_chat",
    lead_id: int | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """
    Gateway for all LLM calls with retry, Groq fallback, and full DB logging.
    """
    sim_all = db.get_flag("SIMULATE_ALL_FAILURE", default=False, db_path=db_path)
    sim_primary = sim_all or db.get_flag(
        "SIMULATE_PRIMARY_FAILURE", default=False, db_path=db_path
    ) or config.is_primary_failure_simulated()

    primary_model = config.LLM_PRIMARY_MODEL
    fallback_model = config.LLM_FALLBACK_MODEL
    provider = config.get_active_provider()

    def _primary_fn() -> dict[str, Any]:
        if provider == "openrouter":
            return _call_openrouter(messages, tools, primary_model)
        return _call_gemini(messages, tools, primary_model)

    def _fallback_fn() -> dict[str, Any]:
        if provider == "openrouter":
            return _call_openrouter(messages, tools, fallback_model)
        return _call_groq(messages, tools, fallback_model)

    # 1. Primary attempt + 1 retry on transient error
    last_err: str | None = None
    for attempt in range(2):
        sim_msg = (
            "Simulated primary LLM failure (Admin toggle)" if sim_primary else None
        )
        res, latency_ms, err = _attempt_and_log(
            fn=_primary_fn,
            model=primary_model,
            purpose=purpose,
            lead_id=lead_id,
            simulated_error=sim_msg,
            db_path=db_path,
        )
        if res is not None:
            return {
                "content": res["content"],
                "tool_calls": res["tool_calls"],
                "model": primary_model,
                "fallback_used": False,
                "all_failed": False,
                "latency_ms": res["latency_ms"],
                "input_tokens": res["input_tokens"],
                "output_tokens": res["output_tokens"],
                "cost_usd": res["cost_usd"],
            }
        last_err = err
        if attempt == 0:
            time.sleep(0.5 if not sim_primary else 0.05)

    # 2. Automatic fallback to secondary model/provider
    sim_fb_msg = "Simulated all-LLM failure (Admin toggle)" if sim_all else None
    fb_res, _, fb_err = _attempt_and_log(
        fn=_fallback_fn,
        model=fallback_model,
        purpose=f"{purpose}_fallback",
        lead_id=lead_id,
        simulated_error=sim_fb_msg,
        db_path=db_path,
    )
    if fb_res is not None:
        return {
            "content": fb_res["content"],
            "tool_calls": fb_res["tool_calls"],
            "model": fallback_model,
            "fallback_used": True,
            "all_failed": False,
            "latency_ms": fb_res["latency_ms"],
            "input_tokens": fb_res["input_tokens"],
            "output_tokens": fb_res["output_tokens"],
            "cost_usd": fb_res["cost_usd"],
        }

    # 3. Both failed: return safe message and flag lead for human follow-up
    combined_err = f"Primary ({last_err}) & Fallback ({fb_err})"
    if lead_id is not None:
        try:
            db.create_escalation(
                lead_id=lead_id,
                reason=f"LLM outage during {purpose}: {combined_err}",
                status="open",
                db_path=db_path,
            )
            db.update_lead(lead_id, status="needs_human_followup", db_path=db_path)
        except Exception:
            pass

    return {
        "content": GRACEFUL_FALLBACK_MESSAGE,
        "tool_calls": [],
        "model": "graceful_fallback",
        "fallback_used": True,
        "all_failed": True,
        "latency_ms": 0.0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_usd": 0.0,
        "error": combined_err,
    }
