---
name: estructura-juego-canvas-un-archivo
description: Plantilla y arquitectura para un juego completo en un solo archivo HTML con Canvas 2D - configuración al inicio, escenas, estado reiniciable, bucle con paso fijo, escalado nítido en pantallas HiDPI, foco dentro de un iframe y ganchos de prueba obligatorios (window.advanceTime y window.render_game_to_text). Úsala al escribir la primera versión de cualquier juego de la Fase 1.
metadata:
  capa: plataforma
  estado: activa
  version: "3"
  roles: "developer"
  generos: "todos"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "arquitectura, plantilla, escenas, estado, hidpi, iframe, escalado, ganchos-de-prueba"
  huella: 'devicePixelRatio'
---
# Estructura de un juego en un solo HTML

## Orden del archivo
`CONFIG` con todos los números del spec → utilidades → entrada → el estado, **un solo objeto** que
`reiniciar()` crea entero → escenas `inicio`, `juego` y `fin` con `actualizar(dt)` y `dibujar()` → bucle
con paso fijo (ver `bucle-de-juego-paso-fijo`) → ganchos de prueba.

## Plantilla

```html
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Mi juego</title>
<style>html, body { margin: 0; height: 100%; background: #0b0d17; overflow: hidden; }
body { display: flex; align-items: center; justify-content: center; } canvas { display: block; touch-action: none; outline: none; }</style>
</head>
<body>
<canvas id="juego" tabindex="0"></canvas>
<script>
'use strict';
const CONFIG = {
  ancho: 480, alto: 640, vidas: 3, velJugador: 300,
  colores: { fondo: '#0b0d17', jugador: '#5ee6c9', peligro: '#ff6b5e', texto: '#f4f1de' },
};
const PASO = 1 / 60, DT_MAX = 0.25;   // segundos de lógica por paso; tope al volver de otra pestaña
const canvas = document.getElementById('juego'), ctx = canvas.getContext('2d');

// Resolución lógica fija, escalada sin deformarse y a la densidad real de la pantalla (nítido).
function ajustarTamano() {
  const escala = Math.min(innerWidth / CONFIG.ancho, innerHeight / CONFIG.alto);
  const dpr = window.devicePixelRatio || 1;
  canvas.style.width = `${CONFIG.ancho * escala}px`; canvas.style.height = `${CONFIG.alto * escala}px`;
  canvas.width = Math.round(CONFIG.ancho * escala * dpr); canvas.height = Math.round(CONFIG.alto * escala * dpr);
  ctx.setTransform(escala * dpr, 0, 0, escala * dpr, 0, 0);
  ctx.imageSmoothingEnabled = false; // cambiar el tamaño del canvas reinicia el contexto
}
addEventListener('resize', ajustarTamano); ajustarTamano();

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
function pidioEmpezar() {   // consume la pulsación: el paso siguiente del mismo frame ya no la ve
  const codigo = ['Enter', 'Space', 'Clic'].find((c) => recien.has(c));
  if (codigo) recien.delete(codigo);
  return Boolean(codigo);
}

let estado = { escena: 'inicio' };
function reiniciar() {   // todo lo que cambia durante la partida vive aquí
  estado = { escena: 'juego', tiempo: 0, puntos: 0, vidas: CONFIG.vidas,
    jugador: { x: CONFIG.ancho / 2, y: CONFIG.alto - 60 }, enemigos: [] };
}

const escenas = {
  inicio: { actualizar() { if (pidioEmpezar()) reiniciar(); }, dibujar() { /* título, controles, «Enter o clic» */ } },
  juego: {
    actualizar(dt) { estado.tiempo += dt; /* mover, generar, chocar; con 0 vidas: estado.escena = 'fin' */ },
    dibujar() { /* entidades y HUD */ },
  },
  fin: { actualizar() { if (pidioEmpezar()) reiniciar(); }, dibujar() { /* puntaje y «Enter o clic para reintentar» */ } },
};

function dibujar() { ctx.fillStyle = CONFIG.colores.fondo; ctx.fillRect(0, 0, CONFIG.ancho, CONFIG.alto); escenas[estado.escena].dibujar(); }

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
  dibujar(); requestAnimationFrame(frame);
}

// Ganchos de prueba (obligatorios): no cambian el juego. Detalle en estado-para-pruebas.
window.advanceTime = (ms) => { avanzar(ms / 1000); dibujar(); };
window.render_game_to_text = () => JSON.stringify({
  escena: estado.escena, tiempo: Math.round((estado.tiempo || 0) * 10) / 10,
  puntos: Math.floor(estado.puntos || 0), vidas: estado.vidas ?? CONFIG.vidas,
  jugador: estado.jugador ? { x: Math.round(estado.jugador.x), y: Math.round(estado.jugador.y) } : null,
  enemigos: (estado.enemigos || []).slice(0, 8).map((e) => ({ x: Math.round(e.x), y: Math.round(e.y) })),
  total_enemigos: (estado.enemigos || []).length,
  coordenadas: `px del canvas lógico ${CONFIG.ancho}×${CONFIG.alto}; origen arriba a la izquierda, y hacia abajo`,
});
window.__juego = { estado: () => estado, config: CONFIG };
requestAnimationFrame(frame);
</script>
</body>
</html>
```

## Ganchos de prueba (obligatorios, también en la versión final)
- **`advanceTime(ms)`**: la misma `avanzar()` del bucle, sin esperar, sin `setTimeout` y sin `DT_MAX`.
  En `inicio` y `fin` decide la lógica de esa escena (Enter reinicia).
- **`render_game_to_text()`**: JSON de menos de 1.000 caracteres, con los nombres de campo del spec,
  números redondeados y las 8–10 entidades más importantes. Solo lee: nunca modifica el estado.
- **`__juego`**: estado y configuración, para invariantes. Si el spec pide `window.__pruebas`, ver `estado-para-pruebas`.

## Reglas que evitan los bugs más comunes
- **Reinicio total**: lo que vive fuera de `estado` (un multiplicador, un temporizador) rompe el segundo intento.
- **Nada de `setTimeout`/`setInterval` para lógica**: siguen en pausa y tras reiniciar, y `advanceTime`
  no los adelanta. Usa temporizadores en `estado` que bajan con `dt`.
- **Iframe**: el teclado no llega hasta el primer clic; di «clic o Enter para empezar» y enfoca el canvas.
- **Pausa al perder el foco** (`visibilitychange`). **Sin almacenamiento** (`localStorage`, cookies) ni
  recursos externos (imágenes, fuentes, CDNs): en el iframe aislado fallan. El récord vive en una variable.
- **Escenas con los nombres del spec**, exactamente (`inicio`, `juego`, `fin`): los criterios comparan el texto.
- `actualizar` hace la lógica; `dibujar` solo pinta.

## Cómo se verifica
- El tester revisa sintaxis, recursos externos, errores de consola y canvas en blanco, y juega 4 s reales
  y 60 s con `advanceTime`. Si el spec pide los ganchos y faltan, el juego vuelve al developer.
- Los criterios de «Crea un clásico» leen `render_game_to_text()` al empezar y cada 5 s (`escena`,
  `vidas`, `puntos`…): los nombres y los tipos tienen que ser los del spec.
- En el banco de skills la plantilla corre entera: Enter empieza, 1.000 ms son 1 s de juego, una
  pulsación entre pasos no se pierde, el reinicio deja todo en cero y el estado en texto no cambia nada.
