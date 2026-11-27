---
name: balance-y-curva-de-dificultad
description: Diseñar y calibrar la dificultad - curvas con tope, ritmo de tensión y alivio, aparición justa, rubber banding, timers de piedad y ayudas ocultas que usan juegos comerciales. Úsala al fijar los números del spec o cuando el reviewer diga que el juego es muy fácil, muy difícil o injusto.
metadata:
  capa: plataforma
  estado: activa
  version: "2"
  roles: "planner, reviewer, developer"
  generos: "todos"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "balance, dificultad, curva, justicia, diseno, tuning"
---

# Balance y curva de dificultad

## Los primeros 30 segundos
- Los primeros 5–10 s enseñan: amenazas lentas y pocas, sin forma de perder por sorpresa.
- La primera muerte de un jugador nuevo debería llegar entre los 30 y los 90 s en un arcade.
- Reintentar debe tomar menos de 1 s (una tecla). Los equipos profesionales cuidan mucho esto:
  si reintentar es instantáneo, la muerte no frustra.

## Curvas útiles (t = segundos jugados)
```js
// lineal con tope: simple y predecible
const velocidadEn = (t, base, subidaPorS, maximo) => Math.min(maximo, base + t * subidaPorS);
// por escalones: cada nivel se siente distinto
const nivelEn = (t, segundosPorNivel) => 1 + Math.floor(t / segundosPorNivel);
// con rendimiento decreciente: sube rápido y luego se aplana
const intervaloEn = (t, base, minimo) => minimo + (base - minimo) * Math.exp(-t / 40);
// por nivel con un % y un mínimo (cada nivel baja un pct % el tiempo, sin pasar del mínimo)
const porNivel = (inicial, nivel, pct, minimo) => Math.max(minimo, inicial * Math.pow(1 - pct / 100, nivel - 1));
```
- **Siempre con tope.** Sin tope, a los 3 minutos el juego es imposible y el puntaje deja de medir habilidad.
- **Diente de sierra**: sube la tensión 20–40 s, luego unos segundos de alivio (menos enemigos o un
  premio), y de nuevo arriba con un piso más alto. Se siente mejor que una rampa recta.

## Justicia: que el jugador se culpe a sí mismo
- **Tiempo de reacción humano**: ~200–250 ms para algo simple. No exijas reaccionar más rápido;
  una amenaza nueva debe verse al menos 0,5–1 s antes de poder tocar al jugador.
- **Aviso previo (telegraphing)**: los ataques fuertes muestran una señal (parpadeo, línea, sonido) antes de golpear.
- **Nunca aparecer encima del jugador** ni a menos de una distancia mínima.
- **Siempre una salida**: al generar obstáculos, deja un hueco por el que el jugador pueda pasar a la velocidad actual.
- **Hitbox del jugador más chica que el dibujo** (60–80 %) y la de los premios más grande.

## Trucos de juegos comerciales
- **Piedad oculta**: con la última vida, el daño recibido baja un poco o la invulnerabilidad dura más.
  Muchos juegos de acción lo hacen sin decirlo; el jugador siente que "se salvó por poco".
- **Timer de piedad**: si algo bueno no sale en N intentos, su probabilidad sube hasta que sale.
- **Rubber banding** (carreras y competencia): los rivales se frenan un poco si van muy adelante y
  aceleran si quedan atrás. Hazlo sutil; si se nota, se siente como trampa.
- **Dificultad dinámica**: si el jugador muere varias veces seguidas en el mismo punto, baja levemente
  la presión sin anunciarlo. Si gana sin recibir daño, súbela.
- **Bolsa barajada** en lugar de azar puro para que no haya rachas injustas (ver `azar-justo-y-procedural`).

## Riesgo y recompensa
Dale al jugador decisiones: el premio grande está cerca del peligro, las monedas valen más si las
recoges en el aire, el combo se pierde si te detienes. Sin riesgo y recompensa, solo queda sobrevivir.

## Cómo calibrar
1. Pon todos los números en un objeto `CONFIG` al principio del archivo.
2. Cambia **un** número a la vez.
3. Si el reviewer dice "muy difícil", primero alarga el aviso previo y achica la hitbox del jugador;
   bajar la velocidad viene después, porque cambia la sensación.

## Cómo se verifica
- Las opciones de la vista «Rápido» (dificultad y ritmo) cambian los números del spec, y los criterios
  los miden: el valor al empezar (`vel_perseguidores = 4,5` a los 0 ms) y el tope en toda la partida
  (`vel_chispa <= 600`, `caida_s >= 0,12`).
- Por eso: todos los números en `CONFIG`, `render_game_to_text` los lee de ahí, y toda curva lleva su
  tope con `Math.min` o `Math.max`.
