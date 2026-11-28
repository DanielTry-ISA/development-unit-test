---
name: colisiones-y-fisica-arcade
description: Colisiones y física arcade correctas y baratas - AABB, círculos sin raíz cuadrada, resolución por ejes, objetos rápidos que atraviesan paredes, grilla espacial, hitboxes justas y borrado seguro de entidades. Úsala al implementar choques, gravedad, rebotes o tilemaps.
metadata:
  capa: plataforma
  estado: activa
  version: "2"
  roles: "developer, tester"
  generos: "arcade, plataformas, shooter, bullet-hell, runner, survivors, fisica, carreras, deportes"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "colisiones, fisica, aabb, circulos, tilemap, hitbox, grilla-espacial, tunneling"
  huella: 'chocan(Rect|Circ)|moverConColision|construirGrilla|reboteEnPaleta'
---

# Colisiones y física arcade

## Pruebas básicas

```js
// Rectángulos alineados (x, y = esquina superior izquierda)
const chocanRect = (a, b) =>
  a.x < b.x + b.ancho && a.x + a.ancho > b.x && a.y < b.y + b.alto && a.y + a.alto > b.y;

// Círculos: compara distancias al cuadrado, sin Math.sqrt
function chocanCirc(a, b) {
  const dx = a.x - b.x, dy = a.y - b.y, r = a.r + b.r;
  return dx * dx + dy * dy < r * r;
}

// Círculo contra rectángulo: punto del rectángulo más cercano al centro
function chocanCircRect(c, rect) {
  const px = Math.max(rect.x, Math.min(c.x, rect.x + rect.ancho));
  const py = Math.max(rect.y, Math.min(c.y, rect.y + rect.alto));
  const dx = c.x - px, dy = c.y - py;
  return dx * dx + dy * dy < c.r * c.r;
}
```

## Resolver contra paredes: un eje a la vez
Mover en X, corregir; después mover en Y, corregir. Si se mueve en diagonal y se corrige al final,
el jugador se engancha en las esquinas y "salta" por encima de los bordes.

```js
function moverConColision(e, dt, solidos) {
  e.x += e.vx * dt;
  for (const s of solidos) if (chocanRect(e, s)) {
    e.x = e.vx > 0 ? s.x - e.ancho : s.x + s.ancho;
    e.vx = 0;
  }
  e.y += e.vy * dt;
  e.enPiso = false;
  for (const s of solidos) if (chocanRect(e, s)) {
    if (e.vy > 0) { e.y = s.y - e.alto; e.enPiso = true; } else { e.y = s.y + s.alto; }
    e.vy = 0;
  }
}
```

En un tilemap (arreglo de celdas) revisa solo las celdas que cubre la entidad, no todo el mapa.

## Objetos rápidos que atraviesan paredes (tunneling)
Si en un paso un objeto avanza más que el grosor de lo que debe chocar, lo salta. Soluciones:
- Subpasos: `const n = Math.ceil(velocidad * dt / tamanoMinimo)` y mover en `n` pedazos.
- Para balas: trata el recorrido del paso como un segmento y prueba el segmento contra el objetivo.
- Tope a la velocidad máxima (velocidad terminal al caer).

## Grilla espacial (muchas entidades)
Comparar todos contra todos es O(n²): con 500 balas son 125.000 pruebas por paso.
Divide el mundo en celdas del tamaño de ~2 veces la entidad típica y prueba solo contra las celdas vecinas.

```js
const CELDA = 64;
function construirGrilla(entidades) {
  const grilla = new Map();
  for (const e of entidades) {
    const clave = `${Math.floor(e.x / CELDA)},${Math.floor(e.y / CELDA)}`;
    if (!grilla.has(clave)) grilla.set(clave, []);
    grilla.get(clave).push(e);
  }
  return grilla;
}
```

## Rebote en la paleta según dónde toca
Al centro sale recta; en los bordes, inclinada hasta `maxGrados`. La rapidez no cambia.

```js
function reboteEnPaleta(bola, paleta, maxGrados = 60) {
  const centro = paleta.x + paleta.ancho / 2;
  const rel = Math.max(-1, Math.min(1, (bola.x - centro) / (paleta.ancho / 2)));
  const ang = (rel * maxGrados * Math.PI) / 180, v = Math.hypot(bola.vx, bola.vy);
  bola.vx = Math.sin(ang) * v;
  bola.vy = -Math.cos(ang) * v; // siempre hacia arriba
}
```

## Hitboxes justas (truco profesional)
- La hitbox del jugador es **más chica** que su dibujo (60–80 %). Los roces "casi" no matan.
- Premios y objetivos con hitbox **más grande** que su dibujo.
- En bullet hell, la hitbox del jugador es un punto de pocos px y se dibuja para que el jugador la vea.

## Borrar entidades sin romper el recorrido
- Recorre de atrás hacia adelante si haces `splice`, o marca `e.muerta = true` y filtra una vez al final del paso.
- Al chocar, marca o elimina la entidad **en el mismo paso**; si no, el mismo enemigo quita varias vidas.
- Da invulnerabilidad corta (0,5–1,5 s) después de recibir daño, con parpadeo visible.

## Física simple
- Gravedad en px/s²: `vy += GRAVEDAD * dt; y += vy * dt`.
- Fricción independiente de los FPS: `vx *= Math.pow(FRICCION, dt)` (con `FRICCION` = lo que queda tras 1 s).
- Rebote: invierte la componente y multiplica por la restitución (0,6–0,9).
- Redondea posiciones solo al dibujar, nunca en la lógica.

## Cómo se verifica
- Las posiciones del estado (`jugador.x`, `mira.x`, `dron.x`) quedan dentro del canvas en todas las fotos:
  los criterios «nunca sale del canvas» lo miran en toda la simulación.
- Las velocidades con tope (`vel_chispa`, `dron.vel`) nunca pasan del tope del spec.
- Los choques que quitan vidas pasan por una sola función de daño. Así `__pruebas.inmortal()` la anula
  y `__pruebas.chispa_abajo()` (rompe-ladrillos) deja que la lógica normal descuente la vida: el
  criterio espera `vidas = antes - 1`.
