---
name: fisica-de-naves
description: Física de naves y sondas con Canvas y JavaScript - giro y empuje con inercia, roce que no depende de los FPS, tope de velocidad, envoltura de bordes, rocas que se parten, invulnerabilidad al reaparecer, gravedad con combustible y aterrizaje suave según velocidad, inclinación y patas. Úsala para juegos de naves con inercia y de aterrizaje.
metadata:
  capa: plataforma
  estado: activa
  version: "1"
  roles: "developer, tester"
  generos: "arcade, shooter, fisica"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "inercia, empuje, envoltura, gravedad, aterrizaje, combustible"
  huella: 'function\s+(envolver|pilotar|partir|reaparecer)\b|Math\.pow\([^)]*\bdt\b'
---

# Física de naves

Todo en segundos: velocidades en px/s, aceleraciones en px/s² y giro en radianes/s. El ángulo 0 apunta
hacia arriba y crece en sentido horario: `adelante = (sin a, -cos a)`.

## Nave con inercia, roce y tope

```js
// c = { giro: rad/s, empuje: px/s², roce: fracción por cuadro a 60 Hz, vmax: px/s }
function pilotar(n, dt, mando, c) {
  n.ang += mando.girar * c.giro * dt;                // girar: -1, 0 o 1
  if (mando.empujar) {
    n.vx += Math.sin(n.ang) * c.empuje * dt;
    n.vy -= Math.cos(n.ang) * c.empuje * dt;
  }
  const k = Math.pow(1 - c.roce, dt * 60);            // «1 % por cuadro», igual a 60 o a 144 Hz
  n.vx *= k; n.vy *= k;
  const v = Math.hypot(n.vx, n.vy);
  if (v > c.vmax) { n.vx *= c.vmax / v; n.vy *= c.vmax / v; }
  n.x += n.vx * dt; n.y += n.vy * dt;
}
// Lo que sale por un borde entra por el opuesto (también disparos y rocas).
function envolver(o, w, h) { o.x = ((o.x % w) + w) % w; o.y = ((o.y % h) + h) % h; }
// Choque nave-roca con círculos, sin raíz cuadrada.
const tocan = (a, b) => (a.x - b.x) ** 2 + (a.y - b.y) ** 2 < (a.r + b.r) ** 2;
```

## Rocas que se parten e invulnerabilidad

```js
const RADIO = { 3: 46, 2: 26, 1: 14 };              // grande, mediana, pequeña
function partir(roca, rand) {                       // grande → 2 medianas; mediana → 3 pequeñas
  const n = roca.tam === 3 ? 2 : roca.tam === 2 ? 3 : 0;
  const hijos = [];
  for (let i = 0; i < n; i++) {
    const ang = rand() * Math.PI * 2, vel = Math.hypot(roca.vx, roca.vy) * 1.3 + 30;
    hijos.push({ tam: roca.tam - 1, r: RADIO[roca.tam - 1], x: roca.x, y: roca.y, vx: Math.cos(ang) * vel, vy: Math.sin(ang) * vel });
  }
  return hijos;
}
function contarRocas(rocas) {
  return { grandes: rocas.filter((r) => r.tam === 3).length, medianas: rocas.filter((r) => r.tam === 2).length,
    pequenas: rocas.filter((r) => r.tam === 1).length };
}
function reaparecer(n, w, h, segundos) { Object.assign(n, { x: w / 2, y: h / 2, vx: 0, vy: 0, ang: 0, invulnerable: segundos }); }
// En cada paso: n.invulnerable = Math.max(0, n.invulnerable - dt); si es > 0, ignorar choques y parpadear.
```

## Aterrizaje con gravedad y combustible

```js
// c = { gravedad: px/s², empuje: px/s², gasto: unidades/s }
function caer(s, dt, motor, c) {
  s.vy += c.gravedad * dt;
  if (motor && s.combustible > 0) {
    s.vx += Math.sin(s.ang) * c.empuje * dt;
    s.vy -= Math.cos(s.ang) * c.empuje * dt;
    s.combustible = Math.max(0, s.combustible - c.gasto * dt);
  }
  s.x += s.vx * dt; s.y += s.vy * dt;
}
// Al tocar el suelo: «bien» si las dos patas están sobre la plataforma y es suave; si no, «choque».
function juzgarAterrizaje(s, plataforma, lim) {
  const patas = s.x - s.mediaBase >= plataforma.x && s.x + s.mediaBase <= plataforma.x + plataforma.ancho;
  const grados = Math.abs(((s.ang * 180) / Math.PI + 540) % 360 - 180);
  const suave = Math.abs(s.vy) < lim.vVertical && Math.abs(s.vx) < lim.vHorizontal && grados < lim.grados;
  return patas && suave ? "bien" : "choque";
}
```

## Errores comunes
- Roce como `vx *= 0.99` en cada frame: a 144 Hz frena 2,4 veces más. Usa `Math.pow(1 - roce, dt * 60)`.
- Tope de velocidad por eje (`vx = Math.min(vx, vmax)`): en diagonal se va más rápido. Limita el módulo.
- Envolver con `if (x > w) x = 0`: se pierde lo que sobra y en bordes negativos falla. Usa el módulo.
- Partir la roca en el mismo lugar sin velocidad propia: los hijos quedan encimados y se destruyen juntos.
- Medir la inclinación sin normalizar el ángulo: después de varias vueltas, 362° parece 362 y no 2.
- Gastar combustible con el motor apagado, o seguir empujando con el tanque vacío.

## Cómo se verifica
Campos de `render_game_to_text` que miran los criterios (asteroides y aterrizaje):
- `dron: {x, y, vel}` con `vel = Math.hypot(vx, vy)`: nunca pasa de `vmax` y `x`, `y` quedan dentro del
  canvas gracias a `envolver`;
- `chatarra: contarRocas(rocas)` y `disparos` como lista;
- `sonda: {x, y, vx, vy, angulo}` en grados, `combustible`, `gravedad`, `aterrizajes` y `plataformas`
  como lista de `{x, ancho, puntos}`.

Funciones de prueba (`window.__pruebas`):
- `partir_grande()` y `partir_mediana()` reemplazan una roca por `partir(roca)`;
- `posar_suave()` deja la sonda derecha, quieta y justo encima de la plataforma más ancha, y deja que
  `caer` y `juzgarAterrizaje` hagan el resto;
- `posar_brusco()` hace lo mismo, pero cayendo a 80 px/s: debe contar como choque y descontar combustible.
