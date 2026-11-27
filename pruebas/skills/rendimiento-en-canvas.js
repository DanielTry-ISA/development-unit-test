const balas = [];
let actualizaciones = 0, dibujos = 0;
function actualizar() { actualizaciones++; }
function dibujar() { dibujos++; }
// @pruebas
(() => {
  disparar(1, 2, 3, 4);
  prueba("disparar usa el pool", balas.length === 1 && balas[0].viva && balas[0].x === 1);
  const b = balas.pop(); poolBalas.soltar(b);
  prueba("el pool reutiliza", poolBalas.tomar() === b);
  const arr = [1, 2, 3, 4]; quitar(arr, 1);
  prueba("quitar en O(1)", arr.length === 3 && arr.includes(4) && !arr.includes(2));
  const t = medirFrame(1 / 60);
  prueba("medir devuelve ms", t.logica >= 0 && t.dibujo >= 0 && actualizaciones === 1 && dibujos === 1);
})();
