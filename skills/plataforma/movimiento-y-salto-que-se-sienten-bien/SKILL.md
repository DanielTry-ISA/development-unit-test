---
name: movimiento-y-salto-que-se-sienten-bien
description: Trucos de movimiento que usan los plataformas profesionales - salto definido por altura y tiempo, gravedad mayor al caer, salto variable, coyote time, buffer de salto, flotación en el punto más alto, corrección de esquinas y aceleración con inercia. Úsala en plataformas, runners y cualquier juego con salto o movimiento con inercia.
metadata:
  capa: plataforma
  estado: borrador
  version: "1"
  roles: "developer, reviewer"
  generos: "plataformas, runner, arcade"
  motores: "canvas2d, godot"
  lenguajes: "javascript, gdscript"
  tags: "salto, plataformas, coyote-time, buffer, game-feel, movimiento, inercia"
---

# Movimiento y salto que se sienten bien

La sensación de control es lo que más separa un juego amateur de uno profesional. Casi todo se logra
con pequeñas ayudas invisibles que perdonan los errores del jugador. Referencias:
"Building a Better Jump" (Kyle Pittman, GDC 2016) y "Celeste & Forgiveness" (Maddy Thorson).

## 1. Define el salto por altura y tiempo, no por gravedad
Elegir "gravedad = 1200" a ojo lleva a saltos flotantes o rígidos. Decide cuánto sube (h, en px) y cuánto
tarda en llegar arriba (t, en s); la física sale de ahí:

```js
const ALTURA_SALTO = 96;      // px
const TIEMPO_A_CIMA = 0.38;   // s
const GRAVEDAD = 2 * ALTURA_SALTO / (TIEMPO_A_CIMA ** 2);   // px/s²
const VEL_SALTO = 2 * ALTURA_SALTO / TIEMPO_A_CIMA;          // px/s hacia arriba
```

## 2. Caer más rápido de lo que se sube
Multiplica la gravedad al bajar (1,5–2,5×). El salto se siente firme en vez de "de luna".

## 3. Salto variable
Si el jugador suelta el botón mientras sube, corta la subida: `if (!sostenida('saltar') && vy < 0) vy *= 0.5;`
o aplica la gravedad de caída desde ese momento. Toque corto = salto corto.

## 4. Coyote time
Permite saltar durante ~0,08–0,12 s después de salir del borde. El jugador cree que saltó a tiempo.

## 5. Buffer de salto
Si presiona saltar ~0,1 s antes de tocar el piso, salta al aterrizar (ver `entrada-teclado-tactil-gamepad`).

## 6. Flotación en la cima
Cerca del punto más alto (|vy| pequeña) y con el botón sostenido, reduce la gravedad a la mitad unos
instantes. Da tiempo para apuntar el aterrizaje.

## 7. Corrección de esquinas
Si al subir la cabeza choca con la esquina de un techo por pocos px (4–6), empuja al jugador de lado en
vez de cortar el salto. Lo mismo al aterrizar en el borde de una plataforma.

## Todo junto

```js
function actualizarJugador(j, dt) {
  j.coyote = j.enPiso ? 0.1 : Math.max(0, j.coyote - dt);
  if (consumir('saltar')) j.buffer = 0.1;
  j.buffer = Math.max(0, j.buffer - dt);

  if (j.buffer > 0 && j.coyote > 0) {           // salto con perdón por ambos lados
    j.vy = -VEL_SALTO; j.buffer = 0; j.coyote = 0;
  }
  const subiendo = j.vy < 0;
  const enCima = Math.abs(j.vy) < 60 && sostenida('saltar');
  let g = GRAVEDAD * (subiendo ? 1 : 2);
  if (subiendo && !sostenida('saltar')) g *= 2.5;  // salto variable
  if (enCima) g *= 0.5;                            // flotación en la cima
  j.vy = Math.min(j.vy + g * dt, 900);            // velocidad terminal
}
```

## Movimiento horizontal con inercia
- Aceleración y frenado distintos: arrancar en ~0,1 s, frenar en ~0,05 s. Frenado lento = "patinar sobre hielo".
- Menos control en el aire que en el piso (50–80 %).
- Al cambiar de dirección, frena más fuerte (giro con impulso): se siente responsivo.

```js
const objetivo = direccion * VEL_MAX;
const tasa = (direccion === 0 ? FRENADO : ACELERACION) * (j.enPiso ? 1 : 0.65);
j.vx += Math.max(-tasa * dt, Math.min(tasa * dt, objetivo - j.vx));   // acercarse sin pasarse
```

## Errores comunes
- Saltar con `vy = -10` por frame: depende de los FPS (usa px/s y `dt`).
- Detectar "en el piso" con `y >= suelo` y sin resetear `vy`: el jugador tiembla o atraviesa el piso.
- Permitir saltos infinitos en el aire por no limpiar `enPiso` cada paso.
