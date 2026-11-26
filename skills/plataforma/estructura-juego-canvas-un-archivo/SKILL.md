---
name: estructura-juego-canvas-un-archivo
description: Plantilla y arquitectura para un juego completo en un solo archivo HTML con Canvas 2D - configuración al inicio, escenas, estado reiniciable, bucle con paso fijo, escalado nítido en pantallas HiDPI, foco dentro de un iframe y ganchos de prueba obligatorios (window.advanceTime y window.render_game_to_text). Úsala al escribir la primera versión de cualquier juego de la Fase 1.
metadata:
  capa: plataforma
  estado: activa
  version: "2"
  roles: "developer"
  generos: "todos"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "arquitectura, plantilla, escenas, estado, hidpi, iframe, escalado, ganchos-de-prueba"
---

# Estructura de un juego en un solo HTML

## Orden del archivo
1. `CONFIG`: todos los números del spec (velocidades, tiempos, colores). Nada de números mágicos sueltos.
2. Utilidades (azar con semilla, colisiones, easing).
3. Entrada (teclado, puntero).
4. Estado: **un solo objeto** que `reiniciar()` vuelve a crear entero.
5. Escenas: `inicio`, `jugando`, `fin` (y `pausa` si aplica), cada una con `actualizar(dt)` y `dibujar()`.
6. Bucle principal con paso fijo (ver `bucle-de-juego-paso-fijo`).
7. Ganchos de prueba: `window.advanceTime`, `window.render_game_to_text` y `window.__juego`.

## Plantilla

```html
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mi juego</title>
<style>
  html, body { margin: 0; height: 100%; background: #0b0d17; overflow: hidden; }
  body { display: flex; align-items: center; justify-content: center; }
  canvas { display: block; touch-action: none; outline: none; }
</style>
</head>
<body>
<canvas id="juego" tabindex="0"></canvas>
<script>
'use strict';
const CONFIG = {
  ancho: 480, alto: 640,
  jugador: { velocidad: 300, vidas: 3 },
  colores: { fondo: '#0b0d17', jugador: '#5ee6c9', peligro: '#ff6b5e', texto: '#f4f1de' },
};
const PASO = 1 / 60;   // segundos de lógica por paso
const DT_MAX = 0.25;   // tope al volver de otra pestaña

const canvas = document.getElementById('juego');
const ctx = canvas.getContext('2d');

// Resolución lógica fija; el canvas se escala para llenar la ventana sin deformarse
// y se dibuja a la densidad real de la pantalla para que se vea nítido.
function ajustarTamano() {
  const escala = Math.min(innerWidth / CONFIG.ancho, innerHeight / CONFIG.alto);
  const dpr = window.devicePixelRatio || 1;
  canvas.style.width = `${CONFIG.ancho * escala}px`;
  canvas.style.height = `${CONFIG.alto * escala}px`;
  canvas.width = Math.round(CONFIG.ancho * escala * dpr);
  canvas.height = Math.round(CONFIG.alto * escala * dpr);
  ctx.setTransform(escala * dpr, 0, 0, escala * dpr, 0, 0);
  ctx.imageSmoothingEnabled = false; // cambiar el tamaño del canvas reinicia el contexto
}
addEventListener('resize', ajustarTamano);
ajustarTamano();

// Coordenadas del puntero en unidades lógicas
function posicionLogica(evento) {
  const r = canvas.getBoundingClientRect();
  return { x: (evento.clientX - r.left) / r.width * CONFIG.ancho, y: (evento.clientY - r.top) / r.height * CONFIG.alto };
}

// Entrada (detalle en entrada-teclado-tactil-gamepad)
const abajo = new Set();    // teclas sostenidas
const recien = new Set();   // presionadas desde el último paso de lógica
addEventListener('keydown', (e) => {
  if (!e.repeat) recien.add(e.code);
  abajo.add(e.code);
  if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Space'].includes(e.code)) e.preventDefault();
});
addEventListener('keyup', (e) => abajo.delete(e.code));
addEventListener('blur', () => abajo.clear());
canvas.addEventListener('pointerdown', () => { canvas.focus(); recien.add('Clic'); });
function pidioEmpezar() {   // consume la pulsación: si no, el paso siguiente del mismo frame la vuelve a ver
  const codigo = ['Enter', 'Space', 'Clic'].find((c) => recien.has(c));
  if (codigo) recien.delete(codigo);
  return Boolean(codigo);
}

let estado;
function reiniciar() {
  estado = {
    escena: 'jugando', tiempo: 0, puntos: 0,
    jugador: { x: CONFIG.ancho / 2, y: CONFIG.alto - 60, vidas: CONFIG.jugador.vidas },
    enemigos: [], particulas: [],
  };
}

const escenas = {
  inicio: {
    actualizar() { if (pidioEmpezar()) reiniciar(); },
    dibujar() { /* título, controles y "Enter, Espacio o clic para empezar" */ },
  },
  jugando: {
    actualizar(dt) { estado.tiempo += dt; /* mover, generar, chocar; con 0 vidas: estado.escena = 'fin' */ },
    dibujar() { /* entidades y HUD */ },
  },
  fin: {
    actualizar() { if (pidioEmpezar()) reiniciar(); },
    dibujar() { /* puntaje y "Enter o clic para reintentar" */ },
  },
};

function dibujar() {
  ctx.fillStyle = CONFIG.colores.fondo;
  ctx.fillRect(0, 0, CONFIG.ancho, CONFIG.alto);
  escenas[estado.escena].dibujar();
}

// avanzar() es la única puerta a la lógica: la usan el bucle y advanceTime.
let acumulado = 0;
function avanzar(segundos) {
  acumulado += segundos;
  let pasos = 0;
  while (acumulado >= PASO) {
    escenas[estado.escena].actualizar(PASO);
    acumulado -= PASO;
    pasos++;
  }
  if (pasos > 0) recien.clear();   // solo si corrió lógica: si no, se pierden pulsaciones
  return pasos;
}

let anterior = performance.now();
function frame(ahora) {
  avanzar(Math.min((ahora - anterior) / 1000, DT_MAX));
  anterior = ahora;
  dibujar();
  requestAnimationFrame(frame);
}

// Ganchos de prueba (obligatorios): no cambian el juego.
window.advanceTime = (ms) => { avanzar(ms / 1000); dibujar(); };
window.render_game_to_text = () => JSON.stringify({
  escena: estado.escena,
  tiempo: Math.round((estado.tiempo || 0) * 10) / 10,
  puntos: Math.floor(estado.puntos || 0),
  vidas: estado.jugador ? estado.jugador.vidas : null,
  jugador: estado.jugador ? { x: Math.round(estado.jugador.x), y: Math.round(estado.jugador.y) } : null,
  enemigos: (estado.enemigos || []).slice(0, 8).map((e) => ({ x: Math.round(e.x), y: Math.round(e.y) })),
  total_enemigos: (estado.enemigos || []).length,
  coordenadas: `px del canvas lógico ${CONFIG.ancho}×${CONFIG.alto}; origen arriba a la izquierda, y hacia abajo`,
});
window.__juego = { estado: () => estado, config: CONFIG };

estado = { escena: 'inicio' };
requestAnimationFrame(frame);
</script>
</body>
</html>
```

## Ganchos de prueba (obligatorios)
El tester automático los usa para jugar 60 s sin esperarlos y el reviewer lee el estado en texto.
- **`window.advanceTime(ms)`**: avanza `ms` milisegundos de lógica en pasos fijos llamando a la misma
  `avanzar()` del bucle, y dibuja una vez al final. Sin esperar en tiempo real, sin `setTimeout` y sin
  el tope `DT_MAX`. Funciona en cualquier escena: en `inicio`, `fin` o `pausa` la lógica de esa escena
  decide (por ejemplo, Enter reinicia).
- **`window.render_game_to_text()`**: devuelve un texto corto (menos de 1.000 caracteres; JSON sirve)
  con lo que necesita alguien que no ve la pantalla: escena, tiempo, puntos, vidas, posición del jugador,
  las entidades más cercanas o importantes (máximo 8–10), temporizadores relevantes y el sistema de
  coordenadas. Números redondeados. Solo lee: nunca modifica el estado.
- **`window.__juego`**: `{ estado: () => estado, config: CONFIG }`, para comprobar invariantes.
- Siempre presentes, también en la versión final: no dependen de un modo de prueba.

## Reglas que evitan los bugs más comunes
- **Reinicio total**: todo lo que cambia durante la partida vive en `estado`. Si algo vive fuera
  (un multiplicador, un temporizador), el segundo intento arranca roto.
- **Nada de `setTimeout`/`setInterval` para lógica de juego**: siguen corriendo en pausa y tras reiniciar,
  y `advanceTime` no los adelanta. Usa temporizadores en `estado` que bajan con `dt`.
- **El juego corre dentro de un iframe**: el teclado no llega hasta que el jugador hace clic.
  En la pantalla de inicio di "clic o Enter para empezar" y llama a `canvas.focus()` en `pointerdown`.
- **Pausa al perder el foco**: `document.addEventListener('visibilitychange', () => { if (document.hidden) pausar(); })`.
- **Sin almacenamiento**: nada de `localStorage`, `sessionStorage` ni cookies; en el iframe aislado fallan.
  El récord de la sesión puede vivir en una variable.
- **Sin recursos externos**: ni imágenes, ni fuentes web, ni CDNs. Ver `arte-con-codigo` y `sonido-con-web-audio`.
- Separa `actualizar` (lógica) de `dibujar` (solo pinta, no cambia el estado).
