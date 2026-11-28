---
name: formaciones-y-oleadas
description: Enemigos en grupo con Canvas y JavaScript - formación que va de lado a lado y baja al tocar un borde, que se acelera cuando quedan pocos, picadas en curva cada N segundos, oleadas con patrones (fila, zigzag, círculo) y un jefe que aparece a un tiempo dado. Úsala para disparos fijos, naves con scroll y defensas.
metadata:
  capa: plataforma
  estado: activa
  version: "1"
  roles: "developer, tester"
  generos: "arcade, shooter"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "formacion, oleadas, patrones, picada, jefe, enemigos"
  huella: 'b[eé]zier|\(1\s*-\s*\w+\)\s*\*\s*\(1\s*-\s*\w+\)|lanzarPicada|moverFormacion|relojDePicadas'
---

# Formaciones y oleadas

Una formación es **un solo desplazamiento** (x, y) más la posición fija de cada miembro dentro de ella.
Mover miembro por miembro hace que se desordenen y que el borde se detecte tarde.

## Formación que va y viene y baja al tocar un borde

```js
function crearFormacion(filas, cols, sepX, sepY, x0, y0) {
  const miembros = [];
  for (let f = 0; f < filas; f++) for (let c = 0; c < cols; c++) {
    miembros.push({ fila: f, col: c, dx: c * sepX, dy: f * sepY, vivo: true, picada: null });
  }
  return { x: x0, y: y0, dir: 1, ancho: 28, alto: 22, miembros, total: filas * cols };
}
// Mueve la formación; al tocar un borde baja `bajada` px una sola vez y cambia de sentido.
function moverFormacion(F, dt, anchoCanvas, velBase, bajada) {
  const vivos = F.miembros.filter((m) => m.vivo && !m.picada);
  if (!vivos.length) return;
  const vel = velBase * (1 + 2 * (1 - vivos.length / F.total)); // hasta 3 veces más rápida al final
  F.x += F.dir * vel * dt;
  const izq = F.x + Math.min(...vivos.map((m) => m.dx));
  const der = F.x + Math.max(...vivos.map((m) => m.dx)) + F.ancho;
  if ((F.dir > 0 && der >= anchoCanvas) || (F.dir < 0 && izq <= 0)) {
    F.x -= F.dir > 0 ? der - anchoCanvas : izq; // se apoya justo en el borde: no lo vuelve a tocar
    F.dir = -F.dir;
    F.y += bajada;
  }
}
// Altura de la fila más baja con alguien vivo: si llega al jugador, termina la partida.
function bordeInferior(F) {
  const vivos = F.miembros.filter((m) => m.vivo && !m.picada);
  return vivos.length ? F.y + Math.max(...vivos.map((m) => m.dy)) + F.alto : -Infinity;
}
```

## Picada en curva cada N segundos

Una curva de Bézier cuadrática desde el lugar en la formación hasta el jugador. El reloj acumula dt:
con `advanceTime` funciona igual que en tiempo real.

```js
function lanzarPicada(F, m, objetivoX, objetivoY, duracion) {
  const x0 = F.x + m.dx, y0 = F.y + m.dy;
  const lado = objetivoX > x0 ? 1 : -1;
  m.picada = { t: 0, dur: duracion, p0: [x0, y0], p1: [x0 + lado * 180, (y0 + objetivoY) / 2], p2: [objetivoX, objetivoY] };
}
function avanzarPicada(m, dt) { // devuelve true al terminar la curva
  const p = m.picada;
  p.t = Math.min(1, p.t + dt / p.dur);
  const u = 1 - p.t;
  m.x = u * u * p.p0[0] + 2 * u * p.t * p.p1[0] + p.t * p.t * p.p2[0];
  m.y = u * u * p.p0[1] + 2 * u * p.t * p.p1[1] + p.t * p.t * p.p2[1];
  return p.t >= 1;
}
function relojDePicadas(estado, F, dt, cadaS, jugador) {
  estado.reloj += dt;
  if (estado.reloj < cadaS) return;
  estado.reloj -= cadaS;
  const candidatos = F.miembros.filter((m) => m.vivo && !m.picada);
  if (!candidatos.length) return;
  const m = candidatos[candidatos.length - 1]; // uno de la fila más baja
  lanzarPicada(F, m, jugador.x, jugador.y, 1.6);
  estado.picadas += 1; // contador para las pruebas
}
```

## Oleadas con patrón y jefe por tiempo

Cada enemigo guarda su patrón y su tiempo propio: la posición sale de una fórmula, sin acumular errores.

```js
function posicionEnPatron(tipo, i, t, x0) {
  if (tipo === "fila") return [x0 + i * 48, -30 + t * 110];
  if (tipo === "zigzag") return [x0 + Math.sin(t * 2.5 + i * 0.6) * 90, -30 + t * 90 + i * 36];
  const ang = t * 1.8 + (i * Math.PI * 2) / 6; // círculo que baja
  return [x0 + Math.cos(ang) * 70, -30 + t * 70 + Math.sin(ang) * 70];
}
function crearOleada(rand, anchoCanvas) {
  const tipos = ["fila", "zigzag", "circulo"];
  const n = 5 + Math.floor(rand() * 4); // de 5 a 8
  const tipo = tipos[Math.floor(rand() * 3)];
  const x0 = 60 + rand() * (anchoCanvas - 240);
  return Array.from({ length: n }, (_, i) => ({ tipo, i, t: 0, x0, x: 0, y: 0, vivo: true }));
}
function actualizarJefe(estado, dt, jefeS, jefePV) {
  estado.tiempo += dt;
  if (!estado.jefe && !estado.jefeVisto && estado.tiempo >= jefeS) {
    estado.jefe = { vida: jefePV, x: 240, dir: 1 };
    estado.jefeVisto = true; // una sola vez por tramo
  }
}
```

## Errores comunes
- Detectar el borde con cada miembro por separado: la formación baja varias veces en el mismo frame.
  Calcula el borde de la formación entera y bajala una vez.
- No apoyar la formación en el borde después de bajar: al frame siguiente vuelve a «tocarlo» y baja otra vez.
- Contar los tiempos con frames (`cada 480 frames`): a 144 Hz pasa todo antes. Usa segundos y dt.
- Olvidar a los que están en picada al calcular el borde o al terminar la oleada.
- Un jefe que aparece por tiempo y vuelve a aparecer: marca que ya salió.

## Cómo se verifica
Campos de `render_game_to_text` que miran los criterios (invasores, nave con scroll, defensa):
- `enemigos`: **lista** de los vivos con `{x, y}` (el criterio cuenta con `#enemigos`);
- `formacion_y`: `bordeInferior(F)`; `picadas`: el contador de `relojDePicadas`;
- `jefe`: la vida del jefe o `null`; `enemigos` de la oleada, también como lista.

Funciones de prueba (`window.__pruebas`, ver estado-para-pruebas):
- `formacion_abajo()` pone `F.y` para que `bordeInferior(F)` llegue al jugador: la lógica normal termina
  la partida;
- `llamar_jefe()` pone `estado.tiempo = jefeS`;
- `inmortal()` evita que el jugador pierda vidas mientras se mide el reloj de picadas.
