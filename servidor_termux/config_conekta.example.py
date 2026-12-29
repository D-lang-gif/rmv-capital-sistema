# -*- coding: utf-8 -*-
"""Plantilla local de Conekta. Copia este archivo a ~/rmv_capital/config_conekta.py
y rellena las llaves. Nunca subas config_conekta.py ni pegues llaves en git."""

# Llave privada de Conekta (prueba: key_... de test; producción: la llave live).
CONEKTA_PRIVATE_KEY = ""

# Llave pública de Conekta (opcional; el cobro y el webhook usan la privada y la llave RSA del webhook).
CONEKTA_PUBLIC_KEY = ""

# Llave pública RSA del webhook (la entrega POST https://api.conekta.io/webhook_keys).
# Pega el PEM completo, con BEGIN PUBLIC KEY y END PUBLIC KEY.
CONEKTA_WEBHOOK_PUBLIC_KEY = """"""

# "test" mientras la cuenta está en alta; "live" cuando Conekta active producción.
CONEKTA_MODO = "test"
