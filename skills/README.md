# Skills

Conocimiento reutilizable para los roles de la unidad: buenas prácticas, stacks por tipo de juego
y trucos de desarrolladores profesionales. Cada skill es una carpeta con un `SKILL.md`.

## Capas

| Carpeta | Quién la escribe | Prioridad si hay conflicto |
|---|---|---|
| `usuario/` | el usuario, en su repo | 1 (gana) |
| `plataforma/` | el equipo de la plataforma | 2 |
| `comunidad/` | otros creadores (marketplace, más adelante) | 3 |

Solo las skills en `estado: activa` llegan a los agentes. Un `borrador` no se carga aunque esté en la
configuración: queda registrado como omitido en el log del rol y en `metrics.json`. Las que genere el
sistema (curador) también entran como `borrador` y solo pasan a `activa` si la corrida pasa las pruebas o
el usuario las aprueba.

## Formato

Es el formato de Agent Skills (`.claude/skills/<nombre>/SKILL.md`), así que en el MVP con el
Claude Agent SDK se copian tal cual. Los campos propios van dentro de `metadata`, como texto:

```markdown
---
name: bucle-de-juego-paso-fijo          # minúsculas, números y guiones; igual al nombre de la carpeta
description: Qué hace y cuándo usarla.  # es lo único que ve el agente antes de elegirla
metadata:
  capa: plataforma                      # usuario | plataforma | comunidad
  estado: activa                        # borrador | activa | archivada
  version: "1"
  roles: "developer, tester"            # planner, developer, tester, reviewer, curador
  generos: "todos"                      # ver vocabulario abajo
  motores: "canvas2d"
  lenguajes: "javascript"
  tags: "loop, delta-time"
  huella: 'while\s*\(\s*\w*(acum|acc|lag|resto)\w*\s*>='   # opcional: regex que delata la skill en el juego
---

# Título

Instrucciones, ejemplos de código y errores comunes.
```

`description` es lo que ve el agente en el catálogo de las skills bajo demanda (ver abajo): conviene que diga
qué enseña y cuándo usarla en unas 2 frases; se recorta a 400 caracteres (≈100 tokens). `huella` es una
expresión regular, entre comillas simples y sin `#` ni comillas dentro: si aparece en el código del juego,
se aplicó lo que enseña la skill (por ejemplo, el acumulador del paso fijo). Las skills sin código no la llevan.

## Vocabulario de metadatos

Sirve para el primer paso de la búsqueda (filtro por metadatos, antes de BM25 y embeddings).
Usa estos valores; si hace falta uno nuevo, agrégalo aquí.

- **roles**: planner, developer, tester, reviewer, curador
- **generos**: todos, arcade, plataformas, shooter, bullet-hell, runner, puzzle, caida-de-piezas, roguelike,
  estrategia, tower-defense, ritmo, cartas, narrativa, idle, simulacion, carreras, deportes, survivors, fisica, multijugador, 3d
- **motores**: canvas2d, webaudio, dom, phaser, pixijs, kaplay, threejs, babylonjs, godot, pygame, pyxel,
  love2d, unity, unreal, defold, renpy
- **lenguajes**: javascript, typescript, python, gdscript, csharp, lua, cpp, rust

## Skills de la plataforma

Las 6 activas de siempre las usa el rol que va al lado; desde el 27 de noviembre de 2026 también pasan el
banco de pruebas. Las marcadas «plantillas» se activaron tras probarlas y las usan las plantillas de
«Crea un clásico». Las demás siguen en borrador.

| Skill | Estado | Roles | Para qué |
|---|---|---|---|
| `elegir-stack-por-tipo-de-juego` | borrador (hoy el stack es fijo) | planner | motor, lenguaje y herramientas según género y plataforma |
| `generos-y-bucles-centrales` | activa · planner | planner | catálogo de tipos de juego: bucle, reglas, números y trampas |
| `spec-verificable-para-juegos` | activa · planner | planner | criterios de aceptación que el tester pueda comprobar |
| `balance-y-curva-de-dificultad` | activa · plantillas | planner, reviewer | curvas, justicia, rubber banding, piedad oculta |
| `estructura-juego-canvas-un-archivo` | activa · developer | developer | plantilla de un juego en un solo HTML |
| `bucle-de-juego-paso-fijo` | activa · developer | developer, tester | loop con acumulador, independiente de los FPS |
| `entrada-teclado-tactil-gamepad` | activa · plantillas | developer | teclas pegadas, buffer de entrada, táctil y gamepad |
| `colisiones-y-fisica-arcade` | activa · plantillas | developer | AABB, círculos, túneles, grilla espacial, hitboxes justas |
| `movimiento-y-salto-que-se-sienten-bien` | activa · plantillas | developer | coyote time, buffer de salto, salto por altura y tiempo |
| `game-feel-y-jugo` | activa · plantillas | developer, reviewer | screen shake, hit stop, partículas, easing |
| `arte-con-codigo` | activa · artista | developer, artista | pixel art en matrices, paletas, sprites precalculados |
| `sonido-con-web-audio` | activa · sonido | developer, sonido | efectos sintetizados, autoplay, silencio con M, límite de voces |
| `rendimiento-en-canvas` | activa · plantillas | developer | pooling, basura, culling, presupuesto por frame |
| `azar-justo-y-procedural` | activa · plantillas | developer, planner | semillas, bolsa barajada, garantías de solución |
| `ui-hud-y-accesibilidad` | activa · artista | developer, reviewer, artista | HUD, pantallas, reintento rápido, contraste medido, tope de destellos |
| `pruebas-automaticas-de-juegos` | activa · tester | tester | qué probar y lista de bugs típicos |
| `rubrica-de-revision-de-juegos` | activa · reviewer | reviewer | puntaje 0–10 y cómo dar instrucciones útiles |
| `python-pygame-y-pyxel` | borrador (no se usa hoy) | planner, developer | juegos en Python y cómo llevarlos a la web |
| `godot-4-buenas-practicas` | borrador (no se usa hoy) | planner, developer | GDScript, escenas, señales y exportación |
| `exportar-y-publicar` | borrador (no se usa hoy) | planner, curador | tiendas, licencias y lista previa |
| `laberintos-y-cuadricula` | activa · plantillas | developer, tester | laberinto generado, movimiento por casillas, perseguidores, un paso por pulsación |
| `formaciones-y-oleadas` | activa · plantillas | developer, tester | formación que baja al tocar el borde, picadas en curva, oleadas y jefe |
| `puzzles-de-caida` | activa · plantillas | developer, tester | pieza en L, gravedad por celda, líneas y cadenas |
| `fisica-de-naves` | activa · plantillas | developer, tester | inercia, roce sin depender de los FPS, envoltura, rocas que se parten, aterrizaje |
| `scroll-y-paralaje` | activa · plantillas | developer, tester | mundo que se desplaza, paralaje sin costuras, aparición por distancia |
| `estado-para-pruebas` | activa · plantillas | developer, tester | render_game_to_text, advanceTime y window.__pruebas para los criterios |

**Probadas:** `python -m pruebas.probar_skills [nombre…]` revisa cada skill:
- frontmatter, 150 líneas como máximo y la sección «Cómo se verifica»;
- que no nombre marcas de `config/marcas.json` ni personas: avisa de cada «Nombre Apellido» a mitad de
  frase, fuera del código. Los términos técnicos que no son personas van en `NO_PERSONAS`;
- `node --check` de cada bloque de JavaScript y de cada `<script>` de un bloque ```` ```html ````;
- en el navegador sin interfaz, los bloques junto con las comprobaciones de `pruebas/skills/<nombre>.js`.
  Si la skill trae una página completa (```` ```html ````), se prueba esa página.

Lo que se prueba es el código del `SKILL.md`, no una copia. Un patrón que no se pudo probar se quita o se
marca ```` ```js sin-probar ````. Las skills sin código (diseño, spec y rúbrica) no necesitan archivo de
pruebas, pero cumplen las demás reglas. Hoy pasan las 22 activas, con 169 comprobaciones.

**Las que siguen en borrador, y por qué:** `elegir-stack-por-tipo-de-juego`, `godot-4-buenas-practicas`,
`python-pygame-y-pyxel` y `exportar-y-publicar`. Hoy la unidad solo hace juegos en un HTML con Canvas: el
stack es fijo y todavía no hay exportación ni galería. Además, el banco solo prueba JavaScript, y estas
traen GDScript, Python o datos de tiendas que cambian. Se activan cuando exista la exportación, con sus
propias pruebas.

## Cómo se usan hoy (Fase 0)

Hay cuatro modos (`skills_modo` en `config/unit.json`, o el selector **skills** de la interfaz). Por defecto,
**fijas**, como hasta ahora:

| Modo | Pegadas en el prompt | Catálogo y `leer_skill` |
|---|---|---|
| `fijas` | las del rol o de la plantilla (con `use_skills`) y las de `skills_siempre` | no |
| `mixto` | solo las de `skills_siempre` | sí, para el resto |
| `bajo_demanda` | ninguna | sí, también las de siempre |
| `ninguna` | ninguna, tampoco las de siempre | no |

**El catálogo** de cada rol lleva el nombre y la descripción de hasta 15 skills activas: primero las del rol
y de la plantilla, después las que le sirven según `metadata.roles`, con la capa `usuario` antes que
`plataforma` y `comunidad`. Así, una skill que escribas en `skills/usuario/` con `roles: "developer"` aparece
en el catálogo del developer. Un agente extra usa las suyas, las que nombran su id y, si es un filtro, las del
reviewer.

**La lectura:** el agente llama a la herramienta `leer_skill(nombre)` (llamadas a funciones de la API compatible
con OpenAI) y recibe el cuerpo de la skill; hasta 3 por respuesta, sin repetir. Si el proveedor no acepta
herramientas, la corrida pasa sola al protocolo de texto: el agente escribe `LEER_SKILL: nombre` y el
orquestador se las devuelve en una sola ronda (`skills_protocolo` en `config/unit.json` lo fija desde el inicio).

**Lista fija por rol** (modo `fijas`), definida en `config/unit.json` (`roles.<rol>.skills`):

| Rol | Skills |
|---|---|
| planner | `spec-verificable-para-juegos`, `generos-y-bucles-centrales` |
| developer | `estructura-juego-canvas-un-archivo`, `bucle-de-juego-paso-fijo` |
| tester | `pruebas-automaticas-de-juegos` |
| reviewer | `rubrica-de-revision-de-juegos` |

En «Crea un clásico», las plantillas traen sus propias skills por rol (`skills` en
`config/clasicos.json`) y reemplazan esta lista. Los agentes extra traen las suyas: el **artista**,
`arte-con-codigo` y `ui-hud-y-accesibilidad` (≈1.930 tokens por llamada), y **sonido**,
`sonido-con-web-audio` (≈1.230). Todas dependen de `use_skills`, salvo las de `skills_siempre`: hoy,
`estado-para-pruebas` en el developer de «Crea un clásico».

`app/unit/skills.py` las busca por capa (usuario > plataforma > comunidad), descarta las que no están
activas y agrega su contenido al final del prompt de sistema del rol, dentro de `<skill nombre="…">`.
Las reglas y el formato de respuesta del prompt del rol mandan sobre las skills.

Cada corrida registra en `metrics.json` qué skills recibió cada rol, los tokens aproximados por llamada
(4 caracteres ≈ 1 token) y el total. Con catálogo, también qué skills tenía cada rol en el catálogo, cuáles
leyó, en qué vuelta y cuántos tokens costaron, y las **huellas** de la versión final del juego. `use_skills:
false` en `config/unit.json`, o la casilla **todas** de la interfaz, apaga las de la plantilla en el modo fijas.

Más adelante: con muchas skills, una búsqueda (metadatos, BM25 y embeddings) que elija las 15 del catálogo por
rol y subtarea, en vez del orden fijo de hoy.
