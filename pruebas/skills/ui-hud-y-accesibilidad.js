// Sin preparación: el bloque de la skill trae contraste() y puedeDestellar().
// @pruebas
(() => {
  prueba("negro y blanco dan 21:1", Math.abs(contraste("#000000", "#ffffff") - 21) < 0.01);
  prueba("un color consigo mismo da 1:1", Math.abs(contraste("#5ee6c9", "#5ee6c9") - 1) < 1e-9);
  prueba("no importa el orden", contraste("#0b0d17", "#f4f1de") === contraste("#f4f1de", "#0b0d17"));
  prueba("#767676 sobre blanco pasa 4,5:1 y #777777 no",
    contraste("#767676", "#ffffff") >= 4.5 && contraste("#777777", "#ffffff") < 4.5);
  const r = [0, 0.1, 0.2, 0.3].map(puedeDestellar);
  prueba("como mucho 3 destellos en un segundo", r.join() === "true,true,true,false");
  prueba("al pasar el segundo se puede de nuevo", puedeDestellar(1.05) === true && puedeDestellar(1.06) === false);
})();
