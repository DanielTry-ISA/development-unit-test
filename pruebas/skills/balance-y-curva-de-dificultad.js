// @pruebas
(() => {
  prueba("lineal con tope", velocidadEn(0, 100, 5, 300) === 100 && velocidadEn(1000, 100, 5, 300) === 300);
  prueba("por escalones", nivelEn(0, 15) === 1 && nivelEn(14.9, 15) === 1 && nivelEn(15, 15) === 2);
  prueba("decreciente hacia el mínimo", intervaloEn(0, 3, 0.5) === 3 && intervaloEn(400, 3, 0.5) < 0.51 && intervaloEn(400, 3, 0.5) >= 0.5);
  prueba("por nivel con mínimo", porNivel(0.9, 1, 10, 0.12) === 0.9 && Math.abs(porNivel(0.9, 2, 10, 0.12) - 0.81) < 1e-9
    && porNivel(0.9, 99, 10, 0.12) === 0.12);
})();
