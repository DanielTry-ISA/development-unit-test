---
name: ui-hud-y-accesibilidad
description: HUD legible, pantallas de inicio, pausa y fin, reintento instantáneo, textos en español y accesibilidad (contraste, daltonismo, reducir movimiento, fotosensibilidad, controles alternativos). Úsala al diseñar o revisar la interfaz de un juego.
metadata:
  capa: plataforma
  estado: borrador
  version: "1"
  roles: "developer, reviewer, planner"
  generos: "todos"
  motores: "canvas2d, dom"
  lenguajes: "javascript"
  tags: "ui, hud, menus, accesibilidad, daltonismo, contraste, pantallas"
---

# UI, HUD y accesibilidad

## Pantallas mínimas
1. **Inicio**: título, una frase de objetivo ("Esquiva los pepinos"), controles y "Enter o clic para empezar".
   Se dibuja desde el primer frame.
2. **Juego**: HUD en las esquinas.
3. **Pausa** (P o Escape, y automática al perder el foco): el juego se congela y se ve atenuado detrás.
4. **Fin**: puntaje, mejor puntaje de la sesión, motivo ("Te alcanzó un pepino") y "Enter para reintentar".

## Reintento instantáneo
Del fin a jugar de nuevo con **una tecla y en menos de 1 s**, sin volver al menú. Es de las cosas que
más hacen que alguien juegue "una vez más". Evita que la tecla con la que murió reinicie sin querer:
ignora la entrada los primeros 0,3–0,5 s de la pantalla de fin.

## HUD
- Esquinas, con margen de al menos 8–12 px lógicos.
- Íconos para lo que se cuenta (corazones para vidas) y números grandes para el puntaje.
- Texto de al menos ~16 px en un canvas lógico de 480 px de ancho.
- Contorno o fondo semitransparente detrás del texto para que se lea sobre cualquier cosa.
- El HUD no se sacude con la cámara.
- Feedback numérico en el lugar del evento: "+10" que sube y se desvanece.

## Textos
- En español, cortos, con verbos: "Esquiva", "Recoge", "Reintentar".
- Explica los controles en la pantalla de inicio o en los primeros segundos del juego, no en un muro de texto.

## Accesibilidad
- **Contraste**: texto contra fondo de al menos 4,5:1.
- **Daltonismo**: no distingas peligro y premio solo por rojo/verde; usa forma, tamaño o animación.
- **Fotosensibilidad**: sin destellos de pantalla completa más de 3 veces por segundo.
- **Movimiento**: opción para reducir sacudidas de cámara y destellos.
- **Controles**: flechas y WASD, más clic o toque para empezar; nada que obligue a pulsar muy rápido
  sin una alternativa.
- **Sonido**: tecla M para silenciar; nada importante que se comunique solo con sonido.
- **Pausa** siempre disponible.

## Errores comunes
- Texto que se sale del canvas en pantallas chicas.
- HUD tapado por los enemigos o por las partículas.
- La pantalla de fin aparece y desaparece en el mismo frame porque la tecla seguía presionada.
