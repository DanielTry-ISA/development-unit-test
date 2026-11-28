---
name: generos-y-bucles-centrales
description: Catálogo de tipos de juego con su bucle central, verbos del jugador, cómo se gana y se pierde, números a calibrar y trampas típicas. Úsala al convertir una idea del usuario en un diseño concreto o al elegir el género que mejor le calza.
metadata:
  capa: plataforma
  estado: activa
  version: "2"
  roles: "planner"
  generos: "arcade, plataformas, shooter, bullet-hell, runner, puzzle, caida-de-piezas, roguelike, estrategia, tower-defense, ritmo, cartas, narrativa, idle, carreras, deportes, survivors"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "diseno, genero, bucle-central, mecanicas, alcance"
---

# Géneros y bucles centrales

El **bucle central** es lo que el jugador repite cada pocos segundos. Si no es divertido solo,
ninguna capa extra lo arregla. Diseña primero el bucle; después el puntaje, la dificultad y el adorno.

Toma **géneros y mecánicas**, nunca juegos concretos: no copies nombres, personajes, niveles ni arte
de juegos existentes.

## Cómo describir un género en el spec
- **Verbos**: qué hace el jugador (moverse, saltar, disparar, girar, elegir).
- **Bucle**: verbo → reacción del mundo → recompensa o castigo → repetir.
- **Presión**: qué obliga a actuar (tiempo, enemigos, espacio que se llena).
- **Fin**: cómo se pierde y si se puede ganar.
- **Números**: los 3–5 valores que más cambian la sensación.

## Catálogo

| Género | Bucle | Presión / fin | Números clave | Trampa típica | ¿Cabe en un HTML? |
|---|---|---|---|---|---|
| Esquivar (arcade) | moverse para evitar lo que cae | velocidad creciente; vidas | velocidad del jugador vs. de los objetos, frecuencia de aparición | aparición injusta encima del jugador | sí |
| Atrapar | moverse para recoger lo bueno y evitar lo malo | objetos perdidos; tiempo | proporción buenos/malos, tamaño de hitbox | lo bueno y lo malo se parecen | sí |
| Shooter vertical | moverse y disparar a oleadas | balas enemigas; vidas | cadencia, velocidad de balas, vida de enemigos | balas que no se distinguen del fondo | sí |
| Bullet hell / survivors | esquivar patrones mientras el arma dispara | densidad creciente | hitbox del jugador muy pequeña, curva de oleadas | miles de objetos sin pooling | sí, con pooling |
| Plataformas | correr y saltar entre plataformas | caídas, enemigos | altura y tiempo de salto, aceleración, coyote time | salto "flotante" o rígido | sí, pocos niveles |
| Runner infinito | saltar o agacharse a tiempo | velocidad creciente | distancia mínima entre obstáculos según velocidad | obstáculos imposibles a alta velocidad | sí |
| Rompe-bloques / paletas | devolver la pelota | perder la pelota | ángulo según punto de impacto, velocidad máxima | pelota atrapada en ángulos casi horizontales | sí |
| Serpiente | girar para comer sin chocarse | el cuerpo crece | velocidad por nivel, tamaño de grilla | girar 180° en un tick y morir | sí |
| Caída de piezas | rotar y colocar piezas para completar líneas | el tablero se llena | gravedad por nivel, demora antes de fijar la pieza | sequías de piezas sin bolsa barajada | sí |
| Puzzle de grilla (empujar, conectar) | mover y ver la consecuencia | número de movimientos o ninguno | tamaño del nivel, piezas | niveles sin solución; sin deshacer | sí |
| Roguelike por turnos | moverse y atacar en grilla; morir y repetir | enemigos, recursos | daño vs. vida, densidad de enemigos | mapa generado sin camino a la salida | sí, simple |
| Tower defense | colocar torres en el camino | oleadas que llegan a la base | costo vs. daño, ritmo de oleadas | una torre dominante que rompe el balance | sí |
| Ritmo | pulsar al compás | fallos acumulados | ventana de acierto (~±50–100 ms), latencia | usar setTimeout en lugar del reloj de audio | sí, con Web Audio |
| Idle / incremental | comprar mejoras que producen más | ninguna; crecimiento | costo exponencial vs. producción | crecimiento que se estanca o explota | sí (DOM) |
| Carreras top-down | acelerar y girar por una pista | rivales, tiempo | agarre, derrape, velocidad máxima | rivales imposibles o tontos | sí, simple |
| Cartas / deckbuilder | jugar cartas con un costo | vida, enemigos | costo vs. efecto, tamaño del mazo | combos infinitos | sí, en DOM |
| Narrativa | elegir y ver consecuencias | ninguna | número de ramas | ramas que no importan | sí, en DOM |

## Fuera del alcance de un HTML de la Fase 1
Mundo abierto, exploración con un mapa grande y poderes que abren caminos, 3D con física, multijugador
en red, MMO. Si el usuario los pide, propón una versión arcade del mismo bucle: por ejemplo, una sola
sala del mapa con un poder que abre un camino.

## Regla de alcance
Una mecánica principal, una secundaria como máximo, un tipo de enemigo u obstáculo con 2–3 variantes,
y una curva de dificultad. Si el spec necesita más de una página para explicar los controles, sobra algo.

## Cómo se verifica
- Los **números clave** de cada género son los que el spec convierte en criterios con número; el tester
  los mide en el estado del juego (`render_game_to_text`) o en `CONFIG`.
- En «Crea un clásico» la plantilla ya trae el género, sus números y sus criterios: lo que agregues no los
  contradice ni suma una segunda mecánica principal.
- La regla de alcance se ve en el reviewer y en las vueltas: un spec que pide más de lo que cabe hace
  que el developer recorte y que fallen criterios.
- Sin código: el banco de skills revisa el formato, el largo y que no nombre juegos, marcas ni personas.
