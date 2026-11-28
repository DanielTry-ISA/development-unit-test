---
name: rendimiento-en-canvas
description: Mantener 60 FPS en Canvas 2D con muchas entidades - presupuesto por frame, pools de objetos, cero basura en el bucle, borrado O(1), grilla espacial, culling, menos cambios de estado al dibujar y medición. Úsala en shooters, bullet hell, survivors, partículas o cuando el juego se ponga lento.
metadata:
  capa: plataforma
  estado: activa
  version: "2"
  roles: "developer, tester"
  generos: "shooter, bullet-hell, survivors, arcade, tower-defense, simulacion"
  motores: "canvas2d, pixijs"
  lenguajes: "javascript"
  tags: "rendimiento, fps, pooling, garbage-collector, culling, optimizacion"
  huella: 'crearPool|\bpool\w*\b'
---

# Rendimiento en Canvas

A 60 FPS hay **16,6 ms por frame** para lógica y dibujo. Los tirones casi nunca vienen del promedio,
sino de picos: el recolector de basura, un frame con miles de colisiones o un `shadowBlur`.

## 1. Pool de objetos (balas, partículas, enemigos)
Crear y descartar objetos cada frame genera basura; el recolector pausa el juego en momentos aleatorios.

```js
function crearPool(crear, tamano) {
  const libres = Array.from({ length: tamano }, crear);
  return {
    tomar() { return libres.pop() ?? crear(); },
    soltar(obj) { libres.push(obj); },
  };
}
const poolBalas = crearPool(() => ({ x: 0, y: 0, vx: 0, vy: 0, viva: false }), 500);

function disparar(x, y, vx, vy) {
  const b = poolBalas.tomar();
  b.x = x; b.y = y; b.vx = vx; b.vy = vy; b.viva = true;
  balas.push(b);
}
```

## 2. Cero basura en el bucle
- Nada de `{...obj}`, `[...arr]`, `.map()`, `.filter()` ni funciones flecha creadas dentro del bucle caliente.
- Reutiliza vectores temporales en vez de crear `{x, y}` nuevos.
- Para miles de partículas: arreglos tipados por campo (`Float32Array` para x, y, vx, vy).

## 3. Borrar en O(1) cuando el orden no importa
```js
function quitar(arr, i) { arr[i] = arr[arr.length - 1]; arr.pop(); }
// recorre de atrás hacia adelante al quitar: for (let i = arr.length - 1; i >= 0; i--) ...
```

## 4. Colisiones
Grilla espacial en vez de todos contra todos (ver `colisiones-y-fisica-arcade`).
Solo prueba los pares que importan: balas del jugador contra enemigos, no balas contra balas.

## 5. Dibujo
- **Culling**: no dibujes lo que está fuera de la pantalla.
- Agrupa por color: cambiar `fillStyle` miles de veces cuesta; dibuja todas las balas rojas, después las azules.
- Para muchos rectángulos del mismo color: un solo `beginPath()`, muchos `rect()` y un `fill()`.
- `save()`/`restore()` solo cuando haga falta (rotaciones); son caros en miles de entidades.
- Sprites precalculados con `drawImage` (ver `arte-con-codigo`); evita `shadowBlur` y `filter` por frame.
- Nunca `getImageData` en el bucle.

## 6. Topes de seguridad
- Máximo de entidades por tipo (si hay 2.000 partículas, no crees más).
- Tope de delta (`dt` ≤ 0,05–0,25 s) para que un tirón no dispare la simulación.

## 7. Medir antes de optimizar
```js
function medirFrame(dt) {
  const t0 = performance.now();
  actualizar(dt);
  const t1 = performance.now();
  dibujar();
  return { logica: t1 - t0, dibujo: performance.now() - t1 };
}
```
Muestra FPS, ms de lógica, ms de dibujo y número de entidades con una tecla de depuración.
Si el Canvas 2D no alcanza ni optimizado, el siguiente paso es WebGL.

## Cómo se verifica
- La prueba simula 60 s con `advanceTime` en hasta 25 s reales. Si no alcanza, marca «advanceTime es
  demasiado lento». No dibujes en cada paso de `advanceTime`: dibuja una vez al final.
- Las listas del estado (`#disparos`, `#enemigos`) tienen que respetar sus topes en todas las fotos: el
  pool y los topes de seguridad lo garantizan.
