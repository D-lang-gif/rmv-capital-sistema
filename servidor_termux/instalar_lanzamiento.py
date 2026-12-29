#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RMV Capital · instalador del lanzamiento real y del retiro interno RMV (Termux).
Idempotente. Respalda con fecha antes de cambiar cualquier archivo. Si algo no compila,
restaura los respaldos y no reinicia nada. No borra datos ni imprime secretos."""
import datetime
import os
import py_compile
import re
import shutil
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
H = Path.home()
API = H / "rmv_capital" / "api"
BIN = H / "rmv_capital" / "bin"
APP = API / "app.py"
SELLO = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
RESP = H / "rmv_capital" / "respaldos" / ("lanzamiento_" + SELLO)
cambios = []   # (archivo, respaldo o None si es nuevo)
avisos = []


def log(*a):
    print(*a, flush=True)


def respaldar(p):
    RESP.mkdir(parents=True, exist_ok=True)
    if p.exists():
        dst = RESP / p.name
        shutil.copy2(p, dst)
        cambios.append((p, dst))
    else:
        cambios.append((p, None))


def restaurar_todo():
    for p, dst in reversed(cambios):
        try:
            if dst is None:
                if p.exists():
                    p.unlink()
            else:
                shutil.copy2(dst, p)
        except Exception as e:
            log("No pude restaurar", p, e)
    log("Se restauraron los respaldos de", RESP)


def compila(p):
    try:
        py_compile.compile(str(p), doraise=True)
        return True
    except Exception as e:
        log("Error de compilación en", p.name, ":", e)
        return False


def escribir(p, texto, modo=None):
    respaldar(p)
    p.write_text(texto, encoding="utf-8")
    if modo:
        os.chmod(p, modo)


if not APP.is_file():
    log("No encuentro", APP, "- no se cambió nada.")
    sys.exit(1)

# 0) respaldo previo de las bases SQLite (no se restauran solas: el instalador no toca datos)
import sqlite3
RESP_DB = H / "rmv_capital" / "respaldos" / ("retiro_" + SELLO)
_bases = []
for _d in (H / "rmv_capital" / "db", H / "rmv_produccion" / "db", H / "rmv_produccion"):
    if _d.is_dir():
        _bases += [p for p in sorted(_d.glob("*.db")) if p.is_file()]
_copiadas = 0
for _b in _bases:
    try:
        RESP_DB.mkdir(parents=True, exist_ok=True)
        os.chmod(RESP_DB, 0o700)
        _dst = RESP_DB / (_b.parent.name + "_" + _b.name)
        _o = sqlite3.connect("file:%s?mode=ro" % _b, uri=True, timeout=15)
        _c = sqlite3.connect(str(_dst))
        _o.backup(_c)
        _c.close(); _o.close()
        os.chmod(_dst, 0o600)
        _copiadas += 1
    except Exception as e:
        avisos.append("No se pudo respaldar %s: %s" % (_b.name, e))
log("[0] respaldo previo de bases de datos:", _copiadas, "en", RESP_DB if _copiadas else "(sin bases)")

# 1) módulo de registro seguro
mod = API / "registro_seguro.py"
nuevo = (AQUI / "registro_seguro.py").read_text(encoding="utf-8")
if not mod.exists() or mod.read_text(encoding="utf-8") != nuevo:
    escribir(mod, nuevo)
    if not compila(mod):
        restaurar_todo(); sys.exit(1)
    log("[1] registro_seguro.py instalado")
else:
    log("[1] registro_seguro.py ya estaba al día")

s = APP.read_text(encoding="utf-8")
original = s

# 2) guardia contra doble registro de rutas (choque api_payout / cep_list_m), sin borrar rutas
GUARDIA = '''

# RMV_GUARDIA_DOBLE_REGISTRO: si un módulo intenta registrar otra vez un endpoint que ya existe
# con otra función, se conserva la ruta original y se ignora la repetida (antes Flask abortaba).
if not getattr(app, "_rmv_guardia_doble_registro", False):
    app._rmv_guardia_doble_registro = True
    _rmv_add_url_rule_original = app.add_url_rule

    def _rmv_add_url_rule(rule, endpoint=None, view_func=None, provide_automatic_options=None, **options):
        _ep = endpoint
        if _ep is None and view_func is not None:
            _ep = getattr(view_func, "__name__", None)
        if view_func is not None and _ep is not None:
            _viejo = app.view_functions.get(_ep)
            if _viejo is not None and _viejo != view_func:
                print("RMV: registro repetido ignorado para endpoint", _ep)
                return None
        return _rmv_add_url_rule_original(rule, endpoint, view_func, provide_automatic_options, **options)

    app.add_url_rule = _rmv_add_url_rule
'''
if "RMV_GUARDIA_DOBLE_REGISTRO" not in s:
    m = re.search(r"^app\s*=\s*Flask\([^\n]*\)\s*$", s, re.M)
    if m:
        s = s[:m.end()] + GUARDIA + s[m.end():]
        log("[2] guardia contra doble registro: se agregará después de crear app")
    else:
        avisos.append("No encontré 'app = Flask(' en app.py; guardia no agregada.")
else:
    log("[2] guardia contra doble registro ya estaba")

# 3) enganche del registro seguro antes de arrancar
HOOK = '''
# RMV_REGISTRO_SEGURO
try:
    import sys as _rs_sys
    _rs_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from registro_seguro import instalar_registro_seguro
    instalar_registro_seguro(app, globals().get("token_requerido"))
    print("OK registro seguro enganchado")
except Exception as _e:
    print("WARN registro seguro no enganchado:", _e)

'''
if "RMV_REGISTRO_SEGURO" not in s:
    m = None
    for marca in ("\nif __name__ == '__main__':", '\nif __name__ == "__main__":'):
        i = s.rfind(marca)
        if i != -1:
            m = i + 1
            break
    if m is None:
        log("No encuentro el final de app.py (if __name__ ...). No se cambió app.py.")
        restaurar_todo(); sys.exit(1)
    s = s[:m] + HOOK + s[m:]
    log("[3] enganche de registro seguro: se agregará antes del arranque")
else:
    log("[3] enganche de registro seguro ya estaba")

if s != original:
    escribir(APP, s)
    if not compila(APP):
        restaurar_todo(); sys.exit(1)

# 3b) módulo de retiro interno RMV
modr = API / "retiro_interno.py"
nuevor = (AQUI / "retiro_interno.py").read_text(encoding="utf-8")
if not modr.exists() or modr.read_text(encoding="utf-8") != nuevor:
    escribir(modr, nuevor)
    if not compila(modr):
        restaurar_todo(); sys.exit(1)
    log("[3b] retiro_interno.py instalado")
else:
    log("[3b] retiro_interno.py ya estaba al día")

s = APP.read_text(encoding="utf-8")
original = s
HOOK_RETIRO = '''
# RMV_RETIRO_INTERNO
try:
    import sys as _ri_sys
    _ri_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from retiro_interno import instalar_retiro_interno
    instalar_retiro_interno(app, globals().get("token_requerido"))
    print("OK retiro interno enganchado")
except Exception as _e:
    print("WARN retiro interno no enganchado:", _e)

'''
if "RMV_RETIRO_INTERNO" not in s:
    m = None
    for marca in ("\nif __name__ == '__main__':", '\nif __name__ == "__main__":'):
        i = s.rfind(marca)
        if i != -1:
            m = i + 1
            break
    if m is None:
        log("No encuentro el final de app.py (if __name__ ...). No se cambió app.py.")
        restaurar_todo(); sys.exit(1)
    s = s[:m] + HOOK_RETIRO + s[m:]
    log("[3c] enganche de retiro interno: se agregará antes del arranque")
else:
    log("[3c] enganche de retiro interno ya estaba")
if s != original:
    escribir(APP, s)
    if not compila(APP):
        restaurar_todo(); sys.exit(1)

# 3c2) verificación de integridad del XML de voucher (solo lectura, ElementTree)
modv = API / "verificar_voucher.py"
nuevov = (AQUI / "verificar_voucher.py").read_text(encoding="utf-8")
if not modv.exists() or modv.read_text(encoding="utf-8") != nuevov:
    escribir(modv, nuevov)
    if not compila(modv):
        restaurar_todo(); sys.exit(1)
    log("[3c2] verificar_voucher.py instalado")
else:
    log("[3c2] verificar_voucher.py ya estaba al día")

s = APP.read_text(encoding="utf-8")
original = s
HOOK_VOUCHER = '''
# RMV_VERIFICAR_VOUCHER
try:
    import sys as _vv_sys
    _vv_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from verificar_voucher import instalar_verificar_voucher
    instalar_verificar_voucher(
        app,
        globals().get("token_requerido"),
        decrypt=globals().get("decrypt"),
        get_db=globals().get("get_db"),
    )
    print("OK verificar voucher enganchado")
except Exception as _e:
    print("WARN verificar voucher no enganchado:", _e)

'''
if "RMV_VERIFICAR_VOUCHER" not in s:
    m = None
    for marca in ("\nif __name__ == '__main__':", '\nif __name__ == "__main__":'):
        i = s.rfind(marca)
        if i != -1:
            m = i + 1
            break
    if m is None:
        log("No encuentro el final de app.py (if __name__ ...). No se cambió app.py.")
        restaurar_todo(); sys.exit(1)
    s = s[:m] + HOOK_VOUCHER + s[m:]
    log("[3c2] enganche de verificación de voucher: se agregará antes del arranque")
else:
    log("[3c2] enganche de verificación de voucher ya estaba")
if s != original:
    escribir(APP, s)
    if not compila(APP):
        restaurar_todo(); sys.exit(1)

# 3c3) Conekta: webhook, libro y helper de órdenes
modc = API / "conekta_pagos.py"
nuevoc = (AQUI / "conekta_pagos.py").read_text(encoding="utf-8")
if not modc.exists() or modc.read_text(encoding="utf-8") != nuevoc:
    escribir(modc, nuevoc)
    if not compila(modc):
        restaurar_todo(); sys.exit(1)
    log("[3c3] conekta_pagos.py instalado")
else:
    log("[3c3] conekta_pagos.py ya estaba al día")

helper_c = API / "crear_pago_conekta.py"
if (AQUI / "crear_pago_conekta.py").is_file():
    nuevoh = (AQUI / "crear_pago_conekta.py").read_text(encoding="utf-8")
    if not helper_c.exists() or helper_c.read_text(encoding="utf-8") != nuevoh:
        escribir(helper_c, nuevoh, 0o755)
        if not compila(helper_c):
            restaurar_todo(); sys.exit(1)
        log("[3c3] crear_pago_conekta.py instalado")
    else:
        log("[3c3] crear_pago_conekta.py ya estaba al día")

cfg_dst = H / "rmv_capital" / "config_conekta.py"
cfg_ejemplo = AQUI / "config_conekta.example.py"
if cfg_ejemplo.is_file() and not cfg_dst.exists():
    cfg_dst.parent.mkdir(parents=True, exist_ok=True)
    cfg_dst.write_text(cfg_ejemplo.read_text(encoding="utf-8"), encoding="utf-8")
    os.chmod(cfg_dst, 0o600)
    log("[3c3] plantilla config_conekta.py creada (sin llaves)")
elif cfg_dst.exists():
    log("[3c3] config_conekta.py ya existe; no se tocó")

s = APP.read_text(encoding="utf-8")
original = s
HOOK_CONEKTA = '''
# RMV_CONEKTA_PAGOS
try:
    import sys as _ck_sys
    _ck_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from conekta_pagos import instalar_conekta
    instalar_conekta(
        app,
        globals().get("token_requerido"),
        encrypt=globals().get("encrypt"),
        decrypt=globals().get("decrypt"),
        get_db=globals().get("get_db"),
        firma_hmac=globals().get("firma_hmac"),
    )
    print("OK conekta enganchado")
except Exception as _e:
    print("WARN conekta no enganchado:", _e)

'''
if "RMV_CONEKTA_PAGOS" not in s:
    m = None
    for marca in ("\nif __name__ == '__main__':", '\nif __name__ == "__main__":'):
        i = s.rfind(marca)
        if i != -1:
            m = i + 1
            break
    if m is None:
        log("No encuentro el final de app.py (if __name__ ...). No se cambió app.py.")
        restaurar_todo(); sys.exit(1)
    s = s[:m] + HOOK_CONEKTA + s[m:]
    log("[3c3] enganche de Conekta: se agregará antes del arranque")
else:
    log("[3c3] enganche de Conekta ya estaba")
if s != original:
    escribir(APP, s)
    if not compila(APP):
        restaurar_todo(); sys.exit(1)

# 3d) revisión previa CORS (OPTIONS) sin token: el navegador del portal la manda antes de cada llamada con sesión.
#     Sin esto, las rutas protegidas contestan 401 al OPTIONS y el navegador bloquea registros, retiros, CEP, etc.
s = APP.read_text(encoding="utf-8")
original = s
if "RMV_OPTIONS_PREFLIGHT" not in s:
    PREFLIGHT = """

# RMV_OPTIONS_PREFLIGHT: responde la revisión previa CORS (OPTIONS) antes de revisar el token.
@app.before_request
def _rmv_options_preflight():
    from flask import request as _rmv_req
    if _rmv_req.method == "OPTIONS":
        return app.make_default_options_response()
    return None
"""
    m = re.search(r"^app\s*=\s*Flask\([^\n]*\)\s*$", s, re.M)
    if m:
        s = s[:m.end()] + PREFLIGHT + s[m.end():]
        log("[3d] respuesta a OPTIONS sin token: se agregará después de crear app")
    else:
        avisos.append("No encontré 'app = Flask(' en app.py; OPTIONS sin token no agregado.")
else:
    log("[3d] respuesta a OPTIONS sin token ya estaba")

# 3e) quitar el enganche duplicado de cep_multiclabe (registraba cep_list_m dos veces)
HOOK_CEP_DOBLE = ("# RMV_CEP_MULTICLABE_HOOK\nfrom cep_multiclabe import registrar_rutas_cep_multiclabe\n"
                  "registrar_rutas_cep_multiclabe(app, token_requerido, DB_PATH, AES_KEY, HMAC_KEY)\n")
if HOOK_CEP_DOBLE in s and "# RMV_CEP_MULTICLABE\n" in s:
    s = s.replace(HOOK_CEP_DOBLE, "", 1)
    log("[3e] enganche duplicado RMV_CEP_MULTICLABE_HOOK quitado")
else:
    # mismo enganche repetido con la misma marca: se deja solo el primero
    _bloque_cep = re.compile(r"\n# RMV_CEP_MULTICLABE\ntry:\n(?:[^\n]*\n)*?except Exception as _e:\n[^\n]*\n")
    _rep = list(_bloque_cep.finditer(s))
    if len(_rep) > 1:
        for _m in reversed(_rep[1:]):
            s = s[:_m.start()] + "\n" + s[_m.end():]
        log("[3e] enganche repetido de cep_multiclabe quitado (%d repetidos)" % (len(_rep) - 1))
    else:
        log("[3e] cep_multiclabe enganchado una sola vez")
if s != original:
    escribir(APP, s)
    if not compila(APP):
        restaurar_todo(); sys.exit(1)

# 4) parche probado de cep_multiclabe.py (idempotente)
cep = API / "cep_multiclabe.py"
if cep.exists():
    c = cep.read_text(encoding="utf-8")
    if "cep_list_m" in c and "in " in c and re.search(r'if\s+"cep_list_m"\s+in\s+\w+\.view_functions', c):
        log("[4] cep_multiclabe.py ya tiene la guardia")
    else:
        mm = re.search(r"(def\s+registrar_rutas_cep_multiclabe\s*\(\s*([A-Za-z_]\w*)[^)]*\)\s*:\s*\n(?:[ \t]*\n)*)([ \t]+)", c)
        if mm:
            guardia = mm.group(3) + 'if "cep_list_m" in ' + mm.group(2) + '.view_functions: return\n'
            c2 = c[:mm.end(1)] + guardia + c[mm.end(1):]
            escribir(cep, c2)
            if not compila(cep):
                restaurar_todo(); sys.exit(1)
            log("[4] guardia agregada a cep_multiclabe.py")
        else:
            avisos.append("cep_multiclabe.py no tiene la forma esperada; no se tocó (la guardia general lo cubre).")
else:
    log("[4] no hay cep_multiclabe.py; nada que parchar")

# 5) vigía, respaldo y restauración
BIN.mkdir(parents=True, exist_ok=True)
for nombre, modo in (("rmv-vigia.sh", 0o755), ("rmv-respaldo.py", 0o755), ("rmv-restaurar.py", 0o755)):
    dst = BIN / nombre
    txt = (AQUI / nombre).read_text(encoding="utf-8")
    if not dst.exists() or dst.read_text(encoding="utf-8") != txt:
        escribir(dst, txt, modo)
log("[5] vigía, respaldo y restauración en", BIN)

# 5b) RMV_VIGIA_SERVICIO: servicio runit rmv-vigia que vigila la API local y el túnel público cada 60 s.
SERVICIO = BIN / "rmv-vigia-servicio.sh"
_txt_serv = (AQUI / "rmv-vigia-servicio.sh").read_text(encoding="utf-8")
if not SERVICIO.exists() or SERVICIO.read_text(encoding="utf-8") != _txt_serv:
    escribir(SERVICIO, _txt_serv, 0o755)
PREFIX_TX = Path(os.environ.get("PREFIX") or "/data/data/com.termux/files/usr")
SVDIR = PREFIX_TX / "var" / "service"
if SVDIR.is_dir() and shutil.which("sv"):
    sd = SVDIR / "rmv-vigia"
    (sd / "log").mkdir(parents=True, exist_ok=True)
    run = sd / "run"
    run_txt = ("#!" + str(PREFIX_TX / "bin" / "sh") + "\n"
               "exec 2>&1\n"
               "command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock\n"
               'exec bash "$HOME/rmv_capital/bin/rmv-vigia-servicio.sh"\n')
    if not run.exists() or run.read_text(encoding="utf-8") != run_txt:
        run.write_text(run_txt, encoding="utf-8")
    os.chmod(run, 0o755)
    logrun = sd / "log" / "run"
    if not logrun.exists():
        logrun.write_text('#!' + str(PREFIX_TX / 'bin' / 'sh') + '\nexec svlogd -tt "$HOME/rmv_capital/logs/sv-rmv-vigia"\n', encoding='utf-8')
        os.chmod(logrun, 0o755)
    (H / "rmv_capital" / "logs" / "sv-rmv-vigia").mkdir(parents=True, exist_ok=True)
    # habilitar al arrancar termux-services: quitar "down" y enlazar en el directorio de arranque
    for nombre in ("rmv-flask", "rmv-tunel", "rmv-vigia"):
        d = SVDIR / nombre
        if not d.is_dir():
            avisos.append("No existe el servicio %s en %s" % (nombre, SVDIR))
            continue
        if (d / "down").exists():
            (d / "down").unlink()
        if shutil.which("sv-enable"):
            subprocess.run(["sv-enable", nombre], check=False)
    log("[5b] servicio rmv-vigia instalado; rmv-flask, rmv-tunel y rmv-vigia habilitados")
else:
    avisos.append("No encontré termux-services (sv); instala: pkg install termux-services")

# comprobación final de compilación
for p in (APP, mod, modr, cep, API / "verificar_voucher.py", API / "conekta_pagos.py"):
    if p.exists() and not compila(p):
        restaurar_todo(); sys.exit(1)

# 5c) arrancar el servicio vigía
if shutil.which("sv") and (SVDIR / "rmv-vigia" / "run").exists():
    subprocess.run(["sv", "up", "rmv-vigia"], check=False)
    subprocess.run(["sv", "restart", "rmv-vigia"], check=False)
    log("[5c] rmv-vigia arriba")

# 6) reinicio de Flask
if shutil.which("sv"):
    subprocess.run(["sv", "restart", "rmv-flask"], check=False)
    log("[6] rmv-flask reiniciado")
else:
    avisos.append("No hay 'sv'; reinicia rmv-flask a mano.")

# 7) vigía: si el servicio runit rmv-vigia quedó instalado, él se encarga (y detiene al vigía viejo
# en segundo plano para no duplicar reinicios). Si no hay termux-services, se usa el vigía viejo.
_servicio_vigia = (SVDIR / "rmv-vigia" / "run").exists()
if not _servicio_vigia:
    subprocess.Popen(["bash", str(BIN / "rmv-vigia.sh")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     stdin=subprocess.DEVNULL, start_new_session=True)
boot = H / ".termux" / "boot"
try:
    boot.mkdir(parents=True, exist_ok=True)
    b = boot / "rmv-vigia-lanzamiento.sh"
    _vigia_boot = ("sv up rmv-vigia\n" if _servicio_vigia
                   else "bash \"$HOME/rmv_capital/bin/rmv-vigia.sh\"\n")
    b.write_text("#!/data/data/com.termux/files/usr/bin/bash\nsleep 25\ncommand -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock\n"
                 "sv up rmv-flask\nsv up rmv-tunel\n" + _vigia_boot, encoding="utf-8")
    os.chmod(b, 0o755)
except Exception as e:
    avisos.append("No se pudo dejar el arranque automático: %s" % e)
log("[7] vigía:" , "servicio rmv-vigia" if _servicio_vigia else "segundo plano")


# 8b) RMV_VERSION_320: versión 3.2.0 en /api/health (solo la cadena de versión de health).
s = APP.read_text(encoding="utf-8")
original = s
_mh = re.search(r"@app\.route\(\s*['\"]/api/health['\"][^\n]*\n(?:[^\n]*\n){0,12}?", s)
if _mh:
    _ini = _mh.start()
    _sig = re.search(r"\n@app\.route|\ndef \w+\(", s[_mh.end():])
    _fin = _mh.end() + (_sig.start() if _sig else len(s) - _mh.end())
    _bloque = s[_ini:_fin]
    _nuevo = re.sub(r"(['\"]version['\"]\s*:\s*['\"])3\.1\.0(['\"])", r"\g<1>3.2.0\g<2>", _bloque, count=1)
    if _nuevo != _bloque:
        s = s[:_ini] + _nuevo + s[_fin:]
        log("[8b] /api/health: versión 3.1.0 -> 3.2.0")
    elif re.search(r"['\"]version['\"]\s*:\s*['\"]3\.2\.0['\"]", _bloque):
        log("[8b] /api/health ya dice 3.2.0")
    else:
        avisos.append("/api/health no tiene la versión 3.1.0 ni 3.2.0; no se tocó.")
else:
    avisos.append("No encontré /api/health en app.py; versión no cambiada.")

# 8c) RMV_ENDURECIMIENTO_ANTES_DE_MAIN: el registro del blueprint banca_soberana_rmv y el bloque
#     ENDURECIMIENTO v1 (_instalar_endpoints) deben quedar ANTES de if __name__ == "__main__".
_guard = None
for marca in ("\nif __name__ == '__main__':", '\nif __name__ == "__main__":'):
    i = s.rfind(marca)
    if i != -1:
        _guard = i + 1
        break
if _guard is not None:
    _despues = s[_guard:]
    _lineas = _despues.splitlines(keepends=True)
    # el bloque del guard llega hasta el final del archivo o hasta código de nivel superior posterior;
    # se considera "después" todo lo que esté tras la última línea indentada del guard.
    _fin_guard = len(_lineas)
    _visto_cuerpo = False
    for _k, _l in enumerate(_lineas[1:], start=1):
        if _l.strip() == "" or _l.startswith((" ", "\t")):
            if _l.strip():
                _visto_cuerpo = True
            continue
        if _visto_cuerpo or _k > 0:
            _fin_guard = _k
            break
    _cola = "".join(_lineas[_fin_guard:])
    if ("banca_soberana_rmv" in _cola) or ("_instalar_endpoints" in _cola) or ("ENDURECIMIENTO" in _cola):
        _antes = s[:_guard]
        s = _antes.rstrip("\n") + "\n\n" + _cola.strip("\n") + "\n\n" + "".join(_lineas[:_fin_guard]).lstrip("\n")
        if not s.endswith("\n"):
            s += "\n"
        log("[8c] bloque banca_soberana_rmv / ENDURECIMIENTO movido antes de if __name__")
    else:
        log("[8c] banca_soberana_rmv / ENDURECIMIENTO ya está antes de if __name__ (o no existe)")
else:
    avisos.append("No encontré if __name__ en app.py; no se revisó el bloque ENDURECIMIENTO.")
if s != original:
    escribir(APP, s)
    if not compila(APP):
        restaurar_todo(); sys.exit(1)

# 8d) RMV_CADENA_HASHES: asegurar la tabla cadena_hashes en rmv.db (CREATE TABLE IF NOT EXISTS).
try:
    import sqlite3 as _sq
    _db = Path(os.environ.get("RMV_DB_PATH", str(H / "rmv_capital" / "db" / "rmv.db"))).expanduser()
    if _db.is_file():
        _cn = _sq.connect(str(_db), timeout=20)
        _cn.execute("""CREATE TABLE IF NOT EXISTS cadena_hashes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            folio TEXT NOT NULL,
            hash_previo TEXT,
            hash_actual TEXT NOT NULL,
            timestamp_utc TEXT)""")
        _cn.commit()
        _cn.close()
        log("[8d] tabla cadena_hashes asegurada en", _db)
    else:
        avisos.append("No encontré la base %s; tabla cadena_hashes no revisada." % _db)
except Exception as e:
    avisos.append("No se pudo asegurar cadena_hashes: %s" % e)

# 8) primer respaldo cifrado
r = subprocess.run([sys.executable, str(BIN / "rmv-respaldo.py")], capture_output=True, text=True)
log("[8]", (r.stdout or r.stderr).strip())


# 9) configuración efectiva de límites (la decide .env.produccion; sin variable o 0 = sin límite)
try:
    sys.path.insert(0, str(API))
    import importlib
    _ri = importlib.import_module("retiro_interno")
    _rs = importlib.import_module("registro_seguro")
    _c = _ri.limites_config()
    def _m(v):
        return ("%d.%02d" % (v // 100, v % 100)) if v else "sin límite"
    log("[9] configuración del servidor:")
    log("    RMV_RETIRO_MAX_POR_RETIRO =", _m(_c["max_retiro_centavos"]))
    log("    RMV_RETIRO_MAX_DIARIO =", _m(_c["max_dia_centavos"]))
    log("    RMV_RETIRO_VIGENCIA_MIN =", (_c["vigencia_seg"] // 60) if _c["vigencia_seg"] else "sin vencimiento")
    log("    RMV_RETIRO_CADUCIDAD_H =", (_c["pendiente_seg"] // 3600) if _c["pendiente_seg"] else "sin caducidad")
    log("    RMV_RETIRO_INTENTOS_PIN =", _c["intentos_pin"] if _c["intentos_pin"] else "sin bloqueo")
    _t = _rs._transfer_max_diario_centavos()
    log("    RMV_TRANSFER_MAX_DIARIO =", _m(_t))
except Exception as e:
    log("[9] no se pudo leer la configuración:", e)

if RESP.exists():
    log("Respaldos de esta instalación:", RESP)
for a in avisos:
    log("AVISO:", a)
log("INSTALACION_OK")
