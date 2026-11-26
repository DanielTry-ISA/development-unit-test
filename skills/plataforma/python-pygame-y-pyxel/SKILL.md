---
name: python-pygame-y-pyxel
description: Hacer juegos en Python con pygame-ce o Pyxel - estructura del bucle, delta time, colisiones con Rect, superficies precalculadas, y cómo llevarlos al navegador con pygbag o la exportación web de Pyxel, con sus límites frente a la Fase 1. Úsala cuando el usuario pida el juego en Python o para prototipos y herramientas de balance.
metadata:
  capa: plataforma
  estado: borrador
  version: "1"
  roles: "planner, developer"
  generos: "arcade, plataformas, puzzle, roguelike, shooter, runner"
  motores: "pygame, pyxel"
  lenguajes: "python"
  tags: "python, pygame, pyxel, pygbag, web, prototipo"
---

# Juegos en Python: pygame-ce y Pyxel

## Cuál elegir
- **pygame-ce** (`pip install pygame-ce`, se importa como `pygame`): la versión de pygame mantenida por la
  comunidad. Control total, cualquier resolución, buena para 2D general.
- **Pyxel** (`pip install pyxel`): motor retro con paleta fija de 16 colores, resolución baja, editor de
  sprites y sonidos incluido (`pyxel edit`). Muy rápido para arcades estilo 8 bits.

## pygame-ce: bucle base
```python
import pygame

ANCHO, ALTO, FPS = 480, 640, 60


def main() -> None:
    pygame.init()
    pantalla = pygame.display.set_mode((ANCHO, ALTO), pygame.SCALED)  # escala la ventana sin borrosidad
    reloj = pygame.time.Clock()
    jugador = pygame.Rect(ANCHO // 2 - 16, ALTO - 60, 32, 32)
    velocidad = 300  # px/s
    corriendo = True
    while corriendo:
        dt = min(reloj.tick(FPS) / 1000, 0.05)  # segundos, con tope
        for evento in pygame.event.get():
            if evento.type == pygame.QUIT:
                corriendo = False
        teclas = pygame.key.get_pressed()
        direccion = (teclas[pygame.K_RIGHT] or teclas[pygame.K_d]) - (teclas[pygame.K_LEFT] or teclas[pygame.K_a])
        jugador.x += round(direccion * velocidad * dt)
        jugador.clamp_ip(pantalla.get_rect())
        pantalla.fill((11, 13, 23))
        pygame.draw.rect(pantalla, (94, 230, 201), jugador)
        pygame.display.flip()
    pygame.quit()


if __name__ == "__main__":
    main()
```
`pygame.Rect` usa enteros: guarda la posición real en floats aparte si el movimiento es lento.

## Trucos en pygame
- Colisiones: `rect.colliderect(otro)`, `rect.collidelist(lista)`, `pygame.sprite.spritecollide(...)`.
- Superficies: dibuja sprites una vez en una `Surface` y luego `blit`; si cargas imágenes, usa
  `.convert_alpha()` después de `pygame.image.load` (dibujar se vuelve mucho más rápido).
- `pygame.math.Vector2(...).normalize()` lanza `ValueError` con un vector de largo 0: revisa antes.
- Entidades con `@dataclass` y listas por tipo; `pygame.sprite.Group` si quieres dibujar y filtrar en lote.

## Pyxel: estructura
```python
import pyxel


class Juego:
    def __init__(self) -> None:
        pyxel.init(160, 120, title="Esquiva", fps=60)
        self.x = 76
        pyxel.run(self.update, self.draw)

    def update(self) -> None:
        if pyxel.btn(pyxel.KEY_LEFT):
            self.x = max(self.x - 2, 0)
        if pyxel.btn(pyxel.KEY_RIGHT):
            self.x = min(self.x + 2, 152)

    def draw(self) -> None:
        pyxel.cls(0)
        pyxel.rect(self.x, 108, 8, 8, 11)
        pyxel.text(4, 4, f"Frame {pyxel.frame_count}", 7)


Juego()
```
Pyxel corre a FPS fijos, así que mover "por frame" es aceptable. `pyxel.btnp` detecta "recién presionado".

## Llevarlo al navegador
- **pygbag** (para pygame-ce): la carpeta debe tener `main.py` con un bucle `async` que ceda el control
  en cada frame:
  ```python
  import asyncio

  async def main():
      ...  # mismo bucle de arriba
      while corriendo:
          ...
          pygame.display.flip()
          await asyncio.sleep(0)  # obligatorio en la web

  asyncio.run(main())
  ```
  Luego `pygbag carpeta_del_juego`. Revisa `pygbag --help` para empaquetar en zip para itch.io.
- **Pyxel**: `pyxel package carpeta inicio.py` crea un `.pyxapp` y `pyxel app2html juego.pyxapp` lo convierte en HTML.

## Límites frente a la Fase 1
El HTML que generan pygbag y Pyxel descarga el intérprete de Python (WebAssembly), que pesa varios MB
y suele venir de una CDN. El tester de la plataforma marca esas descargas como recursos externos. Usa
Python para prototipos, herramientas o exportación a escritorio, no para el HTML único de la Fase 1.

## Python como herramienta del equipo
Simula el balance antes de jugar: corre 10.000 partidas con un jugador al azar para ver cuánto dura una
partida típica, o genera y valida niveles (BFS) y expórtalos como JSON para el juego en JavaScript.
