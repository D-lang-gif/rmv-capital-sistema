import { FormEvent, useState } from "react";
import { enviarSolicitudRegistro, type SolicitudGuardada } from "@/lib/banca/registro";
import { ArrowLeft, BookOpenText, Eye, EyeOff, Loader2, LogIn, ShieldCheck, UserPlus } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { toast } from "sonner";
import { iniciarSesion } from "@/lib/acceso/sesion";
import { VERSION } from "@/lib/nexus/config";
import { useNexusStore } from "@/lib/nexus/store";
import { LOGO_BANNER, MARCA } from "./marca";
import { TestimonioView } from "./testimonio";

export function LoginScreen() {
  const entrar = useNexusStore((s) => s.entrar);
  const [user, setUser] = useState("");
  const [pass, setPass] = useState("");
  const [ver, setVer] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [registro, setRegistro] = useState(false);
  const [testimonio, setTestimonio] = useState(() => typeof location !== "undefined" && location.hash === "#/testimonio");

  function verTestimonio(v: boolean) {
    setTestimonio(v);
    try {
      history.replaceState(null, "", v ? "#/testimonio" : location.pathname + location.search);
    } catch {
      /* sin historial */
    }
    window.scrollTo(0, 0);
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!user.trim() || !pass) {
      setError("Escribe usuario y contraseña.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const r = await iniciarSesion(user, pass);
      if (r.ok) {
        setPass("");
        if (r.rol === "admin") {
          entrar("admin");
          // Aviso no bloqueante: un modal oscuro tapaba el Escritorio en el teléfono.
          if (r.aviso) toast.message("Nube sin conexión", { description: r.aviso, duration: 8000 });
        } else entrar("usuario", r.uid, r.origen === "api" ? "api" : "nube");
      } else {
        await new Promise((res) => setTimeout(res, 350));
        setError(r.error);
      }
    } catch {
      setError("Este navegador no puede verificar la contraseña (abre la página con https o localhost).");
    } finally {
      setBusy(false);
    }
  }

  if (registro) {
    return (
      <div className="nexus-grid nexus-vignette relative flex min-h-dvh flex-col">
        <div className="h-px w-full bg-gradient-to-r from-[#00d4aa] to-[#00a3e0] opacity-70" />
        <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-5 py-12">
          <RegistroPublico onVolver={() => setRegistro(false)} />
        </main>
      </div>
    );
  }

  if (testimonio) {
    return (
      <div className="nexus-grid nexus-vignette relative flex min-h-dvh flex-col">
        <main className="flex w-full flex-1 flex-col px-5 py-10">
          <TestimonioView onVolver={() => verTestimonio(false)} />
        </main>
      </div>
    );
  }

  return (
    <div className="nexus-grid nexus-vignette relative flex min-h-dvh flex-col">
      <div className="h-px w-full bg-gradient-to-r from-[#00d4aa] to-[#00a3e0] opacity-70" />
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-5 py-12">
        <div className="mb-8 flex flex-col items-center text-center">
          <div className="w-full overflow-hidden rounded-2xl border border-[#e0b15c]/40 shadow-[0_0_40px_rgba(224,177,92,0.18)]">
            <img src={LOGO_BANNER} alt="RMV Capital Soberano" className="block h-auto w-full" data-testid="logo-banner" />
          </div>
          <span className="mt-5 inline-flex items-center gap-1.5 rounded-full border border-[#e0b15c]/50 bg-[#e0b15c]/10 px-3 py-1 text-[10px] font-semibold tracking-[0.24em] text-[#e0b15c]">
            <ShieldCheck className="size-3" /> BANCA SOBERANA
          </span>
          <h1 className="mt-3 text-3xl font-extrabold tracking-tight sm:text-4xl">
            <span className="text-gradient">Banca Soberana · RMV Capital</span>
          </h1>
          <p className="mt-3 max-w-sm text-sm text-[#f3d28b] italic">
            Soñar un futuro no es delito, es expresión en el mundo material.
          </p>
          <p className="mt-2 flex items-center gap-2 text-xs tracking-[0.2em] text-fg-subtle uppercase">
            <span className="dot-online" aria-hidden="true" /> {MARCA}
          </p>
        </div>

        <form onSubmit={onSubmit} className="glass rounded-2xl p-5" autoComplete="on">
          <div className="flex flex-col gap-4">
            <div className="flex flex-col gap-2">
              <Label htmlFor="rmv-user">Usuario</Label>
              <Input
                id="rmv-user"
                name="username"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                value={user}
                onChange={(e) => {
                  setUser(e.target.value);
                  setError(null);
                }}
              />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor="rmv-pass">Contraseña</Label>
              <div className="relative">
                <Input
                  id="rmv-pass"
                  name="password"
                  type={ver ? "text" : "password"}
                  autoComplete="current-password"
                  className="pr-11"
                  value={pass}
                  onChange={(e) => {
                    setPass(e.target.value);
                    setError(null);
                  }}
                />
                <button
                  type="button"
                  onClick={() => setVer((v) => !v)}
                  aria-label={ver ? "Ocultar contraseña" : "Mostrar contraseña"}
                  className="absolute top-0 right-0 flex h-11 w-11 items-center justify-center text-fg-muted hover:text-fg"
                >
                  {ver ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                </button>
              </div>
            </div>
            {error ? (
              <p className="text-sm text-danger" role="alert">
                {error}
              </p>
            ) : null}
            <button
              type="submit"
              disabled={busy}
              className="btn-shimmer mt-1 flex h-11 w-full items-center justify-center gap-2 rounded-lg text-sm disabled:opacity-60"
            >
              {busy ? <Loader2 className="size-4 animate-spin" /> : <LogIn className="size-4" />}
              {busy ? "Verificando…" : "Entrar"}
            </button>
          </div>
        </form>

        <button
          type="button"
          onClick={() => setRegistro(true)}
          className="mt-5 flex h-11 w-full items-center justify-center gap-2 rounded-lg border border-[#00d4aa]/50 text-sm text-[#00d4aa] hover:bg-[#00d4aa]/10"
          data-testid="registrarse"
        >
          <UserPlus className="size-4" /> Registrarse
        </button>

        <a
          href="#/registro"
          className="mt-3 flex h-11 w-full items-center justify-center gap-2 rounded-lg border border-[#00d4aa]/30 text-sm text-[#00d4aa]/90 hover:bg-[#00d4aa]/10"
          data-testid="registro-seguro-link"
        >
          <ShieldCheck className="size-4" /> Crear cuenta con segundo factor
        </a>

        <button
          type="button"
          onClick={() => verTestimonio(true)}
          className="mt-3 flex h-11 w-full items-center justify-center gap-2 rounded-lg border border-[#e0b15c]/50 text-sm text-[#e0b15c] hover:bg-[#e0b15c]/10"
          data-testid="ver-testimonio"
        >
          <BookOpenText className="size-4" /> Leer el Testimonio
        </button>

        <p className="mt-8 text-center font-mono text-[11px] tracking-wide text-fg-subtle">
          Banca Soberana · RMV Capital © 2026 · v{VERSION}
        </p>
        <p className="mt-1 text-center text-[11px] tracking-wide text-fg-subtle" data-testid="autor">
          {MARCA} · Todos los derechos reservados
        </p>
      </main>
    </div>
  );
}

const USUARIO_VALIDO = /^[a-z0-9._-]{3,24}$/;

function RegistroPublico({ onVolver }: { onVolver: () => void }) {
  const [nombre, setNombre] = useState("");
  const [correo, setCorreo] = useState("");
  const [telefono, setTelefono] = useState("");
  const [usuario, setUsuario] = useState("");
  const [clave, setClave] = useState("");
  const [clave2, setClave2] = useState("");
  const [curp, setCurp] = useState("");
  const [tarjeta, setTarjeta] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  const [terminos, setTerminos] = useState(false);
  const [busy, setBusy] = useState(false);
  const [guardado, setGuardado] = useState<SolicitudGuardada | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (busy || guardado) return;
    const us = usuario.trim().toLowerCase();
    if (nombre.trim().length < 3) return setError("Escribe tu nombre completo.");
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(correo.trim())) return setError("Revisa tu correo electrónico.");
    const tel = telefono.replace(/\D/g, "");
    if (telefono && tel.length !== 10) return setError("El teléfono debe tener 10 dígitos.");
    if (!USUARIO_VALIDO.test(us) || us === "soberano") return setError("El usuario debe tener de 3 a 24 caracteres: minúsculas, números, punto, guion.");
    if (clave.length < 8) return setError("La contraseña debe tener mínimo 8 caracteres.");
    if (clave !== clave2) return setError("Las contraseñas no coinciden.");
    if (!/^[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d$/.test(curp.trim().toUpperCase())) return setError("Revisa tu CURP: son 18 caracteres.");
    const tj = tarjeta.replace(/\D/g, "");
    if (tarjeta && (tj.length < 13 || tj.length > 19)) return setError("Revisa el número de tarjeta.");
    if (!terminos) return setError("Debes aceptar los términos y condiciones.");
    setError(null);
    setBusy(true);
    try {
      const r = await enviarSolicitudRegistro({
        nombre: nombre.trim().replace(/\s+/g, " "),
        correo: correo.trim().toLowerCase(),
        curp: curp.trim().toUpperCase(),
        tarjeta: tj,
        telefono: tel,
        usuario: us,
        password: clave,
        acepta_terminos: terminos,
      });
      setClave("");
      setClave2("");
      setGuardado(r);
      setAviso("Tu registro queda pendiente de confirmación del administrador, en un plazo de 24 a 72 horas como máximo.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo guardar tu registro.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div data-testid="registro-publico">
      <div className="mb-6 flex flex-col items-center text-center">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-[#e0b15c]/50 bg-[#e0b15c]/10 px-3 py-1 text-[10px] font-semibold tracking-[0.24em] text-[#e0b15c]">
          <ShieldCheck className="size-3" /> BANCA SOBERANA
        </span>
        <h1 className="mt-3 text-2xl font-extrabold tracking-tight">
          <span className="text-gradient">Registro de usuario</span>
        </h1>
      </div>
      <form onSubmit={onSubmit} className="glass flex flex-col gap-4 rounded-2xl p-5" autoComplete="off" noValidate>
        <div className="flex flex-col gap-2">
          <Label htmlFor="reg-nombre">Nombre completo</Label>
          <Input id="reg-nombre" value={nombre} onChange={(e) => setNombre(e.target.value)} maxLength={80} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="reg-correo">Correo</Label>
          <Input id="reg-correo" type="email" value={correo} onChange={(e) => setCorreo(e.target.value)} maxLength={120} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="reg-curp">CURP</Label>
          <Input id="reg-curp" autoCapitalize="characters" spellCheck={false} value={curp} onChange={(e) => setCurp(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 18))} maxLength={18} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="reg-tarjeta">Número de tarjeta (si tienes)</Label>
          <Input id="reg-tarjeta" inputMode="numeric" autoComplete="off" value={tarjeta} onChange={(e) => setTarjeta(e.target.value.replace(/[^\d ]/g, "").slice(0, 23))} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="reg-tel">Teléfono (opcional)</Label>
          <Input id="reg-tel" inputMode="tel" value={telefono} onChange={(e) => setTelefono(e.target.value.replace(/[^\d ]/g, "").slice(0, 14))} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="reg-usuario">Usuario</Label>
          <Input id="reg-usuario" autoCapitalize="none" spellCheck={false} value={usuario} onChange={(e) => setUsuario(e.target.value.toLowerCase())} maxLength={24} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="reg-clave">Contraseña</Label>
          <Input id="reg-clave" type="password" autoComplete="new-password" value={clave} onChange={(e) => setClave(e.target.value)} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="reg-clave2">Repite la contraseña</Label>
          <Input id="reg-clave2" type="password" autoComplete="new-password" value={clave2} onChange={(e) => setClave2(e.target.value)} />
        </div>
        <label className="flex items-start gap-2 text-sm text-fg-muted" htmlFor="reg-terminos">
          <input
            id="reg-terminos"
            type="checkbox"
            checked={terminos}
            onChange={(e) => setTerminos(e.target.checked)}
            disabled={!!guardado}
            className="mt-0.5 size-4 accent-[#00d4aa]"
            data-testid="reg-terminos"
          />
          <span>Acepto términos y condiciones</span>
        </label>
        {error ? (
          <p className="text-sm text-danger" role="alert">
            {error}
          </p>
        ) : null}
        {aviso ? (
          <div className="text-sm text-[#00d4aa]" role="status" data-testid="reg-confirmacion">
            <p>{aviso}</p>
            {guardado ? (
              <p className="mt-1 font-mono text-xs" data-testid="reg-folio">
                Folio: {guardado.folio}
              </p>
            ) : null}
          </div>
        ) : null}
        {!guardado ? (
          <button
            type="submit"
            disabled={!terminos || busy}
            className="btn-shimmer mt-1 flex h-11 w-full items-center justify-center gap-2 rounded-lg text-sm disabled:cursor-not-allowed disabled:opacity-50"
            data-testid="reg-aceptar"
          >
            {busy ? <Loader2 className="size-4 animate-spin" /> : <UserPlus className="size-4" />} Aceptar
          </button>
        ) : null}
      </form>
      <button
        type="button"
        onClick={onVolver}
        className="mt-5 flex h-11 w-full items-center justify-center gap-2 rounded-lg border border-[#e0b15c]/50 text-sm text-[#e0b15c] hover:bg-[#e0b15c]/10"
      >
        <ArrowLeft className="size-4" /> Volver al inicio de sesión
      </button>
    </div>
  );
}
