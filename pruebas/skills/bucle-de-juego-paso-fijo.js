// Preparación: lo que el bucle deja «a cargo del juego» y un registro de cada window.advanceTime que se asigna
// (la skill trae dos: la completa y la mínima).
const recien = new Set();
let pasosLogica = 0, ultimoDt = 0, alfaDibujado = null;
function actualizar(dt) { pasosLogica++; ultimoDt = dt; }
function dibujar(alfa) { alfaDibujado = alfa; }
const dibujos = [];
const ctx = { fillRect: (x, y) => dibujos.push([x, y]) };
const versiones = [];
Object.defineProperty(window, "advanceTime", {
  configurable: true, get: () => versiones[versiones.length - 1], set: (f) => versiones.push(f),
});
// @pruebas
(() => {
  // Lo mismo a 60 Hz que a 144 Hz.
  acumulado = 0; pasosLogica = 0;
  for (let i = 0; i < 600; i++) avanzar(1 / 60);
  const p60 = pasosLogica;
  acumulado = 0; pasosLogica = 0;
  for (let i = 0; i < 1440; i++) avanzar(1 / 144);
  const p144 = pasosLogica;
  prueba("10 s a 60 Hz y a 144 Hz dan ~600 pasos", Math.abs(p60 - 600) <= 1 && Math.abs(p144 - 600) <= 1);
  prueba("cada paso recibe PASO", ultimoDt === PASO);
  // Un frame lento no pasa de DT_MAX.
  acumulado = 0; pasosLogica = 0;
  anterior = performance.now() - 5000;
  frame(performance.now());
  prueba("un frame lento no pasa de DT_MAX", pasosLogica <= Math.round(DT_MAX / PASO));
  prueba("dibuja con la fracción para interpolar", alfaDibujado >= 0 && alfaDibujado < 1);
  // Pulsaciones: no se borran en un frame sin pasos.
  acumulado = 0;
  recien.add("Space");
  avanzar(0.005);
  prueba("sin pasos no borra las teclas recién presionadas", recien.has("Space"));
  avanzar(PASO);
  prueba("con un paso sí las borra", !recien.has("Space"));
  // Las dos versiones de advanceTime: 1.000 ms son 60 pasos, sin el tope DT_MAX.
  prueba("la skill asigna dos advanceTime", versiones.length === 2);
  acumulado = 0; pasosLogica = 0;
  versiones[0](1000);
  prueba("advanceTime completo: 1.000 ms ≈ 60 pasos", Math.abs(pasosLogica - 60) <= 1);
  pasosLogica = 0;
  versiones[0](5000);
  prueba("advanceTime completo no tiene tope", Math.abs(pasosLogica - 300) <= 1);
  pasosLogica = 0;
  recien.add("Enter");
  versiones[1](1000);
  prueba("advanceTime mínimo: 1.000 ms = 60 pasos y borra las teclas", pasosLogica === 60 && !recien.has("Enter"));
  // Interpolación y delta con tope.
  const e = { x: 0, y: 10, vx: 60, vy: 0, ancho: 4, alto: 4 };
  actualizarEntidad(e, 1);
  dibujarEntidad(e, 0.5);
  const [x, y] = dibujos[dibujos.length - 1];
  prueba("la interpolación dibuja en el punto medio", x === 30 && y === 10 && e.xPrev === 0 && e.x === 60);
  prueba("delta con tope", deltaConTope(1000, 0) === 0.05 && Math.abs(deltaConTope(16, 0) - 0.016) < 1e-9);
})();
