// Preparación: un estado y el bucle que los ganchos usan.
let estado = { escena: "inicio", puntos: 0, vidas: 3, tiempo: 0 };
let segundosAvanzados = 0, dibujos = 0;
function avanzar(segundos) { segundosAvanzados += segundos; estado.tiempo += segundos; }
function dibujar() { dibujos++; }
// @pruebas
(() => {
  window.advanceTime(1000);
  prueba("advanceTime usa la misma avanzar() del bucle", segundosAvanzados === 1 && estado.tiempo === 1);
  prueba("advanceTime dibuja una vez al final", dibujos === 1);
  const antes = JSON.stringify(estado);
  const texto = window.render_game_to_text();
  const e = JSON.parse(texto);
  prueba("el estado en texto es JSON con escena, puntos y vidas", e.escena === "inicio" && e.puntos === 0 && e.vidas === 3);
  prueba("leer el estado no lo cambia", JSON.stringify(estado) === antes && window.render_game_to_text() === texto);
  prueba("__juego da el estado vivo", window.__juego.estado() === estado);
})();
