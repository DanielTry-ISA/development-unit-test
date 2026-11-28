// Sin preparación: el bloque de la skill arma el sprite del gato.
// @pruebas
(() => {
  prueba("el sprite mide columnas × escala", gato.width === 8 * 4 && gato.height === 7 * 4);
  const g = gato.getContext("2d");
  const px = (col, fila) => Array.from(g.getImageData(col * 4 + 1, fila * 4 + 1, 1, 1).data);
  prueba("cada «.» queda transparente", px(0, 0)[3] === 0 && px(2, 0)[3] === 0);
  const naranja = px(1, 0);
  prueba("el 1 se pinta con su color", naranja[0] === 0xf2 && naranja[1] === 0xa5 && naranja[2] === 0x41 && naranja[3] === 255);
  const oscuro = px(2, 3);
  prueba("el 2 se pinta con su color", oscuro[0] === 0x1b && oscuro[1] === 0x1b && oscuro[2] === 0x2f);
  const grande = crearSprite(["1"], { 1: "#ffffff" }, 3);
  prueba("la escala es entera y exacta", grande.width === 3 && grande.height === 3);
})();
