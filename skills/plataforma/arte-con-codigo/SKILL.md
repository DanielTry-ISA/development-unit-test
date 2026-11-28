---
name: arte-con-codigo
description: Arte sin archivos externos - paletas limitadas con buen contraste, pixel art definido en matrices de texto, sprites precalculados en canvas fuera de pantalla, escalado entero nítido, parallax y animación con funciones, siempre con figuras propias (nada de sprites, logos o personajes conocidos). Úsala al dibujar personajes, enemigos, fondos y textos en un juego de un solo HTML.
metadata:
  capa: plataforma
  estado: activa
  version: "3"
  roles: "developer, planner"
  generos: "todos"
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "arte, pixel-art, paleta, sprites, offscreen-canvas, parallax, legibilidad"
  huella: 'OffscreenCanvas|createElement\(.canvas.\)|crearSprite|imageSmoothingEnabled\s*=\s*false'
---

# Arte con código

En la Fase 1 no hay imágenes ni fuentes externas: todo se dibuja con Canvas. Bien hecho, se ve
intencional, no "de programador".

## Figuras propias, siempre
No reproduzcas sprites conocidos (alienígenas, fantasmas, héroes o mascotas famosos) aunque el usuario
lo pida: diseña figuras propias. Tampoco copies la combinación de colores, el logo o la tipografía de un
juego o una marca, ni la cara de una persona real. Toma del género la mecánica, no el dibujo.

## Paleta limitada primero
- Elige 4–16 colores y ponlos en `CONFIG.colores`. Nada de colores sueltos en el código. Si el spec trae
  la paleta del diseño visual (fondo, escenario, jugador, peligros, premios, disparos y chispas, textos),
  úsala tal cual: ya pasó los chequeos de contraste y daltonismo.
- **Contraste de valor** (claro/oscuro) antes que de tono: fondo oscuro y poco saturado; jugador el
  elemento más claro o saturado; peligros en tonos cálidos (rojo, naranja); premios en amarillo o verde.
- Prueba de legibilidad: si se ve en escala de grises, se entiende en color.
- Peligro y premio no deben distinguirse **solo** por el color (forma, tamaño o animación también),
  para jugadores con daltonismo.

## Pixel art en matrices
```js
const SPRITE_GATO = [
  '.1....1.',
  '.11..11.',
  '.111111.',
  '11211211',
  '11111111',
  '.111111.',
  '.1.11.1.',
];
function crearSprite(filas, colores, escala) {
  const c = document.createElement('canvas');
  c.width = filas[0].length * escala;
  c.height = filas.length * escala;
  const g = c.getContext('2d');
  filas.forEach((fila, y) => [...fila].forEach((ch, x) => {
    if (ch === '.') return;
    g.fillStyle = colores[ch];
    g.fillRect(x * escala, y * escala, escala, escala);
  }));
  return c;
}
const gato = crearSprite(SPRITE_GATO, { 1: '#f2a541', 2: '#1b1b2f' }, 4);
// en dibujar(): ctx.drawImage(gato, Math.round(x), Math.round(y));
```

## Precalcula lo que no cambia
Dibujar 30 formas con sombras en cada frame es caro. Dibújalas **una vez** en un canvas fuera de
pantalla y en cada frame usa `drawImage`. Vale para sprites, fondos, estrellas fijas y brillos.
Evita `shadowBlur` y `filter` dentro del bucle: precalcula el brillo en el sprite.

## Nitidez
- `ctx.imageSmoothingEnabled = false` para pixel art (y otra vez después de cambiar el tamaño del canvas).
- Escala por enteros (2×, 3×, 4×) y redondea posiciones al dibujar: evita píxeles borrosos o de distinto tamaño.

## Animación barata
- Respiración o flotación: `y + Math.sin(t * 4) * 2`.
- Dos cuadros alternados cada 0,2 s para caminar.
- Rotación y escala con `ctx.translate` / `ctx.rotate` / `ctx.scale` dentro de `save()`/`restore()`.
- Parallax: 2–3 capas de fondo que se mueven a distintas velocidades (0,2×, 0,5×, 1×) dan profundidad.

## Formas que se leen bien
- Contorno de 1–2 px más oscuro alrededor de personajes para separarlos del fondo.
- Sombra simple: elipse oscura semitransparente bajo el personaje.
- Siluetas distintas para cada tipo de enemigo.

## Texto
- Fuentes del sistema: `ctx.font = 'bold 20px system-ui, sans-serif'` o `monospace` para estilo retro.
- Texto sobre el juego con contorno: `ctx.strokeText` en oscuro y luego `ctx.fillText` en claro.
- No midas texto (`measureText`) en cada frame si no cambia.

## Cómo se verifica
- El tester avisa si el canvas queda en blanco y si el juego carga imágenes o fuentes de afuera.
- En «Crea un clásico» el editor de diseño ya revisó la paleta (3:1 para figuras y 4,5:1 para textos
  contra el fondo; peligros y premios distintos también con daltonismo) y el reviewer revisa que las
  figuras sean propias y que no haya parecidos con un clásico.
- En el banco de skills, `crearSprite` arma un canvas de columnas × escala, deja transparente cada `.` y
  pinta cada número con su color.
