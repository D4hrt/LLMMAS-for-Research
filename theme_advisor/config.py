"""設定。APIキーやモデル名は .env から読み込む。"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: str = ""
    model: str = "gpt-4o-mini"      # 構造化出力対応モデル。必要なら .env の MODEL= で変更
    num_seed_queries: int = 4        # ①検索プランで撒く種クエリの本数(広く集めるため)
    papers_per_query: int = 8        # 種クエリ1本あたり取得する論文数
    num_directions: int = 3          # ②クラスタリングで立ち上げる方向性の目安数
    max_revisions: int = 2           # 自己批評ループの最大やり直し回数(Reflexion)
    temperature: float = 0.7

    # 論文検索(RAG)
    source: str = "arxiv"            # "arxiv" or "semanticscholar"。CLIの --source で上書き
    semantic_scholar_api_key: str = ""  # 任意。あるとSemantic Scholarのレート制限が緩む


settings = Settings()
