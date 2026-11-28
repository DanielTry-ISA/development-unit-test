---
name: puzzles-de-caida
description: Puzzles de piezas que caen con Canvas y JavaScript - pozo en matriz, pieza de 3 celdas en L que gira en pasos de 90° con empuje contra paredes, choque y fijado, gravedad por celda, líneas de 3 o más iguales en horizontal y vertical, cadenas que multiplican el puntaje, próxima pieza y subir de nivel por borrados. Úsala para juegos de bloques que caen.
metadata:
  capa: plataforma
  estado: activa
  version: "1"
  roles: "developer, tester"
  generos: "puzzle, caida-de-piezas"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "pozo, piezas, rotacion, gravedad, cadenas, combos"
  huella: 'buscarLineas|function\s+gravedad|function\s+cabe\b'
---

# Puzzles de caída

El pozo es una matriz `pozo[fila][col]` con `null` (vacío) o el color. La pieza que cae **no está en el
pozo**: tiene su posición y sus celdas relativas, y solo se copia al pozo al fijarse.

## Pieza en L de 3 celdas y su giro

Las celdas viven en un cuadro de 2×2: girar 90° es `(x, y) → (1 - y, x)`. Si no cabe al girar, se prueba
empujarla una columna a cada lado.

```js
function nuevaPieza(rand, colores, cols) {
  const celdas = [[0, 0], [0, 1], [1, 1]];
  return { col: Math.floor(cols / 2) - 1, fila: -1, celdas, colores: celdas.map(() => colores[Math.floor(rand() * colores.length)]) };
}
function cabe(pozo, p, dc = 0, df = 0, celdas = p.celdas) {
  return celdas.every(([x, y]) => {
    const c = p.col + x + dc, f = p.fila + y + df;
    return c >= 0 && c < pozo[0].length && f < pozo.length && (f < 0 || pozo[f][c] === null);
  });
}
function girar(pozo, p) {
  const nuevas = p.celdas.map(([x, y]) => [1 - y, x]);
  for (const empuje of [0, -1, 1]) {
    if (cabe(pozo, p, empuje, 0, nuevas)) { p.celdas = nuevas; p.col += empuje; return true; }
  }
  return false; // no gira: queda como estaba
}
const celdasAbsolutas = (p) => p.celdas.map(([x, y]) => [p.col + x, p.fila + y]);
```

## Bajar, fijar y resolver cadenas

```js
// Baja una fila; si no puede, la fija. Devuelve true al fijar.
function bajar(pozo, p) {
  if (cabe(pozo, p, 0, 1)) { p.fila += 1; return false; }
  p.celdas.forEach(([x, y], i) => { if (p.fila + y >= 0) pozo[p.fila + y][p.col + x] = p.colores[i]; });
  return true;
}
// Gravedad por celda: cada columna se compacta hacia abajo.
function gravedad(pozo) {
  for (let c = 0; c < pozo[0].length; c++) {
    const col = [];
    for (let f = pozo.length - 1; f >= 0; f--) if (pozo[f][c] !== null) col.push(pozo[f][c]);
    for (let f = pozo.length - 1, i = 0; f >= 0; f--, i++) pozo[f][c] = i < col.length ? col[i] : null;
  }
}
// Celdas en líneas de `min` o más iguales, en horizontal o vertical (sin diagonales).
function buscarLineas(pozo, min = 3) {
  const marcadas = new Set(), F = pozo.length, C = pozo[0].length;
  const tramo = (celdas) => { if (celdas.length >= min) celdas.forEach((k) => marcadas.add(k)); };
  for (let f = 0; f < F; f++) {
    let run = [];
    for (let c = 0; c <= C; c++) {
      const v = c < C ? pozo[f][c] : null;
      if (v !== null && run.length && pozo[f][c - 1] === v) run.push(f + "," + c);
      else { tramo(run); run = v !== null ? [f + "," + c] : []; }
    }
  }
  for (let c = 0; c < C; c++) {
    let run = [];
    for (let f = 0; f <= F; f++) {
      const v = f < F ? pozo[f][c] : null;
      if (v !== null && run.length && pozo[f - 1][c] === v) run.push(f + "," + c);
      else { tramo(run); run = v !== null ? [f + "," + c] : []; }
    }
  }
  return marcadas;
}
// Tras fijar: gravedad, borrar, gravedad… cada paso de la cadena multiplica el puntaje.
function resolver(pozo, puntosPorCelda) {
  let paso = 0, borrados = 0, puntos = 0;
  gravedad(pozo);
  for (let lineas = buscarLineas(pozo); lineas.size; lineas = buscarLineas(pozo)) {
    paso += 1;
    lineas.forEach((k) => { const [f, c] = k.split(",").map(Number); pozo[f][c] = null; });
    borrados += lineas.size;
    puntos += lineas.size * puntosPorCelda * paso;
    gravedad(pozo);
  }
  return { paso, borrados, puntos };
}
```

## Ritmo y nivel

```js
// Segundos por fila: baja un % por nivel, con un mínimo.
const caidaS = (inicial, nivel, pct, minimo) => Math.max(minimo, inicial * Math.pow(1 - pct / 100, nivel - 1));
// Nivel según los borrados: el nivel se calcula, no se suma, así no se salta ni se repite.
const nivelPor = (borrados, porNivel) => 1 + Math.floor(borrados / porNivel);
```

## Errores comunes
- Meter la pieza que cae en el pozo en cada frame: después no se distingue qué está fijo.
- Girar sin comprobar `cabe`: la pieza queda dentro de la pared o de otras celdas.
- Borrar mientras se recorre la matriz: se pierden líneas. Primero marca todo y después borra.
- Contar cadenas sin volver a aplicar gravedad entre pasos: las celdas quedan flotando.
- Fin de partida: cuando la pieza **nueva** no cabe en su posición inicial, no cuando algo toca arriba.

## Cómo se verifica
Campos de `render_game_to_text` que miran los criterios de bloques que caen:
- `pieza: {celdas, colores}`, con `celdas = celdasAbsolutas(pieza)` como lista de `[col, fila]`: el
  criterio comprueba que sean 3 y que formen una L (`forma L`);
- `proxima` con el mismo formato; `columnas` y `filas` del pozo;
- `caida_s` (de `caidaS`), `nivel` (de `nivelPor`), `borrados` y `colores` (cuántos se usan).

Función de prueba: `__pruebas.completar_nivel()` suma a los borrados lo que falta para el siguiente
nivel; como el nivel sale de `nivelPor`, sube solo.
