// Preparación: un mapa y la función que la skill deja «a cargo del juego».
const mapa = [[1, 1, 1, 1], [1, 0, 0, 1], [1, 1, 1, 1]];
let generados = 0;
function nuevosRecogibles() { generados++; return [{ col: 2, fila: 1 }]; }
// @pruebas
(() => {
  S.recogibles = [{ col: 2, fila: 1 }];
  S.enemigos = [{ col: 2, fila: 1, aturdido: 0 }, { col: 0, fila: 0, aturdido: 1 }];
  const antes = JSON.stringify(S);
  const t1 = window.render_game_to_text(), t2 = window.render_game_to_text();
  prueba("no cambia el estado", JSON.stringify(S) === antes && t1 === t2);
  const e = JSON.parse(t1);
  prueba("es JSON con los campos", e.escena === "inicio" && e.vidas === 3 && Array.isArray(e.enemigos));
  prueba("booleanos y campos calculados", e.invulnerable === false && e.jugador_en_pared === 0 && e.enemigos_en_pared === 1);
  prueba("configuración desde las constantes", e.vel_jugador === CONFIG.velJugador);
  empezar();
  prueba("empieza en un paso", JSON.parse(window.render_game_to_text()).escena === "juego");
  // completar_nivel: el nivel sube por la lógica normal
  window.__pruebas.completar_nivel();
  prueba("la función de prueba no sube el nivel sola", S.nivel === 1);
  window.advanceTime(100);
  prueba("el nivel sube con la lógica", S.nivel === 2 && generados === 1);
  // perder_vida e invulnerabilidad
  window.__pruebas.perder_vida();
  window.__pruebas.perder_vida();
  prueba("invulnerable tras un daño", S.vidas === 2 && JSON.parse(window.render_game_to_text()).invulnerable === true);
  window.advanceTime(2100);
  prueba("la invulnerabilidad se acaba", S.invulnerable === 0);
  window.__pruebas.inmortal();
  window.__pruebas.perder_vida();
  prueba("inmortal no pierde vidas", S.vidas === 2);
})();
