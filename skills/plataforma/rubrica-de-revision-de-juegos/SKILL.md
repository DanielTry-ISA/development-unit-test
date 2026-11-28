---
name: rubrica-de-revision-de-juegos
description: Rúbrica para decidir si un juego está listo para compartirse - puntaje de 0 a 10 por fidelidad al spec, jugabilidad, claridad y código, prueba de los 5 segundos, propiedad intelectual (marcas, personajes y personas reales), señales de un juego que se siente bien y cómo escribir instrucciones concretas y priorizadas para el developer. Úsala en el rol de reviewer.
metadata:
  capa: plataforma
  estado: activa
  version: "4"
  roles: "reviewer"
  generos: "todos"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "revision, rubrica, calidad, puntaje, feedback, aprobacion"
---

# Rúbrica de revisión

## Puntaje (0–10)
| Criterio | Puntos | Qué mirar |
|---|---|---|
| Fidelidad al spec | 0–3 | cada criterio de aceptación implementado con sus números |
| Jugabilidad | 0–3 | el bucle central funciona, controles responsivos, dificultad que sube con tope, muertes justas |
| Claridad y feedback | 0–2 | se distingue jugador, peligro y premio; cada acción tiene respuesta visual o sonora; HUD legible |
| Código | 0–2 | números en `CONFIG`, lógica separada del dibujo, estado reiniciable, sin código muerto |

**Aprobar con 7 o más** y sin problemas graves. Un problema grave es algo que impide jugar o que
contradice el spec, aunque el puntaje sume 7.

## Propiedad intelectual: siempre es problema grave
Reprueba, sin importar el puntaje, si el juego:
- muestra el nombre de un juego comercial, una marca o un personaje conocido (en el título, los textos
  en pantalla o los nombres que ve el jugador);
- usa el nombre o la apariencia de una persona real (deportistas, artistas, políticos…);
- copia un sprite, una melodía o una disposición de nivel reconocible.

Si el reporte del tester trae una **ADVERTENCIA DE MARCAS**, revísala: la lista es simple y puede dar
falsas alarmas, pero si de verdad es una marca, un juego o una persona real, reprueba. Pide reemplazarlo
por un nombre y una figura propios, con el lugar exacto: "el título y la pantalla de inicio usan el
nombre de un juego comercial: cámbialo por uno inventado en `CONFIG.titulo` y en el menú".

## Lore del usuario
Si recibes una BIBLIA DE LORE, el título, los nombres, los lugares y la pantalla de historia salen de
ella. Ignorarla o contradecirla baja la fidelidad al spec. No cambia la mecánica ni los números.

## Evidencia por punto
Cada punto (fidelidad, jugabilidad, claridad, código y, con biblia, lore) lleva en `rubrica` una línea
del código o del estado copiada tal cual, y qué muestra. Si el punto falla por algo que falta, cita la
línea donde debería estar: el título o la pantalla de inicio. Busca problemas antes de puntuar: un 9 o
un 10 sin haber mirado no es una revisión.

## Prueba de los 5 segundos
Imagina a alguien que nunca vio el juego: ¿en 5 segundos entiende qué controla, qué evitar y qué buscar?
Si no, falta claridad visual o una línea en la pantalla de inicio.

## Señales de un juego que se siente bien
- Respuesta inmediata: el jugador se mueve el mismo frame en que presiona la tecla.
- Muertes justas: el jugador ve venir lo que lo mató y siente que fue su error.
- Reintento en menos de 1 s.
- Hay alguna decisión (riesgo y recompensa), no solo sobrevivir.
- Ayudas invisibles donde corresponde: hitbox del jugador más chica que el dibujo, coyote time en saltos.

## Instrucciones para el developer
- **Máximo 3–5 cambios**, el más importante primero.
- **Concretas y con números**: "baja la hitbox del jugador al 70 % del dibujo", "agrega 0,1 s de coyote time",
  "aumenta el intervalo inicial de aparición de 0,8 a 1,2 s". No "mejora la jugabilidad".
- **Dentro del spec**: no pidas funciones nuevas que el spec no menciona (niveles, tienda, música).
- Si algo está bien, no lo toques: no pidas reescribir lo que funciona.

## Qué no es motivo para reprobar
- Gustos de estilo visual si es legible y coherente.
- Detalles de código que no afectan el juego (nombres, orden de funciones).
- Ideas que harían otro juego.

## Cómo se verifica
- El orquestador aplica el umbral: con un puntaje menor que `approval_score` (7 en `config/unit.json`),
  el juego vuelve al developer con tus instrucciones aunque digas «aprobado».
- Para la fidelidad al spec, compara el estado del juego que recibes (`render_game_to_text` tras la prueba
  automática) con los criterios del spec; en «Crea un clásico» vienen con su id (`[vidas-iniciales]`) y
  el tester ya los midió: si llegaste a revisar, los automáticos pasaron.
- `metrics.json` guarda tu puntaje y las vueltas hasta aprobar; instrucciones vagas se notan en vueltas
  de más.
- El orquestador comprueba que cada cita de `rubrica` esté en el código o en el estado. Si falta en algún
  punto, la revisión está incompleta y te la pide otra vez; queda en `metrics.json` (`evidencia`).
- Sin código: el banco de skills revisa el formato, el largo y que no nombre juegos, marcas ni personas.
