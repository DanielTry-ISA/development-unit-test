---
name: bucle-de-juego-paso-fijo
description: Bucle de juego con requestAnimationFrame y paso fijo (acumulador) para que la física y la dificultad no dependan de los FPS del monitor (60, 120 o 144 Hz), con tope de delta para cambios de pestaña e interpolación. Úsala al escribir o revisar el loop de cualquier juego en tiempo real.
metadata:
  capa: plataforma
  estado: activa
  version: "3"
  roles: "developer, tester"
  generos: "todos"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "loop, delta-time, paso-fijo, fisica, determinismo, rendimiento"
  huella: 'while\s*\(\s*\w*(acum|acc|lag|resto)\w*\s*>='
---

# Bucle de juego con paso fijo

La lógica avanza en pasos de tamaño fijo (por ejemplo 1/60 s) y el dibujo corre a la velocidad del
monitor. Es la técnica clásica del paso fijo con acumulador.

## Por qué
- Con `x += velocidad` por frame, en un monitor de 144 Hz el juego va 2,4 veces más rápido que a 60 Hz.
- Con delta variable, un frame lento hace que los objetos atraviesen paredes y la física cambia según la máquina.
- Con paso fijo, la misma semilla y las mismas entradas dan el mismo resultado: sirve para repeticiones y pruebas.

## Implementación

```js
const PASO = 1 / 60;          // segundos de lógica por paso
const DT_MAX = 0.25;          // tope: evita la "espiral de la muerte" al volver de otra pestaña
let acumulado = 0;
let anterior = performance.now();

// Avanza la lógica en pasos fijos. La usan el bucle y window.advanceTime (pruebas).
function avanzar(segundos) {
  acumulado += segundos;
  let pasos = 0;
  while (acumulado >= PASO) {
    actualizar(PASO);          // toda la lógica usa PASO, siempre igual
    acumulado -= PASO;
    pasos++;
  }
  if (pasos > 0) recien.clear();  // solo si corrió lógica (ver entrada-teclado-tactil-gamepad)
  return pasos;
}

function frame(ahora) {
  avanzar(Math.min((ahora - anterior) / 1000, DT_MAX));
  anterior = ahora;
  dibujar(acumulado / PASO);   // fracción para interpolar entre el paso anterior y el actual
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);

// Gancho de prueba: el tester juega 60 s sin esperarlos. Sin DT_MAX: son pasos exactos.
window.advanceTime = (ms) => { avanzar(ms / 1000); dibujar(acumulado / PASO); };
```

## Interpolación (opcional, para movimiento suave en monitores rápidos)
Guarda la posición anterior al empezar cada paso y dibuja entre ambas:

```js
function actualizarEntidad(e, dt) {
  e.xPrev = e.x; e.yPrev = e.y;
  e.x += e.vx * dt; e.y += e.vy * dt;
}
function dibujarEntidad(e, alfa) {
  const x = e.xPrev + (e.x - e.xPrev) * alfa;
  const y = e.yPrev + (e.y - e.yPrev) * alfa;
  ctx.fillRect(Math.round(x), Math.round(y), e.ancho, e.alto);
}
```

## Versión mínima aceptable
Para un arcade simple basta con delta variable **con tope**, si todo se multiplica por `dt`:

```js
function deltaConTope(ahora, anterior) { return Math.min(0.05, (ahora - anterior) / 1000); }  // en segundos
```

Aun así, `advanceTime` avanza en pasos fijos, para que la prueba no dependa del navegador:

```js
window.advanceTime = (ms) => {
  const pasos = Math.round(ms / (1000 / 60));
  for (let i = 0; i < pasos; i++) { actualizar(1 / 60); recien.clear(); }
  dibujar();
};
```

## Reglas
- Todo lo que se mueve o cuenta tiempo usa segundos: `x += vx * dt`, `temporizador -= dt`.
- Velocidades en px/s y aceleraciones en px/s²; nunca "px por frame".
- El puntaje por tiempo también: `puntos += 10 * dt`, no `puntos++` en cada frame.
- La lógica de "tecla recién presionada" se consume una sola vez aunque haya varios pasos en un frame,
  y no se borra en frames sin pasos (a 120/144 Hz hay muchos): si no, se pierden pulsaciones.
- `advanceTime` llama a la misma `avanzar()` que el bucle: si usa otra lógica, la prueba mide otro juego.
- No uses `setInterval` como bucle: no se sincroniza con la pantalla y sigue corriendo en pestañas ocultas.
- Para depurar, una tecla que muestre los FPS y cuántas entidades hay.

## Cómo se verifica
- El tester simula 60 s con `advanceTime` en tramos de 250 ms: si la lógica depende de los FPS o
  `advanceTime` usa otra lógica, los criterios con tiempo («a los 5.000 ms», «cada 10 s») no dan.
- Los criterios de «Crea un clásico» con `ms` (temporizadores, velocidades, aparición) suponen que
  1.000 ms de `advanceTime` son 1 s de juego.
- En el banco de skills: 10 s a 60 Hz y a 144 Hz dan los mismos 600 pasos, cada paso recibe `PASO`, un
  frame lento no pasa de `DT_MAX`, una pulsación no se borra en un frame sin pasos y la interpolación
  dibuja en el punto medio con `alfa = 0,5`.
