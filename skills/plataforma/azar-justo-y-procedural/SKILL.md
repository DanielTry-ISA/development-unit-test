---
name: azar-justo-y-procedural
description: Azar controlado y generación procedural - generador con semilla reproducible, barajado Fisher-Yates, bolsa barajada contra rachas injustas, elección ponderada, timers de piedad y niveles generados con solución garantizada. Úsala cuando el juego genere enemigos, piezas, premios o niveles al azar.
metadata:
  capa: plataforma
  estado: activa
  version: "2"
  roles: "developer, planner, tester"
  generos: "arcade, caida-de-piezas, roguelike, runner, puzzle, cartas, survivors, tower-defense"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "azar, procedural, semilla, prng, shuffle-bag, generacion-de-niveles, justicia"
  huella: 'mulberry32|crearBolsa|\bbarajar\b|fisher|\bsemilla\b'
---

# Azar justo y generación procedural

`Math.random()` puro produce rachas que el jugador siente como trampa (cinco enemigos seguidos en el
mismo carril, la pieza que necesita no sale en 20 turnos) y no se puede reproducir un bug.

## Generador con semilla (mulberry32)
```js
function mulberry32(semilla) {
  return function () {
    semilla |= 0;
    semilla = (semilla + 0x6D2B79F5) | 0;
    let t = Math.imul(semilla ^ (semilla >>> 15), 1 | semilla);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const semilla = Date.now() % 1e9;
const azar = mulberry32(semilla);           // úsalo en todo el juego en lugar de Math.random()
const entero = (min, max) => min + Math.floor(azar() * (max - min + 1));
```
Muestra la semilla en la pantalla de fin (pequeña): con ella se reproduce cualquier partida y sirve
para "desafío del día" (semilla = fecha).

## Barajar bien (Fisher-Yates)
```js
function barajar(arr) {
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(azar() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}
```
`arr.sort(() => Math.random() - 0.5)` **no** baraja de forma uniforme.

## Bolsa barajada (contra rachas)
Mete todas las opciones en una bolsa, barájala y saca de a una; cuando se vacía, vuelve a llenarla.
Es la técnica de los juegos modernos de piezas que caen: cada pieza aparece una vez cada 7.

```js
function crearBolsa(opciones) {
  let bolsa = [];
  return () => {
    if (bolsa.length === 0) bolsa = barajar([...opciones]);
    return bolsa.pop();
  };
}
const siguienteCarril = crearBolsa([0, 1, 2, 3, 0, 1, 2, 3]);   // repetir valores = más peso
```

## Elección ponderada
```js
function ponderado(items) {               // items: [{ valor, peso }]
  const total = items.reduce((s, it) => s + it.peso, 0);
  let r = azar() * total;
  for (const it of items) { if ((r -= it.peso) < 0) return it.valor; }
  return items[items.length - 1].valor;
}
```

## Timer de piedad
Cada vez que el premio no sale, sube su probabilidad; cuando sale, vuelve a la base.

## Generación de niveles con garantías
- **Primero la solución, después el adorno**: genera el camino que el jugador debe poder recorrer y
  luego llena el resto con obstáculos que no lo bloqueen.
- **Verifica**: después de generar, comprueba con una búsqueda en anchura (BFS) que la salida es
  alcanzable; si no, regenera con otra semilla.
- **Salas diseñadas y ensambladas al azar**: muchos roguelikes y plataformas combinan piezas hechas a
  mano en un orden aleatorio. Calidad de diseño humano con variedad de lo procedural.
- En runners, la separación mínima entre obstáculos depende de la velocidad actual
  (`distanciaMin = velocidad * tiempoDeReaccion`).

## Errores comunes
- Mezclar `Math.random()` con el generador con semilla: se pierde la reproducibilidad.
- Generar algo encima del jugador o en un lugar inalcanzable.
- Distribuciones uniformes donde el diseño pedía "casi siempre fácil, a veces difícil".

## Cómo se verifica
- Lo que se genera al azar tiene que cumplir los rangos del spec en cada partida. Los criterios lo miran
  al empezar: `#carriles entre 3 y 6`, `#filas_canal entre 2 y 4`, `#plataformas = 3`.
- Expón la semilla en `render_game_to_text` (campo `semilla`): con ella el tester puede repetir la partida.
- Si el nivel se genera, verificalo con BFS antes de usarlo (ver laberintos-y-cuadricula): un nivel
  imposible no tiene que llegar al jugador.
