---
name: spec-verificable-para-juegos
description: Cómo escribir un spec de juego con números concretos, criterios de aceptación que el tester automático y el reviewer puedan comprobar, y los ganchos de prueba que debe exponer el juego (window.advanceTime y window.render_game_to_text). Úsala siempre que el planner escriba o corrija un spec.
metadata:
  capa: plataforma
  estado: activa
  version: "2"
  roles: "planner, reviewer"
  generos: "todos"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "spec, criterios-de-aceptacion, pruebas, diseno"
---

# Spec verificable

El spec es lo único que recibe el developer. Cada frase ambigua se convierte en una decisión al azar
del modelo, y cada criterio vago en una discusión entre tester y reviewer.

## Reglas
1. **Números, no adjetivos.** "Rápido" no se puede probar; "300 px/s" sí.
   Velocidades en px/s, tiempos en segundos, tamaños en px del canvas lógico.
2. **Unidades del canvas lógico.** Fija la resolución (por ejemplo 480×640) y da todo relativo a ella.
3. **Estados con nombre.** `inicio`, `jugando`, `pausa`, `fin`, y qué tecla o evento pasa de uno a otro.
4. **Una regla por línea.** "Al chocar se pierde una vida y hay 1 s de invulnerabilidad" son dos reglas.
5. **Lo que no hay también se dice.** "Sin música", "sin niveles", "sin guardar récord" evita que el
   developer invente y rompa algo.

## Criterios de aceptación: buenos y malos

| Malo | Bueno |
|---|---|
| El juego es divertido | Los primeros 10 s no aparecen más de 3 obstáculos |
| Los controles responden bien | Flechas ← → y A/D mueven al jugador a 300 px/s; soltar la tecla lo detiene en < 0,1 s |
| Tiene dificultad progresiva | Cada 10 s la velocidad de caída sube 20 px/s, hasta un máximo de 400 px/s |
| Se puede perder | Con 0 vidas se pasa al estado `fin` y se muestra el puntaje |
| Se puede reiniciar | En `fin`, Enter o clic reinician con puntaje 0, 3 vidas y sin obstáculos en pantalla |

Un buen criterio dice **qué acción**, **qué resultado observable** y **con qué número**.

## Qué puede verificar el tester automático hoy
- La página carga sin errores de consola.
- Hay un canvas y no está en blanco.
- El canvas cambia solo (animación) y cambia con teclas o clics durante 4 s de juego real.
- Con `window.advanceTime(ms)`: 60 s de juego simulados con teclas al azar, sin errores.
- Con `window.render_game_to_text()`: el estado en texto antes y después de la simulación, que lee el reviewer.
- Sin recursos externos ni almacenamiento local.

Todo lo demás lo revisa un modelo leyendo el código y ese estado, así que los criterios deben poder
comprobarse leyendo constantes y condiciones (`if (vidas <= 0) estado = 'fin'`) o el texto del estado.

## Ganchos de prueba (pídelos siempre)
Pon en la sección Estructura técnica y en un criterio de aceptación que el juego exponga:
- `window.advanceTime(ms)`: avanza `ms` de lógica en pasos fijos, sin esperar en tiempo real, usando la
  misma función de pasos que el bucle, y dibuja al final.
- `window.render_game_to_text()`: texto corto con escena, tiempo, puntos, vidas, posición del jugador,
  entidades cercanas y sistema de coordenadas. No modifica el estado.
- `window.__juego`: con `estado()`, para comprobar invariantes.

No cambian el juego. Sin `advanceTime`, el tester solo juega 4 s y no puede verificar "60 s sin errores";
si el spec los pide y faltan, el tester devuelve el juego al developer.
Di en el spec qué campos debe traer el estado en texto: los que necesitan tus criterios
(por ejemplo `vidas` si un criterio dice "un choque resta 1 vida").

## Plantilla de criterios (ajusta los números)
- La pantalla de inicio se dibuja en el primer frame y muestra los controles; Enter, Espacio o clic empiezan.
- [Verbo principal] con [teclas] a [velocidad o tiempo].
- [Amenaza] aparece cada [s] y su [velocidad] sube [cuánto] cada [s], hasta [máximo].
- [Choque o fallo] resta [1 vida] y da [s] de invulnerabilidad.
- El puntaje sube [cuánto] por [evento], no por frame.
- Con [condición de fin] se muestra la pantalla de fin con el puntaje; Enter o clic reinician todo.
- Expone `window.advanceTime(ms)` y `window.render_game_to_text()` (con [campos]) para las pruebas.
- Sin errores en la consola durante 60 s de juego (el tester los simula con `advanceTime`).
