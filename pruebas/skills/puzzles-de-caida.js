function semilla(n) { let a = n >>> 0; return () => { a = (a * 1664525 + 1013904223) >>> 0; return a / 4294967296; }; }
const vacio = (f, c) => Array.from({ length: f }, () => Array(c).fill(null));
const esL = (cs) => { const xs = cs.map((c) => c[0]), ys = cs.map((c) => c[1]); return cs.length === 3 && new Set(cs.map(String)).size === 3 && Math.max(...xs) - Math.min(...xs) === 1 && Math.max(...ys) - Math.min(...ys) === 1; };
// @pruebas
(() => {
  const rand = semilla(5);
  const pozo = vacio(12, 7);
  const p = nuevaPieza(rand, ["r", "a", "v", "m", "p"], 7);
  prueba("la pieza es una L", esL(celdasAbsolutas(p)));
  const original = JSON.stringify(p.celdas);
  let siempreL = true;
  for (let i = 0; i < 4; i++) { p.fila = 3; girar(pozo, p); if (!esL(celdasAbsolutas(p))) siempreL = false; }
  prueba("sigue siendo L al girar", siempreL);
  prueba("4 giros vuelven al inicio", JSON.stringify(p.celdas) === original);
  // empuje contra la pared
  const q = nuevaPieza(rand, ["r"], 7);
  q.celdas = [[0, 0], [0, 1], [1, 1]]; q.col = 5; q.fila = 3; // pegada a la pared derecha
  prueba("gira contra la pared empujando", girar(pozo, q) && cabe(pozo, q));
  // bajar hasta fijar
  const r = nuevaPieza(rand, ["r"], 7);
  let fijada = false, pasos = 0;
  while (!fijada && pasos < 50) { fijada = bajar(pozo, r); pasos++; }
  prueba("se fija en el fondo", fijada && pozo[11].some((v) => v !== null));
  // cadena: borrar la fila de rojos hace caer dos azules sobre otro y forman una línea vertical
  const z = vacio(6, 3);
  z[5] = ["a", "b", "c"];
  z[4] = ["r", "r", "r"];
  z[3] = ["a", null, null];
  z[2] = ["a", null, null];
  const res = resolver(z, 8);
  prueba("cadena de 2 pasos", res.paso === 2);
  prueba("puntos con multiplicador", res.puntos === 3 * 8 * 1 + 3 * 8 * 2);
  prueba("sin diagonales", buscarLineas([["r", null, null], [null, "r", null], [null, null, "r"]]).size === 0);
  prueba("vertical cuenta", buscarLineas([["v"], ["v"], ["v"]]).size === 3);
  prueba("caída con mínimo", caidaS(0.9, 1, 10, 0.12) === 0.9 && caidaS(0.9, 50, 10, 0.12) === 0.12);
  prueba("nivel por borrados", nivelPor(0, 25) === 1 && nivelPor(24, 25) === 1 && nivelPor(25, 25) === 2);
})();
