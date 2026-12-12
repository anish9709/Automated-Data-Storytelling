"""Prints the model names your key can use:  python list_models.py"""
import os
from pathlib import Path

from dotenv import load_dotenv

import llm

load_dotenv(Path(__file__).parent / ".env")
settings = llm.settings_from(lambda name, default="": os.getenv(name) or default)
try:
    names = llm.list_models(settings)
except Exception as err:
    raise SystemExit(f"Could not list models: {err}")
print(f"{len(names)} models at {settings['base_url'] or 'api.openai.com'}:\n")
print("\n".join(names))
print("\nCopy one name into OPENAI_MODEL in your .env file. Chat/instruct models work best.")
