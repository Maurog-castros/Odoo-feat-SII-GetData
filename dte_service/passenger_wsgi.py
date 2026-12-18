"""Entrada Passenger del servicio DTE. Se copia a la raíz de la aplicación en cPanel."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from dte_service.wsgi import load_config, make_app  # noqa: E402

application = make_app(load_config(ROOT / ".env"))
