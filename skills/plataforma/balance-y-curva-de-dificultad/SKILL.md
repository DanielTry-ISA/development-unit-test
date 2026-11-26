---
name: balance-y-curva-de-dificultad
description: Diseñar y calibrar la dificultad - curvas con tope, ritmo de tensión y alivio, aparición justa, rubber banding, timers de piedad y ayudas ocultas que usan juegos comerciales. Úsala al fijar los números del spec o cuando el reviewer diga que el juego es muy fácil, muy difícil o injusto.
metadata:
  capa: plataforma
  estado: borrador
  version: "1"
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
const velocidad = Math.min(VEL_MAX, VEL_BASE + t * SUBIDA_POR_S);
// por escalones: cada nivel se siente distinto
const nivel = Math.floor(t / 15);
// con rendimiento decreciente: sube rápido y luego se aplana
const intervalo = INTERVALO_MIN + (INTERVALO_BASE - INTERVALO_MIN) * Math.exp(-t / 40);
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
