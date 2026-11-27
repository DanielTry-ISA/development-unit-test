// Lo que la skill toma de entrada-teclado-tactil-gamepad.
const teclas = new Set();
let pulsado = false;
function consumir() { const r = pulsado; pulsado = false; return r; }
function sostenida(a) { return teclas.has(a); }
// @pruebas
(() => {
  prueba("altura del salto por fórmula", Math.abs(VEL_SALTO ** 2 / (2 * GRAVEDAD) - ALTURA_SALTO) < 1e-9);
  const v = velPorAltura(100, 1400);
  prueba("velPorAltura: sube 100 px", Math.abs((v * v) / (2 * 1400) - 100) < 1e-9);
  const v2 = velPorDuracion(0.8, 1800);
  prueba("velPorDuracion: dura 0,8 s", Math.abs((2 * v2) / 1800 - 0.8) < 1e-9);
  const j = { vy: 0, enPiso: true, coyote: 0, buffer: 0 };
  pulsado = true; teclas.add("saltar");
  actualizarJugador(j, 1 / 60);
  prueba("salta desde el piso", j.vy < 0);
  const k = { vy: 0, enPiso: true, coyote: 0, buffer: 0 };
  actualizarJugador(k, 1 / 60);   // en el piso: carga el coyote
  k.enPiso = false;
  actualizarJugador(k, 0.05);     // ya salió del borde
  pulsado = true;
  actualizarJugador(k, 0.02);
  prueba("coyote: salta justo después del borde", k.vy < -VEL_SALTO * 0.9);
  const m = { vy: 0, enPiso: false, coyote: 0, buffer: 0 };
  for (let i = 0; i < 300; i++) actualizarJugador(m, 1 / 60);
  prueba("velocidad terminal", m.vy <= 900);
  const h = { vx: 0, enPiso: true };
  const c = { velMax: 200, aceleracion: 2000, frenado: 4000 };
  for (let i = 0; i < 120; i++) acelerarHorizontal(h, 1 / 60, 1, c);
  prueba("llega a la velocidad máxima sin pasarse", h.vx === 200);
  for (let i = 0; i < 120; i++) acelerarHorizontal(h, 1 / 60, 0, c);
  prueba("frena hasta 0", h.vx === 0);
})();
