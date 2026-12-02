# Textos que oye quien llama: aviso de IA y aviso de grabación

**BORRADOR para su revisión por un abogado. No es asesoramiento jurídico. [ABIERTO] marca preguntas para el abogado.**

El texto de abajo es el que contienen hoy los archivos del restaurante de demostración. Cada restaurante fija su saludo en su archivo de carta
(`menus/<restaurante>.yaml`: `greeting` y `recording_notice`); las respuestas fijas están en `orderline/texts/es.json`
(también `de.json`, `en.json`). Cambiar un texto aquí significa cambiarlo allí.

## 1. Aviso de IA (Reglamento (UE) 2024/1689, art. 50)

El art. 50 del Reglamento de IA trata de informar a las personas de que interactúan con un sistema de IA. El asistente lo dice al
principio de cada llamada, en el idioma de la llamada:

- Alemán: «Tres Molinos, hallo! Hier spricht der KI-Assistent des Restaurants. Was darf ich Ihnen bringen?»
- Inglés: «Thanks for calling Tres Molinos. This is the restaurant's AI assistant. What can I get you?»
- Español: «Gracias por llamar a Tres Molinos. Soy el asistente de inteligencia artificial del restaurante. ¿Qué le preparo?»

Si quien llama pregunta si habla con una persona, un robot o una IA, responde un texto fijo (escrito por el programa, no por el modelo):

- Español: «Soy el asistente telefónico automático de Tres Molinos Taquería, una inteligencia artificial, no una persona. Si prefiere hablar con alguien del equipo, dígalo; si no, con gusto tomo su pedido.»
- Alemán: «Ich bin der automatische Sprachassistent von Tres Molinos Taquería, also kein Mensch, sondern eine künstliche Intelligenz. Wenn Sie lieber mit einem Mitarbeiter sprechen möchten, sagen Sie es einfach, sonst nehme ich gern Ihre Bestellung auf.»
- Inglés: «I'm the automated phone assistant of Tres Molinos Taquería, an AI, not a person. If you'd rather speak to a member of staff, just say so; otherwise I'm happy to take your order.»

[ABIERTO: ¿basta este texto para el art. 50 en una llamada telefónica? ¿Desde cuándo se aplica la obligación a este uso?]

## 2. Aviso de grabación (solo si la grabación está activada)

La grabación está **desactivada por defecto** (`ORDERLINE_RECORD_CALLS=0`). Si está activada, el saludo añade esta frase antes de la pregunta:

- Español: «Esta llamada se graba para revisar su pedido; si prefiere que no, dígalo.»
- Alemán: «Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach.»
- Inglés: «This call is recorded so we can check your order; if you'd rather it wasn't, just say so.»

Comportamiento del programa (según el código; aún no comprobado con llamadas reales): la grabación empieza al conectarse la llamada y el audio se guarda en memoria; el archivo se escribe al terminar
la llamada. Si quien llama dice que no quiere, la grabación se detiene y no se escribe nada. Las grabaciones se borran tras
`ORDERLINE_RETENTION_RECORDINGS_DAYS` días (por defecto 7).

### Alemania: § 201 StGB

El § 201 del Código Penal alemán trata de la grabación no autorizada de la palabra hablada no públicamente. Se cita aquí como disposición que el
abogado debe evaluar antes de grabar en Alemania.
[ABIERTO: ¿basta el aviso con posibilidad de oponerse («dígalo») o hace falta un consentimiento expreso antes de empezar a grabar?
La grabación empieza al conectar, así que los primeros segundos, incluido el aviso, están en el búfer hasta que quien llama se opone.
¿Debe empezar la grabación solo después de que acepte?]

### España: AEPD

La autoridad española de protección de datos (AEPD) publica orientaciones sobre la información a los interesados y sobre la grabación de llamadas.
Se cita aquí como fuente que el abogado debería aplicar en un piloto en España.
[ABIERTO: contenido y forma exigidos de la información (art. 13 RGPD, información por capas), base jurídica de la grabación, plazo de conservación.]

## 3. Información del art. 13 RGPD

Las llamadas no reproducen hoy la información completa de protección de datos; `website-privacy.md` es el texto para la web del restaurante.
[ABIERTO: ¿hace falta una frase hablada que remita a la web o un SMS con un enlace? Propuesta de frase: «La información sobre protección de datos está en nuestra web.»]
