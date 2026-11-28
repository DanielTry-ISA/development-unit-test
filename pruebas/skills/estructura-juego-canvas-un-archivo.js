// Sin preparación: la skill trae la página completa y estas comprobaciones van al final del <body>.
// @pruebas
(() => {
  const tecla = (code, tipo = "keydown") => window.dispatchEvent(new KeyboardEvent(tipo, { code, cancelable: true }));
  const leer = () => JSON.parse(window.render_game_to_text());
  prueba("empieza en inicio", leer().escena === "inicio");
  prueba("el canvas se escala", canvas.width > 0 && canvas.style.width.endsWith("px"));
  // Enter empieza en el primer paso de lógica.
  tecla("Enter");
  window.advanceTime(20);
  const e = leer();
  prueba("Enter empieza la partida", e.escena === "juego" && e.vidas === CONFIG.vidas && e.puntos === 0);
  // 1.000 ms de advanceTime son 1 s de juego, sin el tope DT_MAX; 60 s también.
  const t0 = estado.tiempo;
  window.advanceTime(1000);
  prueba("1.000 ms son 1 s de juego", Math.abs(estado.tiempo - t0 - 1) < 0.02);
  window.advanceTime(60000);
  prueba("advanceTime no tiene tope", Math.abs(estado.tiempo - t0 - 61) < 0.05);
  // En el bucle real, un frame lento no avanza más de DT_MAX.
  const t1 = estado.tiempo;
  anterior = performance.now() - 5000;
  frame(performance.now());
  prueba("el bucle respeta DT_MAX", estado.tiempo - t1 <= DT_MAX + 0.02);
  // render_game_to_text no cambia nada y queda corto aun con muchas entidades.
  for (let i = 0; i < 30; i++) estado.enemigos.push({ x: i * 10.4, y: i * 3.7 });
  const antes = JSON.stringify(estado);
  const txt1 = window.render_game_to_text(), txt2 = window.render_game_to_text();
  prueba("el estado en texto no cambia el estado", txt1 === txt2 && JSON.stringify(estado) === antes);
  prueba("el estado en texto es corto", txt1.length < 1000 && leer().enemigos.length === 8 && leer().total_enemigos === 30);
  // Una pulsación entre dos pasos de lógica no se pierde.
  estado.puntos = 50;
  estado.escena = "fin";
  acumulado = 0;
  tecla("Enter");
  window.advanceTime(1);
  prueba("sin paso de lógica no consume la tecla", estado.escena === "fin" && recien.has("Enter"));
  window.advanceTime(20);
  // Reinicio total.
  const r = leer();
  prueba("Enter en fin reinicia todo", r.escena === "juego" && r.puntos === 0 && r.vidas === CONFIG.vidas && r.total_enemigos === 0);
  // Teclas: Espacio no desplaza la página y perder el foco suelta las teclas.
  prueba("Espacio no desplaza la página", tecla("Space") === false);
  tecla("ArrowLeft");
  window.dispatchEvent(new Event("blur"));
  prueba("perder el foco suelta las teclas", abajo.size === 0);
  prueba("__juego da el estado y la configuración", window.__juego.estado() === estado && window.__juego.config === CONFIG);
})();
