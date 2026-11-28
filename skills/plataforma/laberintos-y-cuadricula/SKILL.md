---
name: laberintos-y-cuadricula
description: Juegos en cuadrícula con Canvas y JavaScript - laberinto generado con caminos alternativos, movimiento por casillas que nunca atraviesa paredes, giro anticipado en el próximo cruce, perseguidores por camino más corto, rastro y zona de patrulla, y un paso por pulsación. Úsala para laberintos con persecución, serpientes y cruces por casillas.
metadata:
  capa: plataforma
  estado: activa
  version: "1"
  roles: "developer, tester"
  generos: "arcade, puzzle"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "cuadricula, laberinto, persecucion, bfs, movimiento-por-casillas"
  huella: '\bbfs\b|(cola|queue|frontera)\.shift\(|function\s+distancias|function\s+generarLaberinto'
---
# Laberintos y cuadrícula

La regla de oro: **la lógica vive en casillas enteras; los píxeles son solo para dibujar.** Una entidad
está en una casilla y avanza hacia la vecina con un progreso de 0 a 1. Solo empieza a moverse hacia una
casilla libre, así que nunca puede quedar dentro de una pared.

## Laberinto con caminos alternativos

Usa tamaños impares (19×15): las paredes quedan en las filas y columnas pares. `rand` es un azar con
semilla (ver azar-justo-y-procedural).

```js
function generarLaberinto(cols, filas, rand, extra = 0.12) {
  const g = Array.from({ length: filas }, () => Array(cols).fill(1)); // 1 pared, 0 pasillo
  const pila = [[1, 1]];
  g[1][1] = 0;
  while (pila.length) {
    const [x, y] = pila[pila.length - 1];
    const vecinas = [[2, 0], [-2, 0], [0, 2], [0, -2]]
      .map(([dx, dy]) => [x + dx, y + dy, dx, dy])
      .filter(([nx, ny]) => nx > 0 && ny > 0 && nx < cols - 1 && ny < filas - 1 && g[ny][nx] === 1);
    if (!vecinas.length) { pila.pop(); continue; }
    const [nx, ny, dx, dy] = vecinas[Math.floor(rand() * vecinas.length)];
    g[y + dy / 2][x + dx / 2] = 0;
    g[ny][nx] = 0;
    pila.push([nx, ny]);
  }
  // El árbol tiene un solo camino entre dos casillas: abrir algunas paredes da rutas para escapar.
  for (let y = 1; y < filas - 1; y++) for (let x = 1; x < cols - 1; x++) {
    if (g[y][x] !== 1 || rand() >= extra) continue;
    const h = g[y][x - 1] === 0 && g[y][x + 1] === 0, v = g[y - 1][x] === 0 && g[y + 1][x] === 0;
    if (h !== v) g[y][x] = 0; // solo paredes que separan dos pasillos en línea
  }
  return g;
}
const libre = (g, col, fila) => g[fila] !== undefined && g[fila][col] === 0;
```

## Moverse por casillas, con giro anticipado

`e = { col, fila, dir: [dx, dy] o null, pedida: [dx, dy] o null, prog: 0..1, vel: casillas/s }`. La
dirección pedida se guarda y se aplica en el próximo centro de casilla donde se pueda girar.

```js
function pedir(e, d) {
  if (e.dir && d[0] === -e.dir[0] && d[1] === -e.dir[1] && e.prog > 0) { // media vuelta inmediata
    e.col += e.dir[0]; e.fila += e.dir[1]; e.prog = 1 - e.prog; e.dir = d; e.pedida = null; return;
  }
  e.pedida = d;
}
function decidir(e, g) { // solo se llama en el centro de una casilla
  const p = e.pedida;
  if (p && libre(g, e.col + p[0], e.fila + p[1])) { e.dir = p; e.pedida = null; }
  if (e.dir && !libre(g, e.col + e.dir[0], e.fila + e.dir[1])) e.dir = null; // pared adelante: se para
}
function mover(e, g, dt, alCentro) { // alCentro(e): el perseguidor elige su rumbo en cada centro
  if (!e.dir) { if (alCentro) alCentro(e); decidir(e, g); if (!e.dir) return; }
  e.prog += e.vel * dt;
  while (e.prog >= 1) {
    e.col += e.dir[0]; e.fila += e.dir[1]; e.prog -= 1;
    if (alCentro) alCentro(e);
    decidir(e, g);
    if (!e.dir) { e.prog = 0; return; }
  }
}
// Para dibujar: casilla + progreso, por el tamaño de la casilla.
const posicion = (e, tam) => [(e.col + (e.dir ? e.dir[0] * e.prog : 0)) * tam, (e.fila + (e.dir ? e.dir[1] * e.prog : 0)) * tam];
```

## Perseguidores: camino más corto, rastro y zona

Un BFS desde el objetivo da la distancia a cada casilla. En cada centro (`mover(p, g, dt, (q) => rumbo(q,
g, d))`) el perseguidor elige la vecina más cercana y no da media vuelta salvo en un callejón.

```js
function distancias(g, col, fila) {
  const d = g.map((r) => r.map(() => Infinity));
  const cola = [[col, fila]];
  d[fila][col] = 0;
  while (cola.length) {
    const [x, y] = cola.shift();
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      if (libre(g, x + dx, y + dy) && d[y + dy][x + dx] === Infinity) { d[y + dy][x + dx] = d[y][x] + 1; cola.push([x + dx, y + dy]); }
    }
  }
  return d;
}
function rumbo(e, g, d) { // pone e.pedida hacia la vecina más cercana al objetivo
  const opciones = [[1, 0], [-1, 0], [0, 1], [0, -1]].filter(([dx, dy]) => libre(g, e.col + dx, e.fila + dy));
  const sinVolver = opciones.filter(([dx, dy]) => !e.dir || dx !== -e.dir[0] || dy !== -e.dir[1]);
  const lista = sinVolver.length ? sinVolver : opciones;
  lista.sort((a, b) => d[e.fila + a[1]][e.col + a[0]] - d[e.fila + b[1]][e.col + b[0]]);
  if (lista.length) e.pedida = lista[0];
}
// Rastro: dónde estaba el jugador hace `hace` segundos (para el que «sigue el rastro»).
function anotar(rastro, t, j) { rastro.push({ t, col: j.col, fila: j.fila }); while (rastro.length > 2 && rastro[1].t < t - 10) rastro.shift(); }
function dondeEstaba(rastro, t, hace) {
  for (let i = rastro.length - 1; i >= 0; i--) if (rastro[i].t <= t - hace) return rastro[i];
  return rastro[0];
}
// Zona: persigue solo si el jugador entra; si no, patrulla hacia un punto fijo de la zona.
const enZona = (z, j) => j.col >= z.c0 && j.col <= z.c1 && j.fila >= z.f0 && j.fila <= z.f1;
```

## Serpientes y cruces: un paso por pulsación

```js
// Serpiente: la cabeza no puede girar hacia el cuerpo (media vuelta de golpe).
function girarSerpiente(s, d) { if (d[0] !== -s.dir[0] || d[1] !== -s.dir[1]) s.proxima = d; }
// Cruce por casillas: una pulsación = una casilla; mantener apretado no repite (e.repeat).
function teclaPaso(e, jugador, filas) {
  if (e.repeat) return;
  if (e.code === "ArrowUp" || e.code === "KeyW") jugador.fila = Math.max(0, jugador.fila - 1);
  if (e.code === "ArrowDown" || e.code === "KeyS") jugador.fila = Math.min(filas - 1, jugador.fila + 1);
}
```

## Errores comunes
- Mover en píxeles y chequear paredes con decimales: en las esquinas se atraviesan. Decide solo en el
  centro de la casilla.
- Girar fuera del centro: deja a la entidad «entre» casillas y termina dentro de una pared.
- Tamaños pares: el borde derecho o el de abajo queda sin pared.
- Perseguidores que dan media vuelta en cada cruce: tiemblan. Prohíbe volver salvo en callejones.
- Todos los perseguidores con el mismo objetivo: se apilan. Dale a cada uno una regla distinta.

## Cómo se verifica
Los criterios de las plantillas (laberinto, serpiente, cruzar el camino) miran estos campos de
`render_game_to_text` (ver estado-para-pruebas):
- `jugador: {col, fila}` y `perseguidores: [{col, fila, aturdido}]`, en casillas enteras;
- `jugador_en_pared` y `perseguidores_en_pared`, calculados con `libre()`: tienen que dar 0 siempre;
- `recogibles_restantes`, `nivel`, `vel_jugador` y `vel_perseguidores` (casillas/s);
- en la serpiente, `cabeza: {col, fila}` y `cajas` como lista; en el cruce, `jugador.fila`.

Funciones de prueba (`window.__pruebas`): `completar_nivel()` vacía lo que falta recoger y deja que la
lógica normal suba el nivel; `intentar_media_vuelta()` llama a `girarSerpiente` con la dirección contraria.
