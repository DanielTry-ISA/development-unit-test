# Lluvia de meteoritos

## Concepto
Una nave esquiva meteoritos que caen cada vez más rápido. Gana puntos por sobrevivir.

## Controles
- Flechas ← → o A / D para moverse.
- Enter, Espacio o clic para empezar y reiniciar. En pantallas táctiles, tocar la mitad izquierda o derecha.

## Mecánicas
- La nave se mueve solo en horizontal, en la parte baja de la pantalla.
- Los meteoritos aparecen arriba en posiciones aleatorias y caen en línea recta mientras giran.
- Al chocar, la nave pierde una vida y parpadea 1,5 s sin recibir daño.

## Reglas
- Se suman 10 puntos por segundo vivo.
- Se empieza con 3 vidas; con 0 vidas el juego termina.

## Balance
- Nave: 300 px/s. Meteoritos: radio 12–30 px, velocidad 120–200 px/s más 4 px/s por segundo de partida.
- Aparece un meteorito cada 0,9 s, bajando 0,02 s por segundo hasta un mínimo de 0,25 s.

## Estilo visual
- Canvas de 480×640. Fondo #0b0d17 con estrellas #3a3f5c que bajan a distintas velocidades.
- Nave: triángulo #5ee6c9 con llama #ffb347. Meteoritos: polígono irregular #c8735a con borde #8a4b3a.

## Pantallas
- Inicio: título e instrucciones. Juego: puntos y vidas arriba a la izquierda. Fin: puntaje e instrucción para reiniciar.

## Estructura técnica
- Estado global (`inicio`, `jugando`, `fin`), arreglo de meteoritos, objeto jugador.
- Bucle con requestAnimationFrame y delta time limitado a 0,05 s.
- Ganchos de prueba: `window.advanceTime(ms)` avanza la lógica en pasos de 1/60 s y
  `window.render_game_to_text()` devuelve escena, tiempo, puntos, vidas, nave y meteoritos.

## Criterios de aceptación
- La pantalla de inicio se dibuja apenas carga la página; Enter, Espacio o clic empiezan la partida.
- La nave se mueve con flechas y con A / D sin salirse del canvas.
- Los meteoritos caen y la frecuencia sube con el tiempo.
- Un choque resta una vida y da 1,5 s de invulnerabilidad.
- Con 0 vidas aparece la pantalla de fin con el puntaje, y se puede reiniciar.
- Expone `window.advanceTime(ms)` y `window.render_game_to_text()` para las pruebas.
- No hay errores en la consola durante 60 s de juego.
