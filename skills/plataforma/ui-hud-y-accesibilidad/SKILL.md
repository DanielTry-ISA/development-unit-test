---
name: ui-hud-y-accesibilidad
description: HUD legible, pantallas de inicio, pausa y fin, reintento instantáneo, textos en español y accesibilidad (contraste, daltonismo, reducir movimiento, fotosensibilidad, controles alternativos). Úsala al diseñar o revisar la interfaz de un juego.
metadata:
  capa: plataforma
  estado: activa
  version: "2"
  roles: "developer, reviewer, planner"
  generos: "todos"
  motores: "canvas2d, dom"
  lenguajes: "javascript"
  tags: "ui, hud, menus, accesibilidad, daltonismo, contraste, pantallas"
  huella: 'prefers-reduced-motion|reducir_?movimiento|function\s+(contraste|luminancia)|puedeDestellar'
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

## Contraste y destellos, medidos
```js
// Contraste WCAG 2 entre dos colores #rrggbb: textos ≥ 4,5; jugador, peligros y premios ≥ 3.
function luminancia(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contraste(a, b) {
  const [claro, oscuro] = [luminancia(a), luminancia(b)].sort((x, y) => y - x);
  return (claro + 0.05) / (oscuro + 0.05);
}
// Fotosensibilidad: como mucho 3 destellos de pantalla completa por segundo de juego.
const destellos = [];
function puedeDestellar(t) {           // t: segundos de juego (estado.tiempo), no Date.now()
  while (destellos.length && t - destellos[0] >= 1) destellos.shift();
  if (destellos.length >= 3) return false;
  destellos.push(t);
  return true;
}
```

## Errores comunes
- Texto que se sale del canvas en pantallas chicas.
- HUD tapado por los enemigos o por las partículas.
- La pantalla de fin aparece y desaparece en el mismo frame porque la tecla seguía presionada.

## Cómo se verifica
- Las plantillas piden inicio, fin con el puntaje y reintento con Enter o clic. El navegador empieza con
  Enter (y Espacio si sigue en el inicio) y, tras el fin, las teclas al azar incluyen Enter: si el inicio
  pide otra cosa, la prueba no arranca.
- El editor de diseño mide la paleta con esta misma fórmula (3:1 figuras, 4,5:1 textos) y pone en el
  prompt «nunca más de 3 destellos por segundo». El reviewer puntúa la claridad con la prueba de los 5 s.
- En el banco de skills: contrastes conocidos (negro y blanco 21:1; #767676 sobre blanco pasa 4,5:1 y
  #777777 no) y el tope de destellos.
