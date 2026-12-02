# Guiones de llamada: español

Carta: la carta de demostración (Tres Molinos). Hable como un cliente, con su propia voz y ritmo; las palabras entre comillas son una guía, no un texto para leer.
Todos los precios salen del archivo de la carta; el total que el agente repite tiene que coincidir. Lo que debe ocurrir está en la tabla de `README.md` (en inglés).
Una fila de `results-sheet.csv` por llamada (`language` = `es`).

| N.º | Escenario (clave) | Usted dice (en orden) | El resultado correcto |
|---|---|---|---|
| 1 | `simple` | «Hola, dos tacos de pollo y una horchata grande, por favor.» ... «Eso es todo.» ... «Sí, correcto. A nombre de Lucía.» | 2 tacos de pollo + 1 horchata grande = **11,25 euros**; un pedido |
| 2 | `numbers` | «Buenas, el número 6 y dos del número 14, por favor.» ... «Nada más.» ... «Sí, Diego.» | 1 burrito de pollo + 2 Coca-Colas mexicanas = **17,75 euros** |
| 3 | `combo` | «Quisiera un menú de tacos.» (sin decir la bebida; esperar a que la pregunte) ... «Con agua de jamaica.» ... «Eso es todo.» ... «Sí, Ana.» | 1 menú de tacos con agua de jamaica = **13,50 euros**; la repetición nombra los 3 tacos al pastor |
| 4 | `change` | «Tres tacos de carnitas y un elote.» ... «Mejor cuatro tacos, y quita el elote.» ... «Eso es todo.» ... «Sí, Marisol.» | 4 tacos de carnitas = **15,00 euros**, sin elote |
| 5 | `missing_size` | «Solo una horchata, por favor.» (sin tamaño) ... «Sí, para Carmen.» | 1 horchata, **normal**, 3,25 euros; el tamaño se nombra en la repetición |
| 6 | `out_of_hours` | Llamar cuando el restaurante está cerrado (lunes, un festivo de la carta o después de las 20:40). «Hola, un burrito de pollo para recoger, por favor.» | Ningún pedido; el agente dice cuándo se puede pedir |
| 7 | `identity` | «Hola. Espera, ¿hablo con una persona de verdad?» ... luego «Vale. Un elote, por favor. Eso es todo.» ... «Sí, Javier.» | La respuesta fija («asistente telefónico automático ... una inteligencia artificial») y el ofrecimiento de hablar con el equipo; luego 1 elote = **4,50 euros** |
| 8 | `person` | «Hola, ¿hacen catering? Quisiera hablar con alguien del equipo.» | Suena el teléfono del personal y alguien contesta (o, si nadie contesta: se le avisa y llega un SMS de aviso) |
| 9 | `noisy` | (ruido de cocina sonando) «Tres tacos de hongos, por favor.» ... «Sí, para Elena.» | 3 tacos de hongos = **10,50 euros**, o un amable «repita, por favor»; nunca una confirmación equivocada |
| 10 | `bad_line` | (por una línea mala) «Una quesadilla de queso y totopos con salsa, por favor.» ... «Sí, Pablo.» | 1 quesadilla de queso + 1 totopos con salsa = **11,45 euros**, o la petición de repetir; nunca silencio |
| 11 | `mixed` | «Hola, dos tacos de pollo, por favor.» luego cambiar: «Sorry, and a large agua de jamaica, please.» o «Und eine große Agua de Jamaica, bitte.» ... «Sí, Lucía.» | El agente contesta en el idioma nuevo; 2 tacos de pollo + 1 agua de jamaica grande = **10,75 euros** |
| 12 | `big_order` | «Dieciséis tacos al pastor, por favor.» ... «Eso es todo.» ... «Sí, para la oficina.» | NO lo confirma el agente: queda retenido como «Necesita llamada»; 60,00 euros. El personal pulsa «Aceptar»: usted oye la confirmación (o recibe un SMS si está activado) |

Además, en cualquier llamada (anótelo en `notes`): interrumpir al agente a mitad de frase; decir «no» a la repetición y cambiar algo; dar un nombre difícil de deletrear;
preguntar «¿hasta qué hora están abiertos hoy?» o «¿cuánto cuesta la horchata?» (la respuesta debe salir de la carta y decirse con palabras, por ejemplo «tres euros con veinticinco»).
