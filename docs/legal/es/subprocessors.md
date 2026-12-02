# Subencargados y flujos de datos

**BORRADOR para su revisión por un abogado. No es asesoramiento jurídico. [ABIERTO] marca preguntas para el abogado.**

| Subencargado | Qué hace | Datos personales que ve | Cuándo | Ubicación |
|---|---|---|---|---|
| Twilio | Telefonía: recibe la llamada, lleva el audio al servidor, pasa la llamada al teléfono del restaurante, envía SMS | número de teléfono, audio de la llamada, textos de SMS (avisos al personal; opcionalmente la decisión para quien llama) | siempre | [ABIERTO: regiones de tratamiento, garantías] |
| Alojamiento del servidor: [por nombrar] | Ejecuta la aplicación, la base de datos y los modelos locales | todo lo que guarda la aplicación (véase el contrato de encargo) | siempre | [ABIERTO] |
| Almacenamiento de copias: [por nombrar] | Guarda la copia nocturna de las bases de datos, cifrada antes de subirla (restic) | las bases de datos, cifradas; el proveedor no puede leerlas | siempre, si las copias están activadas | [ABIERTO: región de la UE] |
| OpenAI | Modelo de voz a voz | el audio de la llamada en directo y su transcripción | **solo** si `ORDERLINE_ENGINE=realtime`; **no** en la configuración por defecto | [ABIERTO] |

Componentes que funcionan en el propio servidor y por tanto **no** son subencargados: reconocimiento de voz (faster-whisper),
el modelo de lenguaje (Ollama con el modelo configurado), las voces (Kokoro, Piper) y la detección de voz Silero.

Con la configuración por defecto (local) ni el audio ni el texto de las llamadas van a un proveedor de modelos.
[ABIERTO: cómo se comunican al restaurante los cambios de esta lista.]
