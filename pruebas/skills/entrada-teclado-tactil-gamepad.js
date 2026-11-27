const PASO = 1 / 60;
let acumulado = 0, pasosLogica = 0;
function actualizar() { pasosLogica++; }
// @pruebas
(() => {
  const tecla = (tipo, code, repeat = false) => window.dispatchEvent(new KeyboardEvent(tipo, { code, repeat }));
  tecla("keydown", "Space");
  prueba("sostenida", sostenida("saltar"));
  prueba("consumir una sola vez", consumir("saltar") === true && consumir("saltar") === false);
  tecla("keydown", "Space", true);
  prueba("ignora la autorepetición", consumir("saltar") === false);
  tecla("keyup", "Space");
  tecla("keydown", "KeyW");
  avanzar(0.001);
  prueba("sin pasos de lógica no se borra", recien.has("KeyW"));
  avanzar(0.02);
  prueba("con un paso, sí", !recien.has("KeyW") && pasosLogica === 1);
  window.dispatchEvent(new Event("blur"));
  prueba("blur suelta todo", !sostenida("arriba"));
  tecla("keydown", "ArrowRight"); tecla("keydown", "ArrowDown");
  const [dx, dy] = direccion8();
  prueba("diagonal normalizada", Math.abs(Math.hypot(dx, dy) - 1) < 1e-9 && dx > 0 && dy > 0);
  tecla("keyup", "ArrowRight"); tecla("keyup", "ArrowDown");
  prueba("quieto es 0", direccion8().join() === "0,0");
  const j = { bufferSalto: 0 };
  let saltos = 0, enPiso = false;
  tecla("keydown", "Space");
  bufferDeSalto(j, 0.05, () => enPiso, () => saltos++);
  enPiso = true;
  bufferDeSalto(j, 0.05, () => enPiso, () => saltos++);
  prueba("buffer: salta al tocar el piso", saltos === 1);
  prueba("sin gamepad no se mueve", leerGamepad().x === 0);
})();
