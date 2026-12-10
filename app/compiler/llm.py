"""Async instructor LLM compiler client with primary/fallback and validator repair."""

import asyncio
import logging
import os
from time import monotonic
from typing import Any

import instructor
from openai import AsyncOpenAI

from app.compiler.convert import ConversionError, nodes_to_condition
from app.compiler.outcome import parse_outcome
from app.compiler.prompt import build_system_prompt, build_user_prompt
from app.compiler.schema import LLMRule
from app.compiler.validators import validate_compiled
from app.config import get_settings
from app.contracts.rules import RuleBody, Then

logger = logging.getLogger(__name__)

# Seconds after compile start at which tier N (primary, fallback, tertiary) launches if no earlier tier has answered.
# gpt-4.1 p95 is ~3.1 s, so hedging at 3.5 s pays for a second model only on slow calls; failures still launch at once.
_HEDGE_DELAYS_S = (0.0, 3.5, 4.5)
# Prefer OpenAI's own endpoint on OpenRouter so its prompt cache (75% off the ~5.5k-token system prompt) can hit.
_OPENROUTER_EXTRA_BODY = {"provider": {"order": ["openai"], "allow_fallbacks": True}}


def _ensure_provider_env(model: str, openai_key: str | None, google_key: str | None) -> None:
    """Populate provider API key env vars from Settings if not already exported."""
    if model.startswith("openai/") and openai_key:
        if not os.environ.get("OPENAI_API_KEY"):
            os.environ["OPENAI_API_KEY"] = openai_key
        if openai_key.startswith("sk-or-v1-") and not os.environ.get("OPENAI_BASE_URL"):
            os.environ["OPENAI_BASE_URL"] = "https://openrouter.ai/api/v1"
    elif model.startswith("google/") and google_key and not os.environ.get("GOOGLE_API_KEY"):
        os.environ["GOOGLE_API_KEY"] = google_key


def _has_key_for_model(
    model: str,
    openai_key: str | None,
    google_key: str | None,
    groq_key: str | None = None,
    openrouter_key: str | None = None,
) -> bool:
    if model.startswith("groq/"):
        return bool(groq_key or os.environ.get("GROQ_API_KEY"))
    if model.startswith("openrouter/"):
        return bool(openrouter_key or openai_key or os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY"))
    if model.startswith("openai/"):
        return bool(openai_key or os.environ.get("OPENAI_API_KEY"))
    if model.startswith("google/"):
        return bool(google_key or os.environ.get("GOOGLE_API_KEY"))
    return bool(groq_key or google_key or openrouter_key or openai_key)


class LLMCompilerClient:
    """Lazy async LLM client wrapping primary/fallback/tertiary providers via instructor."""

    def __init__(
        self,
        primary_model: str | None = None,
        fallback_model: str | None = None,
        tertiary_model: str | None = None,
        call_timeout_s: float | None = None,
    ) -> None:
        settings = get_settings()
        self.primary_model = primary_model or settings.llm_model
        self.fallback_model = fallback_model or settings.llm_fallback_model
        self.tertiary_model = tertiary_model or settings.llm_tertiary_model
        self.call_timeout_s = call_timeout_s or settings.llm_call_timeout_s
        self._openai_key = settings.openai_api_key
        self._google_key = settings.google_api_key
        self._groq_key = settings.groq_api_key
        self._openrouter_key = settings.openrouter_api_key
        self._clients: dict[str, Any] = {}
        self._openrouter_raw: AsyncOpenAI | None = None

    def _get_client(self, model: str) -> Any | None:
        if model in self._clients:
            return self._clients[model]
        if not _has_key_for_model(
            model,
            self._openai_key,
            self._google_key,
            self._groq_key,
            self._openrouter_key,
        ):
            return None
        try:
            if model.startswith("groq/"):
                key = self._groq_key or os.environ.get("GROQ_API_KEY")
                raw = AsyncOpenAI(api_key=key, base_url="https://api.groq.com/openai/v1")
                client = instructor.from_openai(
                    raw,
                    model=model.removeprefix("groq/"),
                    mode=instructor.Mode.JSON,
                )
            elif model.startswith("openrouter/"):
                key = self._openrouter_key or self._openai_key or os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")
                raw = AsyncOpenAI(api_key=key, base_url="https://openrouter.ai/api/v1")
                self._openrouter_raw = raw
                client = instructor.from_openai(raw, model=model.removeprefix("openrouter/"))
            else:
                _ensure_provider_env(model, self._openai_key, self._google_key)
                client = instructor.from_provider(model, async_client=True)
        except Exception as exc:
            logger.warning("Failed to initialize instructor client for %s: %s", model, exc)
            return None
        self._clients[model] = client
        return client

    async def warmup(self) -> None:
        """Pre-build prompt, initialize provider clients, and warm TLS pool before traffic."""
        build_system_prompt()
        for model in (self.primary_model, self.fallback_model, self.tertiary_model):
            if model:
                await asyncio.to_thread(self._get_client, model)
        if self._openrouter_raw is not None:
            try:
                await asyncio.wait_for(self._openrouter_raw.models.list(), timeout=2.0)
            except Exception as exc:
                logger.debug("OpenRouter warmup ignored: %s", exc)

    async def _call_provider(
        self,
        model: str,
        client: Any,
        messages: list[dict[str, str]],
        timeout_s: float,
    ) -> LLMRule:
        return await asyncio.wait_for(
            client.chat.completions.create(
                messages=messages,
                response_model=LLMRule,
                temperature=0,
                max_retries=1,
                **({"extra_body": _OPENROUTER_EXTRA_BODY} if model.startswith("openrouter/openai/") else {}),
            ),
            timeout=max(0.1, timeout_s),
        )

    def _finalize_llm_rule(self, text: str, llm_rule: LLMRule) -> tuple[RuleBody | None, list[str]]:
        try:
            cond = nodes_to_condition(llm_rule.root, llm_rule.nodes)
        except ConversionError as exc:
            return None, [f"Condition conversion error: {exc}"]

        decision = llm_rule.decision
        reason = llm_rule.reason
        freeze = llm_rule.freeze
        stop = llm_rule.stop

        parsed = parse_outcome(text)
        if parsed.confident:
            if (decision, reason, freeze, stop) != (
                parsed.decision,
                parsed.reason,
                parsed.freeze,
                parsed.stop,
            ):
                logger.warning(
                    "Overriding LLM outcome (%s, %s, freeze=%s, stop=%s) with deterministic outcome (%s, %s, freeze=%s, stop=%s)",
                    decision,
                    reason,
                    freeze,
                    stop,
                    parsed.decision,
                    parsed.reason,
                    parsed.freeze,
                    parsed.stop,
                )
            decision = parsed.decision
            reason = parsed.reason
            freeze = parsed.freeze
            stop = parsed.stop

        then = Then(decision=decision, reason=reason, freeze=freeze)
        errors = validate_compiled(text, cond, then, stop)
        if errors:
            return None, errors
        return RuleBody(when=cond, then=then, stop=stop), []

    async def _attempt(
        self,
        model: str,
        client: Any,
        text: str,
        messages: list[dict[str, str]],
        deadline: float,
        repair: bool,
    ) -> tuple[RuleBody | None, list[str]]:
        """One provider: call, validate, and (primary only) one repair round, all within `deadline`."""
        llm_rule = await self._call_provider(model, client, messages, deadline - monotonic())
        body, errs = self._finalize_llm_rule(text, llm_rule)
        if body is not None or not repair or deadline - monotonic() <= 1.5:
            return body, errs
        repair_messages = [
            *messages,
            {"role": "assistant", "content": llm_rule.model_dump_json()},
            {
                "role": "user",
                "content": "Validation failed. Fix ONLY these errors and output a corrected LLMRule:\n- "
                + "\n- ".join(errs),
            },
        ]
        llm_rule_2 = await self._call_provider(model, client, repair_messages, deadline - monotonic())
        return self._finalize_llm_rule(text, llm_rule_2)

    async def compile_one(
        self,
        text: str,
        deadline: float,
        validator_feedback: list[str] | None = None,
    ) -> tuple[RuleBody | None, str, list[str]]:
        """Compile one rule within `deadline`, hedging primary -> fallback -> tertiary.

        A sequential chain cannot fit a 5.5 s budget when one call takes 3-5 s, so each
        next provider starts after its hedge delay, or at once when an earlier one fails.
        The first valid result wins; the rest are cancelled.
        """
        messages: list[dict[str, str]] = [
            {"role": "system", "content": build_system_prompt()},
            {"role": "user", "content": build_user_prompt(text)},
        ]
        if validator_feedback:
            messages.append(
                {
                    "role": "user",
                    "content": "Fix these validation errors from the previous attempt:\n- "
                    + "\n- ".join(validator_feedback),
                }
            )

        labels = {self.primary_model: "Primary", self.fallback_model: "Fallback"}
        if self.tertiary_model:
            labels.setdefault(self.tertiary_model, "Tertiary")
        tiers: list[tuple[str, Any]] = []
        last_errors: list[str] = []
        for model in labels:
            client = self._get_client(model)
            if client is not None:
                tiers.append((model, client))
            elif model == self.primary_model:
                last_errors = [f"Primary LLM client unavailable ({model})"]
        if not tiers:
            return None, "failed", last_errors or ["No LLM provider succeeded"]

        t0 = monotonic()
        pending: dict[asyncio.Task[tuple[RuleBody | None, list[str]]], str] = {}
        next_idx = 0

        def _launch() -> None:
            nonlocal next_idx
            model, client = tiers[next_idx % len(tiers)]
            next_idx += 1
            task = asyncio.create_task(
                self._attempt(model, client, text, messages, deadline, repair=next_idx == 1)
            )
            pending[task] = model

        try:
            _launch()
            while pending:
                now = monotonic()
                if now >= deadline:
                    last_errors = last_errors or ["Compile budget exhausted"]
                    break
                wait_s = deadline - now
                if next_idx < len(tiers):
                    wait_s = min(wait_s, max(0.0, t0 + _HEDGE_DELAYS_S[next_idx] - now))
                done, _ = await asyncio.wait(pending, timeout=wait_s, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    model = pending.pop(task)
                    try:
                        body, errs = task.result()
                    except Exception as exc:
                        logger.warning("%s LLM (%s) failed: %r", labels[model], model, exc)
                        body, errs = None, [f"{labels[model]} LLM error: {exc!r}"]
                    else:
                        if body is None:
                            logger.warning("%s LLM (%s) rejected: %s", labels[model], model, "; ".join(errs))
                    if body is not None:
                        return body, f"llm:{model}", []
                    last_errors = errs
                hedge_due = next_idx < len(tiers) and monotonic() >= t0 + _HEDGE_DELAYS_S[next_idx]
                if next_idx < len(tiers) and (done or hedge_due or not pending):
                    _launch()
                elif not pending and next_idx < 2 * len(tiers) and deadline - monotonic() > 1.0:
                    # Every tier failed fast (bad output, 5xx): LLM output varies, so retry while budget remains.
                    _launch()
        finally:
            for task in pending:
                task.cancel()

        return None, "failed", last_errors or ["No LLM provider succeeded"]
