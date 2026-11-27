---
name: elegir-stack-por-tipo-de-juego
description: Decide motor, lenguaje y herramientas según el tipo de juego, la plataforma de destino y el alcance. Úsala al planificar un juego nuevo o cuando el usuario pida exportarlo a otra plataforma (escritorio, Steam, móvil).
metadata:
  capa: plataforma
  estado: borrador
  version: "2"
  roles: "planner"
  generos: "todos"
  motores: "canvas2d, dom, phaser, pixijs, kaplay, threejs, babylonjs, godot, pygame, pyxel, love2d, unity, unreal, defold, renpy"
  lenguajes: "javascript, typescript, python, gdscript, csharp, lua, cpp, rust"
  tags: "stack, motor, lenguaje, herramientas, plataforma, exportar"
---

# Elegir el stack según el tipo de juego

## Regla de la Fase 1
Si el objetivo es "jugar y compartir con un link", el stack es **un único HTML con Canvas 2D y
JavaScript, sin librerías**. Es lo que la plataforma prueba y publica. Sal de ahí solo si el usuario
pide exportar o si el juego no cabe (3D pesado, multijugador en red, miles de entidades).

## Preguntas, en este orden
1. ¿Dónde se juega? Navegador, escritorio (Steam, itch.io), móvil o consola.
2. ¿2D o 3D?
3. ¿Tiempo real o por turnos?
4. ¿Física de verdad (apilar, cuerdas, rebotes realistas) o física arcade (cajas y círculos)?
5. ¿Multijugador local (mismo teclado) o en red?
6. ¿Prototipo de una tarde o proyecto de meses?

## Tabla por tipo de juego

| Tipo | Un HTML (Fase 1) | Web con librería | Escritorio / exportable | Python |
|---|---|---|---|---|
| Arcade 2D (esquivar, atrapar, disparar) | Canvas 2D | Phaser, Kaplay | Godot, LÖVE | Pyxel, pygame-ce |
| Plataformas | Canvas 2D + tilemap en arreglo | Phaser (Arcade Physics + mapas de Tiled) | Godot (CharacterBody2D) | pygame-ce |
| Puzzle de grilla (empujar cajas, match-3) | Canvas 2D o DOM | Phaser | Godot | pygame-ce, Arcade |
| Roguelike por turnos | Canvas 2D en grilla | rot.js | Godot | python-tcod |
| Bullet hell / survivors | Canvas 2D con pooling y grilla espacial | PixiJS (WebGL) | Godot, Unity | Pyxel |
| Física (apilar, catapultas) | Física propia simple | Matter.js, Planck.js, Rapier | Godot, Unity | pymunk |
| Ritmo | Canvas + reloj de Web Audio | Tone.js | Godot, Unity | — |
| Estrategia / tower defense | Canvas 2D + grilla + A* | Phaser | Godot, Unity | pygame-ce |
| Cartas / tablero | DOM + CSS o Canvas | — | Godot | Arcade |
| Narrativa / novela visual | DOM | inkjs (Ink), Twine | Ren'Py, Godot + Dialogic | Ren'Py |
| Idle / incremental | DOM | break_infinity.js (números enormes) | — | — |
| 3D | no cabe en Fase 1 | Three.js, Babylon.js, PlayCanvas | Godot 4, Unity, Unreal | Ursina, Panda3D |
| Multijugador en red | no cabe en Fase 1 | WebSocket / WebRTC, Colyseus | Godot (MultiplayerAPI), Unity | — |

## Lenguajes, en corto
- **JavaScript / TypeScript**: nativo de la web, sin instalar nada. TypeScript cuando el proyecto pasa de un archivo.
- **Python**: rapidísimo para prototipar y para herramientas (generar niveles, simular balance).
  Para la web necesita pygbag (pygame-ce en WebAssembly) o la exportación web de Pyxel.
- **GDScript** (Godot): sintaxis parecida a Python, motor libre (licencia MIT), exporta a web, escritorio
  y móvil. Es el camino natural para llevar un juego a Steam.
- **C#**: Unity y Godot (.NET). Revisa en la documentación actual si Godot con C# ya exporta a web.
- **Lua**: LÖVE, Defold, PICO-8. Muy liviano.
- **C++ / Rust**: Unreal, Bevy, motores propios. Fuera del alcance de prototipos.

## Herramientas que usan los equipos
- Mapas y niveles: Tiled, LDtk (exportan JSON).
- Pixel art: Aseprite, LibreSprite, Piskel (en el navegador).
- Efectos de sonido: sfxr / jsfxr, Bfxr, ChipTone. Música: BeepBox.
- git desde el primer día; Git LFS para assets pesados.

## Señales de que hay que cambiar de stack
- Miles de entidades en pantalla y el Canvas 2D no llega a 60 FPS, aun con pooling y grilla espacial → WebGL (PixiJS).
- Hace falta editor de escenas, animaciones complejas o muchos niveles → motor (Godot).
- 3D con luces y animación de esqueletos → motor 3D.

## Errores comunes
- Elegir un motor pesado para un juego de una pantalla: más tiempo configurando que jugando.
- Mezclar librerías que hacen lo mismo (dos motores de física, dos sistemas de tweens).
- Prometer exportación a una plataforma sin verificar que el motor la soporta con ese lenguaje.
