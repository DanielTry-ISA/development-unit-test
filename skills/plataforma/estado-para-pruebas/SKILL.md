---
name: estado-para-pruebas
description: Ganchos de prueba para juegos de Canvas en un solo archivo - window.render_game_to_text que devuelve un JSON con los campos del spec sin cambiar nada, campos calculados (en_pared, invulnerable), listas como listas, window.advanceTime con la misma lógica del bucle y window.__pruebas con funciones que fuerzan situaciones (completar_nivel, inmortal, perder_vida). Úsala cada vez que el spec pide el estado para las pruebas.
metadata:
  capa: plataforma
  estado: activa
  version: "1"
  roles: "developer, tester"
  generos: "todos"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "pruebas, render_game_to_text, advanceTime, estado, criterios"
  huella: 'window\.__pruebas\s*='
---

# Estado para las pruebas

El tester juega con teclas al azar y lee el estado; los criterios de la plantilla comparan campos de
ese estado. Si un campo falta, tiene otro nombre o es texto en vez de número, el criterio no se puede
medir o falla. Los nombres los da el spec, en «Estado para las pruebas»: úsalos tal cual.

## Un objeto de estado y un resumen que no lo cambia

```js
const S = { escena: "inicio", puntos: 0, vidas: 3, nivel: 1, jugador: { col: 1, fila: 1 }, enemigos: [], recogibles: [], invulnerable: 0 };
const CONFIG = { velJugador: 6, velEnemigos: 4.5 };      // las mismas constantes que usa la lógica
const r2 = (n) => Math.round(n * 100) / 100;              // 2 decimales: el JSON queda corto
function esPared(col, fila) { return !!(mapa[fila] && mapa[fila][col] === 1); }

window.render_game_to_text = () => JSON.stringify({
  escena: S.escena,                                       // exactamente "inicio", "juego" o "fin"
  puntos: S.puntos, vidas: S.vidas, nivel: S.nivel,
  jugador: { col: S.jugador.col, fila: S.jugador.fila },
  enemigos: S.enemigos.map((e) => ({ col: e.col, fila: e.fila, aturdido: e.aturdido > 0 })), // lista
  recogibles_restantes: S.recogibles.length,
  vel_jugador: CONFIG.velJugador, vel_enemigos: r2(CONFIG.velEnemigos),
  invulnerable: S.invulnerable > 0,                       // booleano, no 0/1 ni texto
  jugador_en_pared: esPared(S.jugador.col, S.jugador.fila) ? 1 : 0,          // calculado, no guardado
  enemigos_en_pared: S.enemigos.filter((e) => esPared(e.col, e.fila)).length,
});
```

## advanceTime con la misma lógica

```js
function actualizar(dt) {
  if (S.escena !== "juego") return;
  S.invulnerable = Math.max(0, S.invulnerable - dt);
  if (S.recogibles.length === 0) { S.nivel += 1; S.recogibles = nuevosRecogibles(); }
  // … movimiento, choques y puntaje, todo con dt …
}
window.advanceTime = (ms) => {
  const pasos = Math.round(ms / (1000 / 60));
  for (let i = 0; i < pasos; i++) actualizar(1 / 60);     // los mismos pasos que el bucle
};
// Enter o clic empiezan la partida en el mismo instante: «a los 0 ms» ya es escena "juego".
function empezar() { if (S.escena !== "juego") { S.escena = "juego"; S.vidas = 3; S.puntos = 0; S.nivel = 1; } }
```

## Funciones de prueba: forzar la situación, no el resultado

`window.__pruebas` cambia el estado como lo haría el juego y deja que **la lógica normal** decida el
resultado. Así el criterio mide la regla de verdad.

```js
const PRUEBAS = { inmortal: false };
function danar() {
  if (PRUEBAS.inmortal || S.invulnerable > 0) return;
  S.vidas -= 1;
  S.invulnerable = 2;
  if (S.vidas <= 0) S.escena = "fin";
}
window.__pruebas = {
  inmortal() { PRUEBAS.inmortal = true; },                // para medir lo que pasa con el tiempo
  perder_vida() { danar(); },                             // la misma función que un choque
  completar_nivel() { S.recogibles = []; },               // el nivel sube en actualizar(), no aquí
};
```

## Errores comunes
- Que `render_game_to_text` cambie algo (avanzar el azar, borrar un evento, sumar tiempo): la prueba
  mide otro juego.
- Contar con un número lo que el spec pide como lista, o al revés. Lo que es una lista va como lista.
- `vidas: "3"` o `escena: "Jugando"`: los criterios comparan números y textos exactos.
- Escribir a mano el valor de la configuración (`vel_jugador: 6`) en vez de leer la constante: si la
  dificultad cambia el número, el estado miente.
- Funciones de prueba que ponen el resultado (`completar_nivel() { S.nivel++ }`): el criterio pasa aunque
  la regla esté rota.
- `advanceTime` con su propia lógica o con `Date.now()`: lo que se prueba no es lo que se juega.
- Una pantalla de inicio que necesita dos teclas: el tester pulsa Enter, y a veces Espacio.

## Cómo se verifica
Esta skill es la base de los criterios de todas las plantillas de «Crea un clásico»:
- el navegador lee `render_game_to_text()` al empezar, cada 5 s y en los momentos que pide cada criterio,
  y compara campos (`vidas = 3`, `#enemigos = 36`, `jugador_en_pared = 0` en todas las fotos);
- para lo que pasa a mitad de partida, empieza otra partida, llama a `window.__pruebas.<función>()`,
  avanza con `advanceTime` y compara contra el valor de antes (`nivel = antes + 1`);
- si falta una función que el spec pide, el criterio falla: «el juego no expone window.__pruebas.X()».
