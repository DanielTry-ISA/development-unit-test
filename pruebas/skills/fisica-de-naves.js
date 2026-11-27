function semilla(n) { let a = n >>> 0; return () => { a = (a * 1664525 + 1013904223) >>> 0; return a / 4294967296; }; }
// @pruebas
(() => {
  const c = { giro: 3, empuje: 300, roce: 0.01, vmax: 400 };
  const n = { x: 400, y: 300, vx: 0, vy: 0, ang: 0 };
  for (let i = 0; i < 600; i++) { pilotar(n, 1 / 60, { girar: 0, empujar: true }, c); envolver(n, 800, 600); }
  prueba("tope de velocidad", Math.hypot(n.vx, n.vy) <= 400 + 1e-9);
  prueba("empuja hacia arriba con ángulo 0", n.vy < 0 && Math.abs(n.vx) < 1e-9);
  prueba("dentro del canvas", n.x >= 0 && n.x < 800 && n.y >= 0 && n.y < 600);
  // roce igual a 60 y a 144 Hz
  const a = { x: 0, y: 0, vx: 200, vy: 0, ang: 0 }, b = { x: 0, y: 0, vx: 200, vy: 0, ang: 0 };
  for (let i = 0; i < 60; i++) pilotar(a, 1 / 60, { girar: 0, empujar: false }, c);
  for (let i = 0; i < 144; i++) pilotar(b, 1 / 144, { girar: 0, empujar: false }, c);
  prueba("el roce no depende de los FPS", Math.abs(a.vx - b.vx) < 0.01);
  const o = { x: -10, y: 610 }; envolver(o, 800, 600);
  prueba("envuelve bordes negativos", o.x === 790 && o.y === 10);
  prueba("choque de círculos", tocan({ x: 0, y: 0, r: 10 }, { x: 15, y: 0, r: 6 }) && !tocan({ x: 0, y: 0, r: 10 }, { x: 17, y: 0, r: 6 }));
  // partir
  const rand = semilla(9);
  let rocas = [{ tam: 3, r: 46, x: 100, y: 100, vx: 20, vy: 0 }];
  const grande = rocas.shift(); rocas.push(...partir(grande, rand));
  const mediana = rocas.shift(); rocas.push(...partir(mediana, rand));
  const cuenta = contarRocas(rocas);
  prueba("grande → 2 medianas, mediana → 3 pequeñas", cuenta.grandes === 0 && cuenta.medianas === 1 && cuenta.pequenas === 3);
  prueba("los pedazos se separan", rocas.every((r) => Math.hypot(r.vx, r.vy) > 0));
  const d = { x: 1, y: 1 }; reaparecer(d, 800, 600, 2);
  prueba("reaparece en el centro invulnerable", d.x === 400 && d.y === 300 && d.invulnerable === 2);
  // aterrizaje
  const lim = { vVertical: 40, vHorizontal: 20, grados: 10 };
  const plat = { x: 100, ancho: 80 };
  prueba("suave sobre la plataforma", juzgarAterrizaje({ x: 140, mediaBase: 12, vx: 0, vy: 10, ang: 0 }, plat, lim) === "bien");
  prueba("brusco es choque", juzgarAterrizaje({ x: 140, mediaBase: 12, vx: 0, vy: 80, ang: 0 }, plat, lim) === "choque");
  prueba("una pata afuera es choque", juzgarAterrizaje({ x: 105, mediaBase: 12, vx: 0, vy: 5, ang: 0 }, plat, lim) === "choque");
  prueba("362° cuenta como 2°", juzgarAterrizaje({ x: 140, mediaBase: 12, vx: 0, vy: 5, ang: (362 * Math.PI) / 180 }, plat, lim) === "bien");
  const s = { x: 0, y: 0, vx: 0, vy: 0, ang: 0, combustible: 10 };
  const k = { gravedad: 40, empuje: 100, gasto: 10 };
  caer(s, 1, false, k);
  prueba("sin motor no gasta", s.combustible === 10 && s.vy === 40);
  caer(s, 0.5, true, k); caer(s, 0.6, true, k); caer(s, 1, true, k);
  prueba("no gasta más de lo que hay", s.combustible === 0);
})();
