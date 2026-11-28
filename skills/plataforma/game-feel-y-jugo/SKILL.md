---
name: game-feel-y-jugo
description: Técnicas de "jugo" (juice) que hacen que cada acción se sienta - screen shake por trauma, hit stop, destellos, partículas, squash and stretch, easing, cámara con suavizado independiente de los FPS y variación de tono en el sonido. Úsala para pulir un juego que funciona pero se siente plano, o cuando el reviewer pida más feedback.
metadata:
  capa: plataforma
  estado: activa
  version: "2"
  roles: "developer, reviewer"
  generos: "todos"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "game-feel, juice, screen-shake, hit-stop, particulas, easing, camara, feedback"
  huella: 'trauma|hit_?stop|conHitStop|easeOut'
---

# Game feel y "jugo"

Regla: **toda acción del jugador tiene respuesta visual y sonora** en el mismo frame.

## Screen shake por trauma
No sacudas con un valor fijo. Acumula "trauma" (0 a 1) con cada golpe; la sacudida es trauma² y el
trauma baja solo. Golpes pequeños casi no se notan; varios seguidos se sienten fuertes.

```js
const camara = { trauma: 0 };
function agregarTrauma(cantidad) { camara.trauma = Math.min(1, camara.trauma + cantidad); }

function aplicarSacudida(dt) {
  camara.trauma = Math.max(0, camara.trauma - dt * 1.5);   // se calma en ~0,7 s
  const s = camara.trauma ** 2;
  const dx = 12 * s * (Math.random() * 2 - 1);
  const dy = 12 * s * (Math.random() * 2 - 1);
  const ang = 0.05 * s * (Math.random() * 2 - 1);
  ctx.save();
  ctx.translate(CONFIG.ancho / 2 + dx, CONFIG.alto / 2 + dy);
  ctx.rotate(ang);
  ctx.translate(-CONFIG.ancho / 2, -CONFIG.alto / 2);
  // ... dibujar el mundo ... luego ctx.restore() antes del HUD
}
```

El HUD no se sacude: dibújalo después de `ctx.restore()`.

## Hit stop (congelar el impacto)
En golpes importantes, detén la lógica 40–100 ms. El cerebro lo lee como un impacto fuerte.

```js
// Envuelve la lógica: mientras dura el hit stop, el mundo no avanza (el HUD y los efectos sí).
function conHitStop(estado, dt, actualizarMundo) {
  if (estado.hitStop > 0) { estado.hitStop = Math.max(0, estado.hitStop - dt); return; }
  actualizarMundo(dt);
}
// al golpear: estado.hitStop = 0.06;
```

## Destello y retroceso
- Dibuja la entidad golpeada en blanco 2–3 frames.
- Empújala en la dirección del golpe (knockback) y frénala rápido.
- Invulnerabilidad con parpadeo: `if (Math.floor(invulnerable * 20) % 2) return;` al dibujar.

## Partículas
Ráfagas cortas en cada evento: polvo al aterrizar, chispas al golpear, confeti al ganar.
Cada partícula: posición, velocidad, vida, color; achícala y bájale la opacidad según la vida restante.
Usa un pool (ver `rendimiento-en-canvas`).

## Squash and stretch
Al saltar, estira en vertical (escala 0,8 × 1,2); al aterrizar, aplasta (1,2 × 0,8); vuelve a 1 en ~0,1 s.
Conserva el área: si una escala sube, la otra baja.

## Easing en vez de movimientos lineales
```js
const easeOutQuad = (t) => 1 - (1 - t) * (1 - t);
const easeOutBack = (t) => 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2;
```
Úsalos en menús, textos que aparecen, puntaje que "salta" y cámara.

## Cámara con suavizado independiente de los FPS
`cam += (objetivo - cam) * 0.1` depende de los FPS. La versión correcta:

```js
function seguirCamara(cam, objetivo, dt, velocidad = 8) { // velocidad ~ 5–10
  const k = 1 - Math.exp(-velocidad * dt);
  cam.x += (objetivo.x - cam.x) * k;
  cam.y += (objetivo.y - cam.y) * k;
}
```

Adelanta la cámara un poco en la dirección en que se mueve el jugador para que vea lo que viene.

## Sonido
- Varía el tono ±5–10 % en cada repetición: el mismo sonido 50 veces seguidas cansa.
- Pitch que sube en combos (cada moneda seguida suena una nota más alta).

## No exagerar
- Ofrece una opción para reducir sacudidas y destellos.
- Evita destellos de pantalla completa más de 3 veces por segundo (riesgo de fotosensibilidad).

## Cómo se verifica
- Los efectos no cambian el estado de juego: la sacudida, las partículas y el destello no deben mover
  posiciones, vidas ni puntos que muestra `render_game_to_text`.
- El hit stop descuenta su tiempo con dt: con `advanceTime` termina igual que en tiempo real. Si queda
  colgado, el estado deja de cambiar y la prueba lo marca.
- Nunca más de 3 destellos de pantalla completa por segundo.
