---
name: entrada-teclado-tactil-gamepad
description: Manejo de entrada robusto - estado de teclas con event.code, detección de "recién presionada", teclas pegadas al perder el foco, buffer de entrada, acciones reasignables, controles táctiles con Pointer Events y Gamepad API con zona muerta. Úsala al implementar o revisar los controles de un juego.
metadata:
  capa: plataforma
  estado: activa
  version: "3"
  roles: "developer, tester"
  generos: "todos"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "entrada, teclado, tactil, movil, gamepad, controles, accesibilidad"
  huella: 'addEventListener\(\s*.blur.|getGamepads|ZONA_MUERTA|bufferDeSalto'
---

# Entrada: teclado, táctil y gamepad

## Teclado: estado + "recién presionada"

```js
const ACCIONES = {                       // acciones, no teclas: permite reasignar y sumar gamepad
  izquierda: ['ArrowLeft', 'KeyA'],
  derecha: ['ArrowRight', 'KeyD'],
  arriba: ['ArrowUp', 'KeyW'],
  abajo: ['ArrowDown', 'KeyS'],
  saltar: ['Space', 'ArrowUp', 'KeyW'],
  pausa: ['KeyP', 'Escape'],
};
const abajo = new Set();       // teclas sostenidas
const recien = new Set();      // presionadas desde el último paso de lógica

addEventListener('keydown', (e) => {
  if (!e.repeat) recien.add(e.code);     // ignora la autorepetición del sistema
  abajo.add(e.code);
  if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Space'].includes(e.code)) e.preventDefault();
});
addEventListener('keyup', (e) => abajo.delete(e.code));
addEventListener('blur', () => abajo.clear());   // evita teclas "pegadas" al cambiar de ventana

const sostenida = (accion) => ACCIONES[accion].some((c) => abajo.has(c));
function consumir(accion) {            // true una sola vez por pulsación
  const codigo = ACCIONES[accion].find((c) => recien.has(c));
  if (codigo) recien.delete(codigo);
  return Boolean(codigo);
}

// Con paso fijo (ver bucle-de-juego-paso-fijo), recien se limpia después de los pasos
// de lógica del frame, y SOLO si corrió al menos uno.
function avanzar(segundos) {
  acumulado += segundos;
  let pasos = 0;
  while (acumulado >= PASO) {
    actualizar(PASO);
    acumulado -= PASO;
    pasos++;
  }
  if (pasos > 0) recien.clear();
  return pasos;
}
```

- **No limpies `recien` en cada frame.** A 120 o 144 Hz con pasos de 1/60 s, uno de cada dos frames
  no corre ningún paso de lógica. Si limpias igual, borras pulsaciones que ningún paso leyó y el salto
  "a veces no responde". Con delta variable (un paso por frame), limpia al final de cada frame.
- Usa `event.code` (posición física), no `event.key`: así WASD funciona igual en teclados AZERTY o Dvorak.
- Sin `e.repeat`, mantener Espacio dispara la acción muchas veces por segundo.

## Buffer de entrada
El jugador presiona un poco antes de que la acción sea posible (saltar justo antes de tocar el piso,
girar justo antes de la esquina). Guarda la intención unos 0,1–0,15 s:

```js
function bufferDeSalto(jugador, dt, puedeSaltar, saltar) {
  if (consumir('saltar')) jugador.bufferSalto = 0.12;
  jugador.bufferSalto = Math.max(0, jugador.bufferSalto - dt);
  if (jugador.bufferSalto > 0 && puedeSaltar()) { saltar(); jugador.bufferSalto = 0; }
}
```

## Táctil y mouse (Pointer Events)
- Una sola API para mouse, dedo y lápiz: `pointerdown`, `pointermove`, `pointerup`.
- CSS `touch-action: none` en el canvas para que el navegador no haga scroll ni zoom.
- `canvas.setPointerCapture(e.pointerId)` para seguir el dedo aunque salga del canvas.
- Controles simples: mitad izquierda / derecha de la pantalla, o arrastrar para mover.
- Joystick virtual: guarda el punto donde empezó el toque; la dirección es el vector hasta el dedo, con tope.
- Botones táctiles de al menos 44–48 px en pantalla.

## Gamepad
```js
function leerGamepad() {
  const pad = navigator.getGamepads?.()[0];
  if (!pad) return { x: 0, saltar: false };
  const ZONA_MUERTA = 0.2;                 // los sticks nunca vuelven exacto a 0
  const x = Math.abs(pad.axes[0]) > ZONA_MUERTA ? pad.axes[0] : 0;
  return { x, saltar: pad.buttons[0]?.pressed ?? false };   // botón inferior en el mapeo estándar
}
```
Se consulta en cada frame (no hay eventos por botón). Para "recién presionado", compara con el frame anterior.

## Movimiento en 8 direcciones
Normaliza el vector: si no, en diagonal el jugador va ~1,41 veces más rápido.

```js
function direccion8() {
  let dx = (sostenida('derecha') ? 1 : 0) - (sostenida('izquierda') ? 1 : 0);
  let dy = (sostenida('abajo') ? 1 : 0) - (sostenida('arriba') ? 1 : 0);
  const largo = Math.hypot(dx, dy);
  if (largo > 0) { dx /= largo; dy /= largo; }  // nunca dividas por 0
  return [dx, dy];
}
```

## Accesibilidad
- Ofrece al menos dos esquemas (flechas y WASD) y clic o toque para empezar.
- Nada que exija mantener presionadas varias teclas difíciles a la vez.

## Cómo se verifica
- El tester juega con flechas, WASD, Espacio, Enter y clics al azar: Enter o clic tienen que empezar la
  partida y reintentar. La pausa va en P, que no está entre las teclas al azar.
- Las funciones de prueba (`__pruebas.saltar()`, `intentar_media_vuelta()`) llaman a la **misma función**
  que la acción del teclado, no tocan el estado por su cuenta: así funcionan también con controles táctiles.
- En los cruces por casillas, el criterio «mantener apretado no repite» depende de `e.repeat`.
