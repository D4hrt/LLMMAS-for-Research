"""OpenAI 呼び出しの薄いラッパ。構造化出力(Pydantic)を1関数で扱う。"""
from typing import TypeVar
from openai import OpenAI
from pydantic import BaseModel

from .config import settings

T = TypeVar("T", bound=BaseModel)

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        if not settings.openai_api_key:
            raise RuntimeError(
                "OPENAI_API_KEY が未設定です。.env に OPENAI_API_KEY=... を書いてください。"
            )
        _client = OpenAI(api_key=settings.openai_api_key)
    return _client


def complete(system: str, user: str, schema: type[T]) -> T:
    """system/user プロンプトを投げ、schema(Pydantic)にパースして返す。

    これが全エージェント共通の LLM 呼び出し口。schema を変えるだけで
    各エージェントの出力型が切り替わる。
    """
    resp = _get_client().chat.completions.parse(
        model=settings.model,
        temperature=settings.temperature,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        response_format=schema,
    )
    msg = resp.choices[0].message
    if msg.parsed is None:
        raise RuntimeError(f"構造化出力に失敗しました (refusal={msg.refusal!r})")
    return msg.parsed
