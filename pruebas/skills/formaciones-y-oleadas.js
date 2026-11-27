function semilla(n) { let a = n >>> 0; return () => { a = (a * 1664525 + 1013904223) >>> 0; return a / 4294967296; }; }
// @pruebas
(() => {
  const F = crearFormacion(4, 9, 48, 36, 100, 60);
  prueba("36 miembros", F.miembros.length === 36);
  // avanzar hasta tocar el borde derecho: baja una vez y cambia de sentido
  let bajadas = 0, y = F.y;
  for (let i = 0; i < 600; i++) {
    moverFormacion(F, 1 / 60, 640, 40, 16);
    if (F.y !== y) { bajadas++; prueba("baja exactamente 16 px", F.y - y === 16); y = F.y; }
  }
  prueba("baja al tocar un borde", bajadas >= 1);
  prueba("nunca sale del canvas", F.x + 8 * 48 + F.ancho <= 640.0001 && F.x >= -0.0001);
  // cuando quedan pocos, va más rápido
  const G = crearFormacion(2, 2, 48, 36, 100, 60);
  const x0 = G.x; moverFormacion(G, 0.1, 640, 40, 16); const lento = G.x - x0;
  G.miembros[0].vivo = G.miembros[1].vivo = G.miembros[2].vivo = false;
  const x1 = G.x; moverFormacion(G, 0.1, 640, 40, 16); const rapido = G.x - x1;
  prueba("se acelera con menos vivos", rapido > lento * 2);
  // picadas: cada 8 s una
  const est = { reloj: 0, picadas: 0 };
  const H = crearFormacion(4, 9, 48, 36, 100, 60);
  for (let i = 0; i < 60 * 17; i++) relojDePicadas(est, H, 1 / 60, 8, { x: 320, y: 440 });
  prueba("2 picadas en 17 s", est.picadas === 2);
  const m = H.miembros.find((q) => q.picada);
  let fin = false;
  for (let i = 0; i < 200 && !fin; i++) fin = avanzarPicada(m, 1 / 60);
  prueba("la picada termina en el jugador", fin && Math.abs(m.x - 320) < 1e-6 && Math.abs(m.y - 440) < 1e-6);
  prueba("borde inferior", bordeInferior(F) === F.y + 3 * 36 + F.alto);
  // oleadas y jefe
  const rand = semilla(3);
  let ok = true;
  for (let k = 0; k < 50; k++) { const o = crearOleada(rand, 480); if (o.length < 5 || o.length > 8) ok = false; }
  prueba("oleadas de 5 a 8", ok);
  const [px, py] = posicionEnPatron("zigzag", 2, 1.5, 200);
  prueba("patrón da números", Number.isFinite(px) && Number.isFinite(py));
  const e = { tiempo: 0, jefe: null, jefeVisto: false };
  for (let i = 0; i < 60 * 91; i++) actualizarJefe(e, 1 / 60, 90, 60);
  prueba("jefe a los 90 s con 60 de vida", e.jefe && e.jefe.vida === 60);
  e.jefe = null;
  actualizarJefe(e, 1, 90, 60);
  prueba("el jefe no vuelve a salir", e.jefe === null);
})();
