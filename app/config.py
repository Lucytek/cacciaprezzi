"""Impostazioni del server: si cambiano con le variabili d'ambiente del servizio."""
import os
from pathlib import Path

from . import published

STATIC = published.folder(Path(__file__).resolve().parent.parent)
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8787"))
CHECK_HOURS = float(os.environ.get("CHECK_HOURS", "6"))

PHONE_API = "/api/phone/"  # indirizzi dell'app iPhone, che non ha account
APP_VERSION = "2.0.2"
