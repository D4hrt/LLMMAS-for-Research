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


def complete(
    system: str,
    user: str,
    schema: type[T],
    model: str | None = None,
    temperature: float | None = None,
) -> T:
    """system/user プロンプトを投げ、schema(Pydantic)にパースして返す。

    これが全エージェント共通の LLM 呼び出し口。schema を変えるだけで
    各エージェントの出力型が切り替わる。model / temperature を渡すと上書きする
    (評価で条件ごとにモデル・温度を撃ち分けるため)。
    一部の推論モデルは temperature を受け付けないので、その場合は温度を外して再試行する。
    """
    temp = settings.temperature if temperature is None else temperature
    kwargs = dict(
        model=model or settings.model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        response_format=schema,
    )
    try:
        resp = _get_client().chat.completions.parse(temperature=temp, **kwargs)
    except Exception as e:  # 推論モデル等が temperature を拒否したら外して再試行
        if "temperature" in str(e).lower():
            resp = _get_client().chat.completions.parse(**kwargs)
        else:
            raise
    msg = resp.choices[0].message
    if msg.parsed is None:
        raise RuntimeError(f"構造化出力に失敗しました (refusal={msg.refusal!r})")
    return msg.parsed
