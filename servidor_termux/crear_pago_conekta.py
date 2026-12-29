#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Crea una orden Conekta (SPEI, OXXO o checkout con tarjeta) ligada a una cuenta RMV.

Uso en Termux:
  python3 ~/rmv_capital/api/crear_pago_conekta.py --cuenta RMV-MASTER-001 --centavos 15000 --metodo spei
  python3 ~/rmv_capital/api/crear_pago_conekta.py --cuenta RMV-INT-ABCD --centavos 20000 --metodo oxxo --nombre "Ana" --correo ana@ejemplo.mx --telefono 5512345678
  python3 ~/rmv_capital/api/crear_pago_conekta.py --cuenta RMV-MASTER-001 --centavos 9900 --metodo tarjeta
"""
import argparse
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

from conekta_pagos import crear_orden_conekta  # noqa: E402


def main():
    p = argparse.ArgumentParser(description="Crear pago Conekta ligado a una cuenta RMV")
    p.add_argument("--cuenta", required=True, help="Cuenta RMV (metadata.cuenta_rmv)")
    p.add_argument("--centavos", required=True, type=int, help="Monto en centavos (Conekta)")
    p.add_argument("--metodo", required=True, choices=("spei", "oxxo", "tarjeta"))
    p.add_argument("--nombre", default="Cliente RMV")
    p.add_argument("--correo", default="pagos@rmv.local")
    p.add_argument("--telefono", default="5500000000")
    p.add_argument("--concepto", default="Abono RMV Capital")
    args = p.parse_args()
    try:
        orden = crear_orden_conekta(
            cuenta_rmv=args.cuenta,
            centavos=args.centavos,
            metodo=args.metodo,
            nombre=args.nombre,
            correo=args.correo,
            telefono=args.telefono,
            concepto=args.concepto,
        )
    except Exception as e:
        print("ERROR:", e, file=sys.stderr)
        return 1
    print(json.dumps(orden, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
