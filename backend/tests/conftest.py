# conftest.py
# pytest-Basis-Konfiguration. Setzt vor jedem Test-Lauf ein paar Environment-
# Variablen damit das Backend startet ohne eine echte .env zu brauchen.
# Wichtig: JWT_SECRET_KEY ist ein Dummy nur fuer Tests.
#
# Setup fuer die Testumgebung. Idee und Umsetzung mit Claude (AI) erarbeitet.
# Die sys.path-Manipulation war noetig damit die Tests aus demselben Verzeichnis
# laufen wie das Backend.
# Ausserdem wurde die KI-Code-Vervollstaendigung von PyCharm genutzt wenn die
# Vorschlaege inhaltlich passten.

import os
import sys
from pathlib import Path

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-only-for-pytest")
os.environ.setdefault("DATABASE_URL", "postgresql://dummy:dummy@localhost/dummy")

# backend-Ordner zum Python-Pfad hinzufuegen damit "from main import app" funktioniert
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
