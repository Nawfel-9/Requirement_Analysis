from pydantic import BaseModel
import os

class AppConfig(BaseModel):
    model: str = os.getenv("MODEL", "llama3.1:8b")
    embed_model: str = os.getenv("EMBED_MODEL", "nomic-embed-text")
    storage_dir: str = os.getenv("STORAGE_DIR", "/data")
    lexicon_file: str = os.getenv("LEXICON_FILE", "automotive_types.yaml")


config = AppConfig()
