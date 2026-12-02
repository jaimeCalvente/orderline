"""The technical and organisational measures (TOM, Art. 32 GDPR), written from the real settings and code.

    uv run python -m orderline.tom --lang de            # print it for the current environment (.env)
    uv run python -m orderline.tom --write              # (re)write docs/legal/{de,en,es}/tom.md from the defaults

Every line states a fact about this program or its configuration: nothing is claimed that the code does not do, and what
is not done is listed under "Not implemented". The numbers (retention days, password hashing cost, limits) are read from
the code, so the document cannot drift from it. It is a draft for a lawyer, not a legal assessment.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import auth
from .config import Settings

LANGUAGES = ("de", "en", "es")
ROOT = Path(__file__).resolve().parent.parent

BANNER = {
    "de": "**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt. Keine Rechtsberatung. [OFFEN] markiert Fragen an die Rechtsberatung.**",
    "en": "**DRAFT for review by a lawyer. Not legal advice. [OPEN] marks questions for the lawyer.**",
    "es": "**BORRADOR para su revisión por un abogado. No es asesoramiento jurídico. [ABIERTO] marca preguntas para el abogado.**",
}
OPEN = {"de": "[OFFEN]", "en": "[OPEN]", "es": "[ABIERTO]"}
ON = {"de": "ein", "en": "on", "es": "activada"}
OFF = {"de": "aus", "en": "off", "es": "desactivada"}

T = {
    "de": {
        "title": "Technische und organisatorische Maßnahmen (Art. 32 DSGVO) für Orderline",
        "generated": "Erzeugt aus der Konfiguration von Orderline (`python -m orderline.tom`). Die Werte stammen aus dem Programm; "
                     "bei einer anderen Konfiguration neu erzeugen.",
        "h_access": "1. Zutritts-, Zugangs- und Zugriffskontrolle",
        "access": [
            "Die Bestelltafel, die Schnittstelle, die Aufzeichnungen und die Testanruf-Seiten verlangen eine Anmeldung; öffentlich sind nur `/twilio/*` "
            "(durch Twilio-Signatur und ein kurzlebiges Token geschützt), die Anmeldeseite, statische Dateien und ein minimales `/health`.",
            "Passwörter werden als scrypt-Hash gespeichert (N={n}, r={r}, p={p}, zufälliges Salz); mindestens {minpw} Zeichen.",
            "Sitzungen: zufälliges Token im HttpOnly-Cookie (SameSite=Strict, Secure bei https), nur der SHA-256-Wert wird gespeichert; Laufzeit {hours} h; "
            "Sperrung eines Kontos oder neues Passwort beendet alle Sitzungen.",
            "Anmeldeversuche werden begrenzt (5 Fehlversuche je Client und Benutzername in 5 Minuten, danach 429).",
            "Löschung von Anrufer-Daten nur für Admin-Konten; Konten werden mit `python -m orderline.users` verwaltet.",
            "Anfragen von fremden Webseiten (Origin-Prüfung) werden abgelehnt.",
        ],
        "h_transfer": "2. Weitergabe- und Eingabekontrolle",
        "transfer": [
            "Telefonie über Twilio. Der Medienstrom wird nur mit gültiger Twilio-Signatur und einem einmaligen Token (gültig {ttl} s) für genau diesen Anruf geöffnet.",
            "TLS wird vom vorgeschalteten Webserver beendet (Beispielkonfiguration `deploy/Caddyfile`); die Anwendung selbst lauscht nur lokal.",
            "{engine}",
            "Bestellungen werden genau einmal gespeichert (Idempotenzschlüssel) und nur nach Vorlesen und ausdrücklicher Bestätigung der Anruferin oder des Anrufers.",
            "Entscheidungen des Personals zu gehaltenen Bestellungen werden im Gesprächsverlauf des Anrufs vermerkt.",
        ],
        "h_data": "3. Datenminimierung, Speicherdauer und Löschung",
        "data": [
            "Gespeichert werden: Rufnummer (falls übermittelt), Name für die Abholung, Bestellinhalt, Gesprächsverlauf als Text, Werkzeugaufrufe und Antwortzeiten.",
            "Aufzeichnung der Gespräche: **{record}** (`ORDERLINE_RECORD_CALLS`).",
            "Aufbewahrung (konfigurierbar, tägliche automatische Löschung): Aufzeichnungen {rec} Tage, Gesprächsverlauf und Anrufdatensätze {calls} Tage, Bestellungen {orders} Tage.",
            "Löschung für eine Rufnummer: `python -m orderline.privacy delete-phone` oder Seite „Datenschutz“ (Admins); sie entfernt Anrufe, Verlauf, Aufzeichnungen und Bestellungen.",
            "Protokolle: Stufe {level}; Rufnummern und Namen werden vor dem Schreiben geschwärzt.",
        ],
        "h_avail": "4. Verfügbarkeit und Belastbarkeit",
        "avail": [
            "Vor dem Verbinden prüft ein Gesundheitstest, ob Modell und Sprachdienste bereit sind; sonst wird zum Restaurant durchgestellt "
            "({dial}). Ausfall-URL: `/twilio/fallback`.",
            "Zeitgrenzen je Stufe (Erkennung {stt} s, Modell {llm} s, Stimme {tts} s) führen zur Weiterleitung an das Personal; Anrufdauer höchstens {maxcall} s, "
            "Leerlauf {idle} s, höchstens {calls} gleichzeitige Anrufe.",
            "Tägliche Sicherung der SQLite-Datenbanken, verschlüsselt (restic) an einen EU-Speicher, mit Wiederherstellungsübung (`deploy/backup/`).",
        ],
        "h_sub": "5. Auftragsverarbeiter und Datenflüsse",
        "sub": [
            "Twilio (Telefonie, Mediendaten, optional SMS) – immer.",
            "{model}",
            "Hosting des Servers: {hosting}",
            "Siehe `subprocessors.md`.",
        ],
        "engine_local": "Spracherkennung, Sprachmodell und Stimme laufen lokal auf dem Server (faster-whisper, Ollama, Kokoro/Piper): Audio und Text gehen nicht an einen Modell-Anbieter.",
        "engine_realtime": "**Achtung:** Engine „realtime“: das Audio der Anrufe geht an OpenAI.",
        "model_local": "Modell-Anbieter: keiner (lokale Modelle).",
        "model_realtime": "OpenAI (Sprach-zu-Sprach-Modell), weil `ORDERLINE_ENGINE=realtime` gesetzt ist.",
        "hosting": "{open} Anbieter und Standort sind noch festzulegen.",
        "dial": "Weiterleitung eingerichtet",
        "nodial": "keine Weiterleitungsnummer konfiguriert: Ansage und Auflegen",
        "h_not": "6. Nicht umgesetzt (offen für die Rechtsberatung)",
        "not": [
            "{open} Verschlüsselung der SQLite-Dateien im Ruhezustand: nicht in der Anwendung umgesetzt; möglich über Festplattenverschlüsselung des Servers.",
            "{open} Allgemeines Audit-Protokoll aller Personalaktionen: nicht vorhanden (nur Entscheidungen zu gehaltenen Bestellungen im Gesprächsverlauf).",
            "{open} Mehrfaktor-Anmeldung: nicht vorhanden.",
            "{open} Rollen: nur „Personal“ und „Admin“.",
        ],
    },
    "en": {
        "title": "Technical and organisational measures (Art. 32 GDPR) for Orderline",
        "generated": "Generated from Orderline's configuration (`python -m orderline.tom`). The values come from the program; "
                     "regenerate after changing the configuration.",
        "h_access": "1. Access control",
        "access": [
            "The service board, the API, recordings and the test-call pages require a login; only `/twilio/*` (protected by Twilio's "
            "signature and a short-lived token), the sign-in page, static files and a minimal `/health` are public.",
            "Passwords are stored as scrypt hashes (N={n}, r={r}, p={p}, random salt); at least {minpw} characters.",
            "Sessions: a random token in an HttpOnly cookie (SameSite=Strict, Secure on https); only its SHA-256 is stored; lifetime {hours} h; "
            "disabling an account or changing its password ends all its sessions.",
            "Sign-in attempts are throttled (5 failures per client and username in 5 minutes, then 429).",
            "Deleting a caller's data is limited to admin accounts; accounts are managed with `python -m orderline.users`.",
            "Requests from other web sites (Origin check) are refused.",
        ],
        "h_transfer": "2. Transfer and input control",
        "transfer": [
            "Telephony runs through Twilio. The media stream only opens with a valid Twilio signature and a single-use token (valid {ttl} s) for that very call.",
            "TLS is terminated by the web server in front (example configuration `deploy/Caddyfile`); the application itself only listens locally.",
            "{engine}",
            "Orders are stored exactly once (idempotency key) and only after the read-back and the caller's explicit confirmation.",
            "Staff decisions on held orders are noted in the call's timeline.",
        ],
        "h_data": "3. Data minimisation, retention and deletion",
        "data": [
            "What is stored: the phone number (if sent), the name for pickup, the order, the conversation as text, tool calls and reply timings.",
            "Call recording: **{record}** (`ORDERLINE_RECORD_CALLS`).",
            "Retention (configurable, purged automatically every day): recordings {rec} days, conversation text and call records {calls} days, orders {orders} days.",
            "Deletion for one phone number: `python -m orderline.privacy delete-phone` or the Privacy page (admins); it removes calls, conversation, recordings and orders.",
            "Logs: level {level}; phone numbers and names are redacted before they are written.",
        ],
        "h_avail": "4. Availability and resilience",
        "avail": [
            "Before connecting, a health check tests that the model and speech services are ready; otherwise the caller is put through to the restaurant "
            "({dial}). Twilio fallback URL: `/twilio/fallback`.",
            "Per-stage time limits (recognition {stt} s, model {llm} s, voice {tts} s) send the call to staff; a call lasts at most {maxcall} s, "
            "idle limit {idle} s, at most {calls} calls at once.",
            "Daily backup of the SQLite databases, encrypted (restic) to EU storage, with a restore drill (`deploy/backup/`).",
        ],
        "h_sub": "5. Sub-processors and data flows",
        "sub": [
            "Twilio (telephony, call media, optional SMS) - always.",
            "{model}",
            "Server hosting: {hosting}",
            "See `subprocessors.md`.",
        ],
        "engine_local": "Speech recognition, language model and voice run locally on the server (faster-whisper, Ollama, Kokoro/Piper): audio and text do not go to a model provider.",
        "engine_realtime": "**Attention:** engine 'realtime': call audio goes to OpenAI.",
        "model_local": "Model provider: none (local models).",
        "model_realtime": "OpenAI (speech-to-speech model), because `ORDERLINE_ENGINE=realtime` is set.",
        "hosting": "{open} Provider and location are still to be decided.",
        "dial": "transfer configured",
        "nodial": "no transfer number configured: a message and a hang-up",
        "h_not": "6. Not implemented (open for the lawyer)",
        "not": [
            "{open} Encryption of the SQLite files at rest: not done by the application; possible through disk encryption of the server.",
            "{open} A general audit log of staff actions: none (only decisions on held orders, in the call timeline).",
            "{open} Multi-factor sign-in: none.",
            "{open} Roles: only 'staff' and 'admin'.",
        ],
    },
    "es": {
        "title": "Medidas técnicas y organizativas (art. 32 RGPD) de Orderline",
        "generated": "Generado a partir de la configuración de Orderline (`python -m orderline.tom`). Los valores salen del programa; "
                     "vuelva a generarlo si cambia la configuración.",
        "h_access": "1. Control de acceso",
        "access": [
            "El panel de servicio, la API, las grabaciones y las páginas de llamada de prueba exigen inicio de sesión; solo son públicos `/twilio/*` "
            "(protegido por la firma de Twilio y un token de corta duración), la página de acceso, los archivos estáticos y un `/health` mínimo.",
            "Las contraseñas se guardan como hash scrypt (N={n}, r={r}, p={p}, sal aleatoria); al menos {minpw} caracteres.",
            "Sesiones: un token aleatorio en una cookie HttpOnly (SameSite=Strict, Secure con https); solo se guarda su SHA-256; duración {hours} h; "
            "desactivar una cuenta o cambiar su contraseña cierra todas sus sesiones.",
            "Los intentos de acceso están limitados (5 fallos por cliente y usuario en 5 minutos, después 429).",
            "Borrar los datos de quien llama solo es posible con cuentas de administrador; las cuentas se gestionan con `python -m orderline.users`.",
            "Se rechazan las peticiones procedentes de otras páginas web (comprobación de Origin).",
        ],
        "h_transfer": "2. Control de la transmisión y de la entrada",
        "transfer": [
            "La telefonía pasa por Twilio. El flujo de audio solo se abre con una firma válida de Twilio y un token de un solo uso (válido {ttl} s) para esa llamada.",
            "El servidor web que va delante termina TLS (configuración de ejemplo `deploy/Caddyfile`); la aplicación solo escucha en local.",
            "{engine}",
            "Los pedidos se guardan una sola vez (clave de idempotencia) y solo tras repetirlos y recibir la confirmación expresa de quien llama.",
            "Las decisiones del personal sobre pedidos retenidos se anotan en la cronología de la llamada.",
        ],
        "h_data": "3. Minimización de datos, conservación y supresión",
        "data": [
            "Se guarda: el número de teléfono (si llega), el nombre para recoger, el pedido, la conversación como texto, las llamadas a herramientas y los tiempos de respuesta.",
            "Grabación de llamadas: **{record}** (`ORDERLINE_RECORD_CALLS`).",
            "Conservación (configurable, depuración automática diaria): grabaciones {rec} días, texto de la conversación y registros de llamadas {calls} días, pedidos {orders} días.",
            "Supresión para un número de teléfono: `python -m orderline.privacy delete-phone` o la página Privacidad (administradores); elimina llamadas, conversación, grabaciones y pedidos.",
            "Registros: nivel {level}; los números de teléfono y los nombres se ocultan antes de escribirse.",
        ],
        "h_avail": "4. Disponibilidad y resiliencia",
        "avail": [
            "Antes de conectar, una comprobación de estado verifica que el modelo y los servicios de voz están listos; si no, se pasa la llamada al restaurante "
            "({dial}). URL de reserva de Twilio: `/twilio/fallback`.",
            "Los límites de tiempo por etapa (reconocimiento {stt} s, modelo {llm} s, voz {tts} s) envían la llamada al personal; una llamada dura como máximo {maxcall} s, "
            "límite de silencio {idle} s, como máximo {calls} llamadas a la vez.",
            "Copia diaria de las bases de datos SQLite, cifrada (restic) en almacenamiento de la UE, con simulacro de restauración (`deploy/backup/`).",
        ],
        "h_sub": "5. Subencargados y flujos de datos",
        "sub": [
            "Twilio (telefonía, audio de la llamada, SMS opcional) - siempre.",
            "{model}",
            "Alojamiento del servidor: {hosting}",
            "Véase `subprocessors.md`.",
        ],
        "engine_local": "El reconocimiento de voz, el modelo de lenguaje y la voz funcionan en local en el servidor (faster-whisper, Ollama, Kokoro/Piper): el audio y el texto no van a un proveedor de modelos.",
        "engine_realtime": "**Atención:** motor 'realtime': el audio de las llamadas va a OpenAI.",
        "model_local": "Proveedor de modelos: ninguno (modelos locales).",
        "model_realtime": "OpenAI (modelo de voz a voz), porque `ORDERLINE_ENGINE=realtime` está activo.",
        "hosting": "{open} Proveedor y ubicación aún por decidir.",
        "dial": "transferencia configurada",
        "nodial": "sin número de transferencia: un mensaje y se cuelga",
        "h_not": "6. No implementado (abierto para el abogado)",
        "not": [
            "{open} Cifrado de los archivos SQLite en reposo: no lo hace la aplicación; posible con cifrado de disco del servidor.",
            "{open} Registro de auditoría general de las acciones del personal: no existe (solo las decisiones sobre pedidos retenidos, en la cronología de la llamada).",
            "{open} Acceso con varios factores: no existe.",
            "{open} Roles: solo 'personal' y 'administrador'.",
        ],
    },
}


def render(language: str, settings: Settings | None = None) -> str:
    settings = settings or Settings.from_env()
    t = T[language]
    realtime = settings.engine == "realtime"
    values = {
        "n": auth.PRODUCTION_SCRYPT_N, "r": auth.SCRYPT_R, "p": auth.SCRYPT_P, "minpw": auth.MIN_PASSWORD, "hours": f"{settings.session_hours:g}",
        "ttl": settings.stream_token_ttl, "record": (ON if settings.record_calls else OFF)[language],
        "rec": settings.retention_recordings_days, "calls": settings.retention_calls_days, "orders": settings.retention_orders_days,
        "level": settings.log_level, "stt": f"{settings.stage_timeout_stt:g}", "llm": f"{settings.stage_timeout_llm:g}",
        "tts": f"{settings.stage_timeout_tts:g}", "maxcall": settings.max_call_seconds, "idle": settings.idle_seconds,
        "dial": t["dial"] if settings.staff_phone else t["nodial"], "open": OPEN[language],
        "engine": t["engine_realtime"] if realtime else t["engine_local"],
        "model": t["model_realtime"] if realtime else t["model_local"],
    }
    values["hosting"] = t["hosting"].format(**values)
    # "calls" means retention days in the data section and the call limit in the availability section.
    out = [f"# {t['title']}", "", BANNER[language], "", t["generated"], ""]
    for head, bullets in (("h_access", "access"), ("h_transfer", "transfer"), ("h_data", "data"), ("h_avail", "avail"),
                          ("h_sub", "sub"), ("h_not", "not")):
        out += [f"## {t[head]}", ""]
        for bullet in t[bullets]:
            extra = {"calls": settings.max_concurrent_calls} if bullets == "avail" else {}
            out.append("- " + bullet.format(**{**values, **extra}))
        out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lang", choices=LANGUAGES, default="en")
    parser.add_argument("--write", action="store_true", help="write docs/legal/<lang>/tom.md for all languages (default settings)")
    args = parser.parse_args(argv)
    if args.write:
        for language in LANGUAGES:
            path = ROOT / "docs" / "legal" / language / "tom.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(render(language, Settings()), encoding="utf-8", newline="\n")
            print(f"wrote {path.relative_to(ROOT)}")
        return 0
    print(render(args.lang))
    return 0


if __name__ == "__main__":
    sys.exit(main())
