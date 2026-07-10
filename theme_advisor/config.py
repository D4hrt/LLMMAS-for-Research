"""設定。APIキーやモデル名は .env から読み込む。"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: str = ""
    model: str = "gpt-4o-mini"      # 構造化出力対応モデル。必要なら .env の MODEL= で変更
    num_directions: int = 3          # ①調査プランでいくつ切り口を出すか
    papers_per_direction: int = 5    # 各切り口で取得する論文数(RAG)
    max_revisions: int = 2           # 自己批評ループの最大やり直し回数(Reflexion)
    temperature: float = 0.7

    # 論文検索(RAG)
    source: str = "arxiv"            # "arxiv" or "semanticscholar"。CLIの --source で上書き
    semantic_scholar_api_key: str = ""  # 任意。あるとSemantic Scholarのレート制限が緩む


settings = Settings()
