# Medidas técnicas y organizativas (art. 32 RGPD) de Orderline

**BORRADOR para su revisión por un abogado. No es asesoramiento jurídico. [ABIERTO] marca preguntas para el abogado.**

Generado a partir de la configuración de Orderline (`python -m orderline.tom`). Los valores salen del programa; vuelva a generarlo si cambia la configuración.

## 1. Control de acceso

- El panel de servicio, la API, las grabaciones y las páginas de llamada de prueba exigen inicio de sesión; solo son públicos `/twilio/*` (protegido por la firma de Twilio y un token de corta duración), la página de acceso, los archivos estáticos y un `/health` mínimo.
- Las contraseñas se guardan como hash scrypt (N=32768, r=8, p=1, sal aleatoria); al menos 10 caracteres.
- Sesiones: un token aleatorio en una cookie HttpOnly (SameSite=Strict, Secure con https); solo se guarda su SHA-256; duración 12 h; desactivar una cuenta o cambiar su contraseña cierra todas sus sesiones.
- Los intentos de acceso están limitados (5 fallos por cliente y usuario en 5 minutos, después 429).
- Borrar los datos de quien llama solo es posible con cuentas de administrador; las cuentas se gestionan con `python -m orderline.users`.
- Se rechazan las peticiones procedentes de otras páginas web (comprobación de Origin).

## 2. Control de la transmisión y de la entrada

- La telefonía pasa por Twilio. El flujo de audio solo se abre con una firma válida de Twilio y un token de un solo uso (válido 120 s) para esa llamada.
- El servidor web que va delante termina TLS (configuración de ejemplo `deploy/Caddyfile`); la aplicación solo escucha en local.
- El reconocimiento de voz, el modelo de lenguaje y la voz funcionan en local en el servidor (faster-whisper, Ollama, Kokoro/Piper): el audio y el texto no van a un proveedor de modelos.
- Los pedidos se guardan una sola vez (clave de idempotencia) y solo tras repetirlos y recibir la confirmación expresa de quien llama.
- Las decisiones del personal sobre pedidos retenidos se anotan en la cronología de la llamada.

## 3. Minimización de datos, conservación y supresión

- Se guarda: el número de teléfono (si llega), el nombre para recoger, el pedido, la conversación como texto, las llamadas a herramientas y los tiempos de respuesta.
- Grabación de llamadas: **desactivada** (`ORDERLINE_RECORD_CALLS`).
- Conservación (configurable, depuración automática diaria): grabaciones 7 días, texto de la conversación y registros de llamadas 30 días, pedidos 90 días.
- Supresión para un número de teléfono: `python -m orderline.privacy delete-phone` o la página Privacidad (administradores); elimina llamadas, conversación, grabaciones y pedidos.
- Registros: nivel INFO; los números de teléfono y los nombres se ocultan antes de escribirse.

## 4. Disponibilidad y resiliencia

- Antes de conectar, una comprobación de estado verifica que el modelo y los servicios de voz están listos; si no, se pasa la llamada al restaurante (sin número de transferencia: un mensaje y se cuelga). URL de reserva de Twilio: `/twilio/fallback`.
- Los límites de tiempo por etapa (reconocimiento 8 s, modelo 10 s, voz 6 s) envían la llamada al personal; una llamada dura como máximo 480 s, límite de silencio 20 s, como máximo 4 llamadas a la vez.
- Copia diaria de las bases de datos SQLite, cifrada (restic) en almacenamiento de la UE, con simulacro de restauración (`deploy/backup/`).

## 5. Subencargados y flujos de datos

- Twilio (telefonía, audio de la llamada, SMS opcional) - siempre.
- Proveedor de modelos: ninguno (modelos locales).
- Alojamiento del servidor: [ABIERTO] Proveedor y ubicación aún por decidir.
- Véase `subprocessors.md`.

## 6. No implementado (abierto para el abogado)

- [ABIERTO] Cifrado de los archivos SQLite en reposo: no lo hace la aplicación; posible con cifrado de disco del servidor.
- [ABIERTO] Registro de auditoría general de las acciones del personal: no existe (solo las decisiones sobre pedidos retenidos, en la cronología de la llamada).
- [ABIERTO] Acceso con varios factores: no existe.
- [ABIERTO] Roles: solo 'personal' y 'administrador'.
