---
name: rubrica-de-revision-de-juegos
description: Rúbrica para decidir si un juego está listo para compartirse - puntaje de 0 a 10 por fidelidad al spec, jugabilidad, claridad y código, prueba de los 5 segundos, señales de un juego que se siente bien y cómo escribir instrucciones concretas y priorizadas para el developer. Úsala en el rol de reviewer.
metadata:
  capa: plataforma
  estado: activa
  version: "1"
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
