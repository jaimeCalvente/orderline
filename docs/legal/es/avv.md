# Contrato de encargado del tratamiento (art. 28 RGPD): plantilla

**BORRADOR para su revisión por un abogado. No es asesoramiento jurídico. [ABIERTO] marca preguntas para el abogado.**

Entre **[Restaurante, dirección]** (el responsable) y **[Operador de Orderline, dirección]** (el encargado).

## 1. Objeto y duración

El encargado opera para el responsable el asistente de pedidos por teléfono «Orderline»: atiende las llamadas del restaurante,
toma pedidos para recoger con un asistente automático (IA), los muestra al personal del restaurante y pasa llamadas al personal.
Duración: mientras esté vigente el contrato principal. [ABIERTO: referencia al contrato principal; plazos de preaviso.]

## 2. Naturaleza y finalidad del tratamiento

Atender llamadas; reconocimiento y síntesis de voz durante la llamada; registrar el pedido en la lista de pedidos del restaurante;
pasar una llamada al teléfono del restaurante; enviar un SMS al personal cuando nadie contesta; opcionalmente, un SMS a quien
llama con la decisión del personal sobre un pedido (desactivado por defecto); borrar los datos al terminar su conservación o a petición.

## 3. Tipos de datos personales

- el número de teléfono de quien llama (si la red lo envía);
- el nombre que da para recoger el pedido;
- el contenido del pedido;
- la conversación como texto (lo que dijeron quien llama y el asistente), llamadas a herramientas y tiempos de respuesta;
- grabaciones de llamadas: **solo si el responsable activa la grabación** (desactivada por defecto);
- cuentas del personal: nombre de usuario, hash de la contraseña, idioma elegido.

## 4. Categorías de interesados

Quienes llaman (clientes del restaurante); personal con cuenta.

## 5. Obligaciones del encargado (art. 28.3)

1. Trata los datos solo siguiendo instrucciones documentadas del responsable (este contrato y la configuración que elija el responsable).
2. Las personas que manejan los datos están sujetas a confidencialidad. [ABIERTO: cómo se documenta.]
3. Aplica las medidas de seguridad del anexo B (medidas técnicas y organizativas, `tom.md`, generado a partir de la configuración real).
4. Recurre a subencargados solo con autorización del responsable, según el anexo C. [ABIERTO: autorización general o específica; plazo de aviso de cambios.]
5. Ayuda con las solicitudes de los interesados: supresión de todo lo relativo a un número de teléfono (comando y página del panel), plazos de conservación con depuración automática (por defecto: grabaciones 7 días, texto de la conversación y registros de llamadas 30 días, pedidos 90 días; configurable).
6. Ayuda con las obligaciones del responsable de los arts. 32 a 36 (seguridad, notificación de violaciones, evaluación de impacto). [ABIERTO: plazo para avisar al responsable de una violación.]
7. Al terminar el contrato, suprime o devuelve los datos. Las copias de seguridad cifradas caducan a los [ABIERTO: conservación de las copias].
8. Facilita la información necesaria para demostrar el cumplimiento y permite auditorías. [ABIERTO: alcance y frecuencia.]

## 6. Obligaciones del responsable

El responsable decide la base jurídica y los fines, informa a quienes llaman (véanse `caller-notices.md` y `website-privacy.md`)
y decide si se graban las llamadas. [ABIERTO: base jurídica de los datos del pedido; si se graba o no.]

## 7. Transferencias a terceros países

[ABIERTO: dónde trata Twilio los datos de las llamadas y qué garantías se aplican; la configuración por defecto no usa ningún proveedor de modelos fuera del servidor.]

## 8. Responsabilidad y otras condiciones

[ABIERTO: como en el contrato principal.]

## Anexos

- Anexo A: detalles de las secciones 2 a 4.
- Anexo B: medidas técnicas y organizativas: `tom.md`.
- Anexo C: subencargados: `subprocessors.md`.

Lugar, fecha, firmas: ______________________
