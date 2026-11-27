function semilla(n) { let a = n >>> 0; return () => { a = (a * 1664525 + 1013904223) >>> 0; return a / 4294967296; }; }
// @pruebas
(() => {
  const m = { offset: 0, vel: 220, distancia: 0, siguiente: 400 };
  for (let i = 0; i < 60 * 10; i++) avanzarMundo(m, 1 / 60);
  prueba("220 px/s durante 10 s son 220 m", Math.abs(m.distancia - 220) < 0.01);
  prueba("puntos de control", proximoControl(0, 400) === 400 && proximoControl(399, 400) === 400 && proximoControl(400, 400) === 800);
  prueba("vuelve al último control", ultimoControl(650, 400) === 400 && ultimoControl(100, 400) === 0);
  // obstáculos por distancia: lo mismo con dt chico o grande
  const rand1 = semilla(4), rand2 = semilla(4);
  const a = { offset: 0, vel: 300, siguiente: 400 }, b = { offset: 0, vel: 300, siguiente: 400 };
  const oa = [], ob = [];
  for (let i = 0; i < 600; i++) { avanzarMundo(a, 1 / 60); generarAdelante(a, oa, rand1, 800); }
  for (let i = 0; i < 40; i++) { avanzarMundo(b, 0.25); generarAdelante(b, ob, rand2, 800); }
  prueba("aparecen igual con cualquier dt", JSON.stringify(oa.map((o) => Math.round(o.x))) === JSON.stringify(ob.map((o) => Math.round(o.x))));
  prueba("los que salieron se borran", oa.every((o) => enPantalla(o, a) >= -80));
  prueba("siempre hay obstáculos adelante", oa.some((o) => enPantalla(o, a) > 800));
  // paralaje sin costuras
  let bien = true;
  for (let off = -1000; off <= 5000; off += 37) { const x = inicioCapa(off, 0.3, 256); if (x > 0 || x <= -256) bien = false; }
  prueba("la capa siempre cubre el borde izquierdo", bien);
  let dibujadas = 0;
  dibujarCapa(null, { factor: 0.5, ancho: 200, dibujar: () => dibujadas++ }, 1234, 800, 450);
  prueba("dibuja las porciones necesarias", dibujadas >= 4 && dibujadas <= 5);
  let vbien = true;
  for (let off = -500; off <= 3000; off += 41) { const y = inicioVertical(off, 1, 300); if (y > 0 || y <= -300) vbien = false; }
  prueba("fondo vertical sin costuras", vbien);
  prueba("carretera angosta", carrilesEn(100) === 4 && carrilesEn(2100) === 3 && carrilesEn(2600) === 4 && carrilesEn(4499) === 3);
})();
