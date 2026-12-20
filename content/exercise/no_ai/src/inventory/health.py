"""Sonde de la version servie (Station 4 · Livraison).

`python -P -m inventory.health` : l'application l'exécute après chaque déploiement, avec la
roue servie sur `PYTHONPATH` et `INVENTORY_ENV` (`staging` ou `prod`). Code de sortie 0 et un
message court : la version répond. Rien n'écoute, rien ne reste lancé.
"""

from __future__ import annotations

import os
import sys

from inventory.stock import Stock


def check() -> str:
    """Fait tourner le stock sur un article d'essai ; rend le message de la sonde."""
    stock = Stock()
    stock.add("vis", 3, threshold=5)
    if stock.below_threshold() != ["vis"]:
        raise RuntimeError("le seuil d'alerte du stock ne répond pas")
    environment = os.environ.get("INVENTORY_ENV", "local")
    return f"inventory répond ({environment})."


def main() -> int:
    try:
        print(check())
    except Exception as error:  # noqa: BLE001 - la sonde dit pourquoi elle échoue
        print(f"inventory ne répond pas : {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
