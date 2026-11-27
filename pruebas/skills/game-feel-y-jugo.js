const ctx = document.getElementById("c").getContext("2d");
const CONFIG = { ancho: 480, alto: 360 };
// @pruebas
(() => {
  agregarTrauma(0.7); agregarTrauma(0.7);
  prueba("el trauma tiene tope 1", camara.trauma === 1);
  aplicarSacudida(0.2); ctx.restore();
  prueba("el trauma baja con dt", Math.abs(camara.trauma - 0.7) < 1e-9);
  const est = { hitStop: 0.06 };
  let avances = 0;
  for (let i = 0; i < 3; i++) conHitStop(est, 1 / 60, () => avances++);
  prueba("hit stop congela el mundo", avances === 0);
  for (let i = 0; i < 3; i++) conHitStop(est, 1 / 60, () => avances++);
  prueba("y se termina con dt", est.hitStop === 0 && avances >= 2);
  const a = { x: 0, y: 0 }, b = { x: 0, y: 0 };
  for (let i = 0; i < 60; i++) seguirCamara(a, { x: 100, y: 50 }, 1 / 60);
  for (let i = 0; i < 144; i++) seguirCamara(b, { x: 100, y: 50 }, 1 / 144);
  prueba("la cámara no depende de los FPS", Math.abs(a.x - b.x) < 1e-6 && a.x > 99);
  prueba("easing termina en 1", easeOutQuad(1) === 1 && Math.abs(easeOutBack(1) - 1) < 1e-9 && Math.abs(easeOutBack(0)) < 1e-9);
})();
