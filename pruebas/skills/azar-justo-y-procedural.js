// @pruebas
(() => {
  const a = mulberry32(42), b = mulberry32(42);
  let iguales = true;
  for (let i = 0; i < 100; i++) if (a() !== b()) iguales = false;
  prueba("misma semilla, misma secuencia", iguales);
  const arr = barajar([1, 2, 3, 4, 5, 6, 7, 8]);
  prueba("barajar es una permutación", arr.slice().sort().join() === "1,2,3,4,5,6,7,8");
  const bolsa = crearBolsa(["a", "b", "c", "d"]);
  const saca = Array.from({ length: 8 }, () => bolsa());
  prueba("bolsa: cada opción una vez por vuelta",
    saca.slice(0, 4).sort().join() === "a,b,c,d" && saca.slice(4).sort().join() === "a,b,c,d");
  let raro = 0;
  for (let i = 0; i < 4000; i++) if (ponderado([{ valor: "comun", peso: 9 }, { valor: "raro", peso: 1 }]) === "raro") raro++;
  prueba("ponderado respeta pesos", raro > 280 && raro < 520);
  let enRango = true;
  for (let i = 0; i < 500; i++) { const n = entero(3, 6); if (n < 3 || n > 6 || !Number.isInteger(n)) enRango = false; }
  prueba("entero en rango, con extremos", enRango);
  prueba("siguienteCarril saca un carril", [0, 1, 2, 3].includes(siguienteCarril()));
})();
