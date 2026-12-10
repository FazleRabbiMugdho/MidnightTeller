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
                client = instructor.from_openai(raw, model=model.removeprefix("openrouter/"))
            else:
                _ensure_provider_env(model, self._openai_key, self._google_key)
                client = instructor.from_provider(model, async_client=True)
        except Exception as exc:
            logger.warning("Failed to initialize instructor client for %s: %s", model, exc)
            return None
        self._clients[model] = client
        return client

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

    async def compile_one(
        self,
        text: str,
        deadline: float,
        validator_feedback: list[str] | None = None,
    ) -> tuple[RuleBody | None, str, list[str]]:
        """Compile a single rule text within `deadline` using primary -> repair -> fallback."""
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

        last_errors: list[str] = []
        primary = self._get_client(self.primary_model)
        if primary is not None:
            rem = deadline - monotonic()
            if rem > 0.2:
                try:
                    llm_rule = await self._call_provider(
                        self.primary_model,
                        primary,
                        messages,
                        min(self.call_timeout_s, rem),
                    )
                    body, errs = self._finalize_llm_rule(text, llm_rule)
                    if body is not None:
                        return body, f"llm:{self.primary_model}", []
                    last_errors = errs

                    # Single repair attempt on primary if sufficient budget remains
                    rem = deadline - monotonic()
                    if rem > 1.5:
                        repair_messages = [
                            *messages,
                            {"role": "assistant", "content": llm_rule.model_dump_json()},
                            {
                                "role": "user",
                                "content": "Validation failed. Fix ONLY these errors and output a corrected LLMRule:\n- "
                                + "\n- ".join(errs),
                            },
                        ]
                        llm_rule_2 = await self._call_provider(
                            self.primary_model,
                            primary,
                            repair_messages,
                            min(self.call_timeout_s, rem),
                        )
                        body2, errs2 = self._finalize_llm_rule(text, llm_rule_2)
                        if body2 is not None:
                            return body2, f"llm:{self.primary_model}", []
                        last_errors = errs2
                except Exception as exc:
                    logger.warning("Primary LLM (%s) failed: %s", self.primary_model, exc)
                    last_errors = [f"Primary LLM error: {exc}"]
        else:
            last_errors = [f"Primary LLM client unavailable ({self.primary_model})"]

        fallback = self._get_client(self.fallback_model)
        rem = deadline - monotonic()
        if fallback is not None and rem > 0.8:
            try:
                llm_fb = await self._call_provider(
                    self.fallback_model,
                    fallback,
                    messages,
                    min(self.call_timeout_s, rem),
                )
                body_fb, errs_fb = self._finalize_llm_rule(text, llm_fb)
                if body_fb is not None:
                    return body_fb, f"llm:{self.fallback_model}", []
                last_errors = errs_fb
            except Exception as exc:
                logger.warning("Fallback LLM (%s) failed: %s", self.fallback_model, exc)
                last_errors = [f"Fallback LLM error: {exc}"]

        if self.tertiary_model:
            tertiary = self._get_client(self.tertiary_model)
            rem = deadline - monotonic()
            if tertiary is not None and rem > 0.8:
                try:
                    llm_t = await self._call_provider(
                        self.tertiary_model,
                        tertiary,
                        messages,
                        min(self.call_timeout_s, rem),
                    )
                    body_t, errs_t = self._finalize_llm_rule(text, llm_t)
                    if body_t is not None:
                        return body_t, f"llm:{self.tertiary_model}", []
                    last_errors = errs_t
                except Exception as exc:
                    logger.warning("Tertiary LLM (%s) failed: %s", self.tertiary_model, exc)
                    last_errors = [f"Tertiary LLM error: {exc}"]

        return None, "failed", last_errors or ["No LLM provider succeeded"]
