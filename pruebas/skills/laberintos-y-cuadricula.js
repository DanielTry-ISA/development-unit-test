// Preparación: azar con semilla para que la prueba sea repetible.
function semilla(n) { let a = n >>> 0; return () => { a = (a * 1664525 + 1013904223) >>> 0; return a / 4294967296; }; }
// @pruebas
(() => {
  const rand = semilla(7);
  const g = generarLaberinto(19, 15, rand);
  prueba("bordes son pared", g[0].every((v) => v === 1) && g[14].every((v) => v === 1) && g.every((r) => r[0] === 1 && r[18] === 1));
  // todos los pasillos conectados
  const d = distancias(g, 1, 1);
  let abiertos = 0, alcanzados = 0, aristas = 0;
  for (let y = 0; y < 15; y++) for (let x = 0; x < 19; x++) if (g[y][x] === 0) {
    abiertos++; if (d[y][x] < Infinity) alcanzados++;
    if (libre(g, x + 1, y)) aristas++; if (libre(g, x, y + 1)) aristas++;
  }
  prueba("todo conectado", abiertos === alcanzados);
  prueba("hay caminos alternativos (ciclos)", aristas > abiertos - 1);
  // el que se mueve nunca queda en una pared
  const e = { col: 1, fila: 1, dir: null, pedida: null, prog: 0, vel: 6 };
  const dirs = [[1, 0], [-1, 0], [0, 1], [0, -1]];
  let enPared = 0, movio = false;
  for (let i = 0; i < 2000; i++) {
    if (i % 17 === 0) pedir(e, dirs[Math.floor(rand() * 4)]);
    const antes = e.col + "," + e.fila;
    mover(e, g, 1 / 60);
    if (!libre(g, e.col, e.fila)) enPared++;
    if (antes !== e.col + "," + e.fila) movio = true;
  }
  prueba("nunca en una pared", enPared === 0);
  prueba("se mueve", movio);
  // media vuelta inmediata mantiene la posición continua
  const f = { col: 1, fila: 1, dir: null, pedida: null, prog: 0, vel: 4 };
  const g2 = [[1, 1, 1, 1, 1], [1, 0, 0, 0, 1], [1, 1, 1, 1, 1]];
  pedir(f, [1, 0]); mover(f, g2, 0.1);
  const [x1] = posicion(f, 10);
  pedir(f, [-1, 0]);
  const [x2] = posicion(f, 10);
  prueba("media vuelta sin salto", Math.abs(x1 - x2) < 1e-9 && f.dir[0] === -1);
  // el perseguidor llega al objetivo por el camino más corto
  const p = { col: 17, fila: 13, dir: null, pedida: null, prog: 0, vel: 5 };
  const meta = distancias(g, 1, 1);
  for (let i = 0; i < 4000 && !(p.col === 1 && p.fila === 1); i++) mover(p, g, 1 / 60, (q) => rumbo(q, g, meta));
  prueba("el perseguidor llega", p.col === 1 && p.fila === 1);
  // rastro
  const r = [];
  for (let t = 0; t <= 5; t += 0.5) anotar(r, t, { col: Math.round(t * 2), fila: 1 });
  const hace2 = dondeEstaba(r, 5, 2);
  prueba("rastro de hace 2 s", hace2.t <= 3 && hace2.col === 6);
  prueba("zona", enZona({ c0: 1, c1: 5, f0: 1, f1: 5 }, { col: 3, fila: 4 }) && !enZona({ c0: 1, c1: 5, f0: 1, f1: 5 }, { col: 9, fila: 4 }));
  // serpiente sin media vuelta y cruce sin repetir
  const s = { dir: [1, 0], proxima: null };
  girarSerpiente(s, [-1, 0]);
  prueba("serpiente no da media vuelta", s.proxima === null);
  girarSerpiente(s, [0, -1]);
  prueba("serpiente gira", s.proxima && s.proxima[1] === -1);
  const j = { fila: 10 };
  teclaPaso({ code: "ArrowUp", repeat: false }, j, 16);
  teclaPaso({ code: "ArrowUp", repeat: true }, j, 16);
  prueba("un paso por pulsación", j.fila === 9);
})();
