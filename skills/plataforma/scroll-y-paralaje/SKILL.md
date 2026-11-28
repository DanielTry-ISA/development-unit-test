---
name: scroll-y-paralaje
description: Mundos que se desplazan con Canvas y JavaScript - desplazamiento del mundo en px/s, capas de fondo con paralaje que se repiten sin costuras, obstáculos que aparecen por distancia y no por tiempo, distancia en metros, puntos de control cada N metros, scroll vertical y carreteras que cambian de ancho según la distancia. Úsala para corredores, naves con scroll y carreteras.
metadata:
  capa: plataforma
  estado: activa
  version: "1"
  roles: "developer, tester"
  generos: "runner, shooter, carreras"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "scroll, paralaje, distancia, generacion, puntos-de-control"
  huella: 'paralaje|parallax|PX_POR_METRO|avanzarMundo|generarAdelante'
---

# Scroll y paralaje

El jugador casi no se mueve: **se mueve el mundo**. Lleva un solo número, `offset` (px recorridos), y
todo lo demás sale de ahí: la posición en pantalla, la distancia y qué aparece.

## Mundo, distancia y puntos de control

```js
const PX_POR_METRO = 10;
function avanzarMundo(m, dt) {
  m.offset += m.vel * dt;                       // vel en px/s
  m.distancia = m.offset / PX_POR_METRO;        // metros, para el HUD y los criterios
}
// Próximo punto de control: cada `cadaM` metros (400, 800, 1200…).
const proximoControl = (distancia, cadaM) => (Math.floor(distancia / cadaM) + 1) * cadaM;
// Al perder una vida se vuelve al último punto de control alcanzado.
const ultimoControl = (distancia, cadaM) => Math.floor(distancia / cadaM) * cadaM;
```

## Obstáculos que aparecen por distancia

Cada obstáculo tiene su `x` en el mundo; en pantalla está en `x - offset`. Se generan antes de que
entren por la derecha y se borran cuando salen por la izquierda. Así aparecen igual a cualquier velocidad
y con `advanceTime`.

```js
function generarAdelante(m, obstaculos, rand, anchoPantalla) {
  while (m.siguiente < m.offset + anchoPantalla + 120) {
    obstaculos.push({ x: m.siguiente, tipo: rand() < 0.5 ? "charco" : "tronco" });
    m.siguiente += 240 + rand() * 260;          // hueco entre obstáculos, en px del mundo
  }
  for (let i = obstaculos.length - 1; i >= 0; i--) if (obstaculos[i].x - m.offset < -80) obstaculos.splice(i, 1);
}
const enPantalla = (o, m) => o.x - m.offset;
```

## Capas con paralaje sin costuras

Cada capa se mueve a una fracción de la velocidad del mundo (lejos 0,2; cerca 1) y se repite con el
módulo, así nunca se acaba ni salta.

```js
function inicioCapa(offset, factor, anchoTile) {
  return -(((offset * factor) % anchoTile) + anchoTile) % anchoTile; // entre -anchoTile y 0
}
function dibujarCapa(ctx, capa, offset, anchoPantalla, alto) {
  for (let x = inicioCapa(offset, capa.factor, capa.ancho); x < anchoPantalla; x += capa.ancho) {
    capa.dibujar(ctx, x, alto);                 // una porción de ancho capa.ancho
  }
}
```

## Scroll vertical y carreteras

Lo mismo con `y`: en una nave con scroll o una carretera, el mundo baja. Lo que cambia con la distancia
se calcula con una función de la distancia, no con un contador que se suma.

```js
// Carretera: 4 carriles, pero cada `cada` m se angosta a 3 durante `largo` m.
function carrilesEn(distancia, cada = 2000, largo = 500, normal = 4, angosto = 3) {
  const k = Math.floor(distancia / cada);
  return k >= 1 && distancia - k * cada < largo ? angosto : normal;
}
// Fondo vertical que se repite: el mismo módulo, con alto en vez de ancho.
const inicioVertical = (offset, factor, altoTile) => (((offset * factor) % altoTile) + altoTile) % altoTile - altoTile;
```

## Errores comunes
- Mover cada obstáculo con `o.x -= vel * dt` y el fondo por separado: se desincronizan. Usa un solo
  `offset` y calcula la posición en pantalla.
- Generar obstáculos con un temporizador: al acelerar quedan más separados y con `advanceTime` se amontonan.
  Genera por distancia.
- `offset % ancho` sin el doble módulo: con números negativos aparece una franja vacía.
- Dibujar capas enormes en cada frame: precalcula cada porción en un canvas fuera de pantalla
  (ver rendimiento-en-canvas).
- Contar la distancia en px y mostrarla como metros: el criterio y el HUD no coinciden.

## Cómo se verifica
Campos de `render_game_to_text` que miran los criterios (corredor, nave con scroll y carretera):
- `distancia` en metros (crece con el tiempo), `vel_avance` o `vel_scroll` en px/s al empezar;
- `proximo_control = proximoControl(distancia, cadaM)`: al empezar es el primer punto de control;
- `carriles = carrilesEn(distancia)` en la carretera;
- `jugador: {x, y}` en px de pantalla: el corredor queda en su tercio y la nave dentro del canvas.

Para el salto del corredor, `__pruebas.saltar()` llama a la misma función que la tecla de salto (ver
movimiento-y-salto-que-se-sienten-bien) y `en_el_aire` dice si todavía no aterrizó.
