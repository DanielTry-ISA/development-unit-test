# Unidades de desarrollo · Fase 0

Una **unidad de desarrollo** es un equipo de agentes conectados a APIs de modelos. El usuario escribe
una idea y la unidad la convierte en un juego arcade 2D jugable, en un solo archivo HTML:

```
planner + game designer → developer → tester → reviewer
                              ↑__________|__________|     máximo 3 vueltas
```

Hay dos maneras de empezar (ver [Dos modos de crear](#dos-modos-de-crear)):
1. **Libertad creativa:** escribes tu propio prompt y eliges qué agentes extra se suman al equipo.
2. **Crea un clásico:** eliges uno de 14 tipos de arcade clásico y editas su plantilla, que ya trae
   tema, reglas y números.

Se pueden sumar agentes en cualquier punto del flujo desde `config/unit.json` (ver
[Agregar agentes](#agregar-agentes)). Y se elige cómo trabajan con el **método de desarrollo**: el flujo completo de
arriba, un solo developer, un developer con un juez final, uno eficiente o la investigación completa (ver [Métodos de
desarrollo](#métodos-de-desarrollo)). Las mejoras que propone la investigación son opcionales y vienen apagadas: el método
por defecto, Completo, sigue igual (ver [Mejoras opcionales](#mejoras-opcionales)).

Esta es la **Fase 0**: antes del MVP con la API de Anthropic, se prueba el flujo con APIs gratuitas. Para medir con
modelos de pago ya están Anthropic y OpenAI, opcionales y apagados por defecto, con el costo real de cada corrida y un
tope de gasto en los experimentos (ver [Proveedores de pago](#proveedores-de-pago-anthropic-y-openai)).
El objetivo es medir cómo se coordinan los agentes:
- cuántos juegos corren sin errores;
- cuántas vueltas hacen falta hasta que el reviewer aprueba;
- en qué punto se traba la coordinación;
- cuántos tokens gasta cada rol.

No busca validar costos ni la calidad final.

La interfaz muestra un panel por agente con su log en vivo (pasos, resultados, diffs, tokens y tiempo).
También muestra la vista previa del juego y las métricas de todas las corridas. Tiene modo día y modo
noche (**☀ día** / **☾ noche**, arriba a la derecha): empieza en modo noche y recuerda el que elijas.

## Por qué juegos: el software más difícil de supervisar

Cuando un agente escribe un juego, el código puede pasar todos los chequeos y verse bien en una captura,
y aun así estar roto. Estos ejemplos salieron al construir este repositorio:
- un puntaje que sube por frame y no por segundo;
- una pantalla de fin que se salta sola;
- un control que pierde pulsaciones en pantallas de 144 Hz.

En otros programas hay una salida que se compara con la esperada. En un juego, lo correcto es un
comportamiento que se desarrolla en el tiempo:

1. **No hay una salida esperada.** El resultado depende de las entradas del jugador, del azar y de los frames.
2. **Los errores aparecen tarde.** Algunos salen a los 40 s de juego, al perder la última vida o solo al reiniciar.
3. **Depende de la máquina.** Influyen la tasa de refresco, el tamaño de la ventana y el foco dentro de un iframe.
4. **El estado está escondido en el canvas.** Un agente no puede leer la pantalla como lee un JSON.
5. **Lo importante es en parte subjetivo.** Ningún test unitario dice si la dificultad es justa o si el control se siente bien.

La investigación reciente va en la misma línea:
- **GameGen-Verifier:** la corrección de un juego depende de la interacción a largo plazo, y un juego
  puede parecer correcto mientras rompe sus mecánicas centrales. Un agente que juega libremente no
  alcanza a verificar un estado si no logra llegar a él.
- **GameCraft-Bench:** el mejor agente probado no supera el 42 % del puntaje. Para evaluar hay que
  jugar el juego, no solo leer el código.

Las referencias están en [Trabajos relacionados](#trabajos-relacionados).

### Cómo lo enfrenta esta unidad

| Problema | Qué hace la unidad |
|---|---|
| No hay salida esperada | El planner escribe un **spec verificable**: criterios con números (velocidades, vidas, puntos por segundo) que se pueden comprobar. |
| Los errores aparecen tarde | El juego expone `window.advanceTime(ms)`. El tester **simula 60 s de juego en menos de 1 s**, con teclas al azar y en pasos fijos. |
| Depende de la máquina | La skill del developer exige un **bucle de paso fijo**: la lógica no depende de los FPS y no se pierden pulsaciones. |
| El estado está en el canvas | El juego expone `window.render_game_to_text()`, el estado en texto, y el reviewer lo lee. `window.__juego` da acceso al estado para comprobar invariantes. |
| Revisar con un LLM es caro e impreciso | Primero revisa el **código**: chequeos estáticos y un navegador sin interfaz que junta errores de consola, detecta un canvas en blanco y toma capturas. El LLM del tester solo entra si eso pasa. |
| Lo subjetivo | El reviewer puntúa con una **rúbrica** de 0 a 10 y solo aprueba desde 7. |

Siguiente paso, en la línea de GameGen-Verifier: usar `window.__juego` para **poner el juego en el
estado justo** (por ejemplo, con 1 vida y un enemigo encima) y probar cada criterio del spec desde ahí,
en vez de esperar a que el azar llegue a ese estado.

## Trabajos relacionados

| Paper | Qué probó | Relación con este proyecto |
|---|---|---|
| **ChatDev: Communicative Agents for Software Development** · Qian et al., ACL 2024 · [arXiv:2307.07924](https://arxiv.org/abs/2307.07924) | Agentes con roles que conversan en una cadena de fases: diseño, código y pruebas. Los autores reportan un desarrollo completo en menos de 7 minutos y por menos de US$1. | Es el mismo patrón de roles. Aquí la coordinación la hace un orquestador escrito en código, no una conversación entre agentes. |
| **MetaGPT: Meta Programming for a Multi-Agent Collaborative Framework** · Hong et al., ICLR 2024 · [arXiv:2308.00352](https://arxiv.org/abs/2308.00352) | Roles de una empresa de software (product manager, arquitecto, ingeniero, QA) con procedimientos estándar y documentos estructurados entre roles. | Aquí el spec cumple ese papel: es el documento estructurado que pasa del planner al developer, al tester y al reviewer. |
| **GameGPT: Multi-agent Collaborative Framework for Game Development** · Chen et al., 2023 · [arXiv:2310.08067](https://arxiv.org/abs/2310.08067) | Un sistema multiagente para desarrollar juegos: planificación, clasificación de tareas, generación y ejecución de código. Ataca la alucinación y la redundancia de los LLM. | Es el mismo dominio y la misma idea de repartir el desarrollo de un juego entre roles. |
| **GameGen-Verifier: Parallel Keypoint-Based Verification for LLM-Generated Games via Runtime State Injection** · 2026 · [arXiv:2605.07442](https://arxiv.org/abs/2605.07442) | Parte el spec en puntos clave, inyecta en el juego el estado necesario para cada uno y lo verifica con una interacción corta. Los autores reportan hasta 92,2 % de acuerdo con jueces humanos (contra 58,8 % de la línea base) y hasta 16,6× menos tiempo. | Es lo más cercano a los ganchos de prueba de este repositorio y la base del siguiente paso del tester. |
| **GameCraft-Bench: Can Agents Build Playable Games End-to-End in a Real Game Engine?** · 2026 · [arXiv:2606.17861](https://arxiv.org/abs/2606.17861) | 140 tareas en Godot de 15 familias de juegos, evaluadas jugando: entradas del jugador y repeticiones de partidas. El mejor agente llega a 41,46 %. | Muestra que construir un juego completo y jugable sigue siendo difícil para los agentes, y que la evaluación tiene que ser interactiva. |
| **V-GameGym: Visual Game Generation for Code Large Language Models** · 2025 · [arXiv:2509.20136](https://arxiv.org/abs/2509.20136) | Benchmark de 2.219 juegos que mide si el código generado es jugable y se ve bien, no solo si corre. | Respalda que en juegos "el código corre" no basta como criterio de calidad. |

Las cifras son las que reportan los autores. Conviene leer cada paper antes de usarlas en una decisión.

### Fuentes de la tipificación

La clasificación de [Crea un clásico](#2--crea-un-clásico) sale de:
- **`catver.ini` 0.289 y `bestgames.ini` 0.280**, de AntoPISA (progetto-SNAPS), en
  [AntoPISA/MAME_SupportFiles](https://github.com/AntoPISA/MAME_SupportFiles). `catver.ini` es la lista
  de categorías que usan los frontends de MAME; `bestgames.ini` pone nota a 3.531 juegos.
- **Wikipedia**, para la definición y las mecánicas de cada género:
  [Shoot 'em up](https://en.wikipedia.org/wiki/Shoot_%27em_up),
  [Maze game](https://en.wikipedia.org/wiki/Maze_game),
  [Platformer](https://en.wikipedia.org/wiki/Platformer),
  [Snake (video game genre)](https://en.wikipedia.org/wiki/Snake_(video_game_genre)),
  [Breakout](https://en.wikipedia.org/wiki/Breakout_(video_game)) y
  [Tile-matching video game](https://en.wikipedia.org/wiki/Tile-matching_video_game).

## Cómo correrlo

Requisitos:
- Python 3.11 o superior.
- Edge o Chrome instalados, que usa el tester. Si no hay ninguno: `python -m playwright install chromium`.
- Node.js (opcional): el tester lo usa para revisar la sintaxis con `node --check`.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python -m app
```

Luego abre http://127.0.0.1:8000.

1. Completa al menos una clave en `.env` y pulsa **↻** en la interfaz. No hace falta reiniciar. Las de los proveedores
   de pago (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`) son opcionales: sin ellas nada cuesta dinero.
2. Los modelos de cada rol vienen elegidos (`default_model` en `config/unit.json`). Se cambian en el pie
   de cada panel, o uno para todos arriba.
3. Elige un modo. En **1 · Libertad creativa** escribe al menos la idea y marca los agentes extra que
   quieras. En **2 · Crea un clásico** elige un tipo y edita las secciones que quieras. Pulsa **?** en
   cualquier sección para ver qué cambia en el juego.
4. Elige el **método de desarrollo** (por defecto, Completo; ver [Métodos de desarrollo](#métodos-de-desarrollo)).
5. Pulsa **▶ crear juego** (o Ctrl+Enter).

Idea de prueba para Libertad creativa, sencilla y fácil de verificar:

```
Un arcade donde controlas una canasta con las flechas izquierda y derecha y atrapas manzanas que caen
del cielo. Cada manzana vale 1 punto. Si dejas caer 3 manzanas pierdes. Cada 10 puntos las manzanas caen
un poco más rápido. Pantalla de inicio, puntaje visible arriba y pantalla de fin con opción de reintentar.
```

Sin clave puedes elegir el modelo **Demo (simulado)**: corre el flujo completo con respuestas fijas.
La versión 1 trae un error que el tester detecta en el navegador y la versión 2 lo corrige.
Las corridas demo salen en la tabla, pero no cuentan en las métricas.

## Dos modos de crear

El menú principal tiene dos opciones. Lo que escribes en cada una se guarda en el navegador, también
por plantilla, así que puedes cambiar de modo sin perderlo.

### El editor: por secciones o texto completo

En los dos modos, lo primero que ves es el prompt dividido en secciones, como opciones para editar.
Cada sección tiene un botón **?** que explica tres cosas: qué va ahí, qué impacto tiene en el juego
(qué agente la usa y cómo) y qué cuidar.

| Sección | Impacto en el juego |
|---|---|
| Idea | Es lo primero que lee el planner: de aquí salen el bucle central, el título y el tipo de reglas. |
| Tema | Cambia el título, los nombres, los dibujos y los textos; no las reglas. Lo más seguro de editar. |
| Objetivo | Se vuelve la condición para ganar o avanzar y un criterio de aceptación. |
| Controles | El developer programa esas teclas; la prueba automática solo presiona flechas, WASD, Espacio, Enter y clics. |
| Reglas | El corazón del spec y lo que más código genera; cada regla con números se puede comprobar. |
| Puntaje | El tester revisa que suba por eventos y el playtester que haya puntos tras 60 s. |
| Vidas y fin | Sin una forma clara de perder, el juego no se aprueba. |
| Dificultad | Va a la sección Balance del spec; si es imposible desde el inicio, el playtester lo rechaza. |
| Pantallas | La prueba empieza con Enter, Espacio o clic: si el inicio pide otra cosa, no arranca. |
| Estilo | Solo cambia cómo se ve; todo se dibuja con Canvas, sin imágenes. |
| Algo más | Un pedido extra que el planner ubica en el spec; suma código y riesgo. |

Con **✎ texto completo** editas el texto base, que es exactamente lo que recibe la unidad. Al volver a
**☰ por secciones** el texto se reparte otra vez: cada línea `Prefijo: …` abre su sección y lo que no
reconoce queda en la sección donde estaba, así que no se pierde nada. También entiende `Vidas:` y
`Fin:` (van a Vidas y fin) y `Nivel:` (va a Dificultad). Cada modo recuerda la vista que elegiste.

En Libertad creativa solo la idea es obligatoria: lo que dejes vacío lo decide el planner. En Crea un
clásico, las secciones que cambiaste se marcan con **•**.

Las secciones, sus prefijos, los ejemplos y los textos del **?** están en `config/secciones.json`.

### 1 · Libertad creativa

Diseñas tu propio prompt y eliges el equipo. Los cuatro roles base siempre están; los agentes extra de
`config/unit.json` aparecen como casillas (**sonido**, **dificultad**, **artista**, **playtester**…).
Cada agente marcado suma su panel, con su modelo, y una solicitud por vuelta. Si quieres un rol que no
existe, se crea en `config/unit.json` sin tocar el código (ver [Agregar agentes](#agregar-agentes)).

### 2 · Crea un clásico

Eliges un tipo de arcade clásico y liviano, y su plantilla aparece repartida en las secciones del
editor. La plantilla ya genera un juego tal cual; la idea es que cambies el tema, las reglas o los
números en vez de escribir desde cero. Al lado se ve la ficha del tipo: características del género y
equipo. Con **↺ volver a la plantilla** recuperas el texto original. La interfaz no muestra juegos de
ejemplo ni marcas (ver [Propiedad intelectual](#propiedad-intelectual)). Con **◑ diseño visual** eliges
el aspecto del juego con épocas, paletas y reglas arcade (ver [Diseño visual](#diseño-visual)).

En este modo la unidad agrega dos cosas:
- **los agentes de la plantilla:** por ahora todas traen el **playtester**, que juzga si el juego se
  puede jugar;
- **los ganchos de prueba:** le pide al planner que el juego exponga `window.advanceTime(ms)` y
  `window.render_game_to_text()`. Así el tester simula 60 s de juego y el playtester lee el estado. Lo
  controla `test_hooks` en `config/unit.json`: con `auto` se piden en este modo y cuando algún agente
  marcado lee el estado.

#### Cómo se armó la tipificación

No se inventó una clasificación. Se usó la más extendida entre quienes juegan arcades clásicos:
**`catver.ini`**, la lista de categorías que mantiene AntoPISA (progetto-SNAPS) y que usan los
frontends de MAME. La versión 0.289 (agosto de 2026) clasifica 50.368 sets con etiquetas
`Familia / Subtipo`, como `Maze / Collect` o `Shooter / Gallery`.

Para saber qué juegos son famosos en cada categoría se cruzó con **`bestgames.ini`**, del mismo autor,
que pone nota a 3.531 juegos. Por familia, esos juegos se reparten así:

| Familia | Juegos con nota |
|---|---:|
| Disparos (Shooter) | 1.024 |
| Deportes (Sports) | 443 |
| Peleas (Fighter) | 392 |
| Plataformas (Platform) | 351 |
| Puzzle | 303 |
| Laberintos (Maze) | 277 |
| Conducción (Driving) | 204 |
| Preguntas (Quiz) | 143 |
| Pelota y paleta (Ball & Paddle) | 77 |

Dentro de esas familias se eligieron los subtipos **livianos**: caben en un solo archivo HTML con
Canvas 2D, se juegan con teclado o mouse y las partidas duran minutos. Las características de cada tipo
se contrastaron con los artículos de Wikipedia sobre cada género (ver
[Fuentes de la tipificación](#fuentes-de-la-tipificación)).

#### Los 14 tipos

> Los nombres de juegos y empresas de esta documentación son marcas de sus dueños. Se citan solo como
> referencia del género, sin afiliación ni respaldo. La interfaz no los muestra y las plantillas no los
> usan.

| Tipo | Categoría en catver.ini | Clásicos de referencia | Complejidad |
|---|---|---|---|
| Rompe-ladrillos | Ball & Paddle / Breakout | Breakout (Atari, 1976), Super Breakout (Atari, 1978), Arkanoid (Taito, 1986) | baja |
| Invasores en formación | Shooter / Gallery | Space Invaders (Taito, 1978), Galaxian (Namco, 1979), Galaga (Namco, 1981) | media |
| Asteroides con inercia | Shooter / Field | Asteroids (Atari, 1979), Omega Race (Midway, 1981), Robotron: 2084 (Williams, 1982) | media |
| Nave con scroll vertical | Shooter / Flying Vertical | Xevious (Namco, 1983), 1942 (Capcom, 1984), TwinBee (Konami, 1985) | alta |
| Defensa antimisiles | Shooter / Command | Missile Command (Atari, 1980), Liberator (Atari, 1982) | media |
| Tiro al blanco | Shooter / Gun | Duck Hunt (Nintendo, 1984), Operation Wolf (Taito, 1987), Point Blank (Namco, 1994) | baja |
| Corredor que salta | Shooter / Driving Horizontal | Jump Bug (Alpha Denshi, 1981), Moon Patrol (Irem, 1982) | baja |
| Laberinto con persecución | Maze / Collect | Pac-Man (Namco, 1980), Lady Bug (Universal, 1981), Mouse Trap (Exidy, 1981) | alta |
| Cruza el camino | Maze / Cross | Frogger (Konami, 1981) | media |
| Serpiente | Maze / Surround | Blockade (Gremlin, 1976), Dominos (Atari, 1977), Nibbler (Rock-Ola, 1982) | baja |
| Plataformas de una pantalla | Platform / Run Jump | Donkey Kong (Nintendo, 1981), Mario Bros. (Nintendo, 1983), Bubble Bobble (Taito, 1986) | alta |
| Bloques que caen | Puzzle / Drop | Tetris (Atari Games, 1988), Columns (Sega, 1990), Puyo Puyo (Compile, 1991) | media |
| Carretera con tráfico | Driving / Race y Shooter / Driving Vertical | Bump 'n' Jump (Data East, 1982), Spy Hunter (Bally Midway, 1983), Road Fighter (Konami, 1984) | baja |
| Aterrizaje con física | Driving / Landing | Lunar Lander (Atari, 1979) | baja |

La complejidad es para la unidad, no para el jugador: cuántos sistemas tiene que programar bien el
developer (inteligencia de los perseguidores, física, jefes, cadenas). Ojo con un detalle de catver:
llama `Shooter / Gallery` a los disparos fijos como Space Invaders, y `Shooter / Gun` a las galerías
de tiro con pistola.

**Qué quedó fuera y por qué:**
- **Peleas** uno contra uno (`Fighter / Versus`) y **beat 'em ups** (`Fighter / 2.5D`): muchas
  animaciones, golpes con zonas de impacto y dos jugadores. No caben bien en 500 líneas.
- **Carreras en tercera o primera persona** (`Driving / Race (chase view)`, `Driving / 1st Person`) y
  **disparos en primera persona**: piden pseudo-3D.
- **Run and gun** (`Platform / Shooter Scrolling`) y **plataformas con scroll largo**: niveles grandes y
  mucho arte.
- **Deportes** y **preguntas** (`Quiz`): reglas largas o mucho contenido escrito.
- **Para las próximas plantillas:** excavar (`Maze / Digging`: Dig Dug, Mr. Do!), conquistar territorio
  (`Puzzle / Outline`: Qix) y lanzar burbujas (`Puzzle / Toss`: Puzzle Bobble). Son livianos, pero
  piden deformar el terreno, rellenar áreas o una grilla hexagonal.

#### Cómo están escritas las plantillas

- **Las mismas secciones en todas:** idea, tema, objetivo, controles, reglas, puntaje, vidas y fin,
  dificultad, pantallas y estilo. Así el usuario aprende dónde cambiar cada cosa.
- **Números concretos:** tamaño del canvas, velocidades en px/s, tiempos y cómo sube la dificultad.
  El planner los pasa al spec y el tester los puede comprobar.
- **Temas originales:** toman el género y sus mecánicas, no el nombre, los personajes ni el aspecto
  de un juego. Por ejemplo, el laberinto es un ratón de biblioteca que recoge letras perseguido por
  polillas.
- **Sin números firma ni disposiciones icónicas:** puntajes, cantidades, tamaño del área de juego y
  umbrales de vida extra son propios, y los niveles no copian la distribución del original. Por ejemplo,
  en el laberinto los perseguidores siguen el rastro, patrullan una zona o van entre dos lámparas, y
  quedan aturdidos donde están en vez de volver a una caja.
- **Teclas que la prueba automática usa:** flechas, WASD, Espacio, Enter y clics. La pausa va en P
  para que las teclas al azar no detengan el juego.
- **Todas cierran el ciclo:** pantalla de inicio, fin con el puntaje y reintento con Enter o clic.

Las 14 miden entre 1.194 y 1.805 caracteres. El tope del prompt es 3.000, así que queda espacio para
editarlas.

#### Editar o agregar plantillas

Están en `config/clasicos.json`, una por tipo:
- `id`, `nombre`, `familia`, `resumen` y `caracteristicas`: lo que muestra la ficha;
- `catver` y `ejemplos`: documentación interna. No salen en la API ni en la interfaz porque nombran
  marcas; de `catver` solo se muestra la familia genérica (`Ball & Paddle`, `Maze`…);
- `complejidad`: 1 a 3;
- `agentes`: los agentes extra que corren con la plantilla (si falta, `agentes_por_defecto`);
- `plantilla`: el valor de cada sección de `config/secciones.json`; `reglas` es una lista. El texto
  completo se arma con esas secciones, en el mismo orden en el servidor y en el navegador, así una
  plantilla sin tocar llega igual y cuenta como «sin editar».

Si una plantilla está mal escrita se omite, y el aviso sale en la interfaz. También hay aviso si su
nombre, resumen, características o texto nombran una marca de `config/marcas.json`.

#### Opciones en vez de texto: la vista «Rápido»

En «Crea un clásico» la vista por defecto es **⚡ rápido**:
- **Tarjetas de tema:** en las 14 plantillas hay 3 temas y la opción **Propio**, para escribirlo con tus
  palabras. Por ejemplo, la serpiente puede ser un tren de juguete, un ciempiés en un huerto o un dragón
  de papel en una fiesta.
- **Tres selectores:** dificultad (fácil, normal, difícil), ritmo (tranquilo, clásico, frenético) y
  controles.
- **El editor de estilo de siempre** (ver [Diseño visual](#diseño-visual)).

**Ver o editar el prompt completo** abre las 11 secciones. Las opciones escriben las secciones, igual
que el diseño escribe Estilo. Debajo de los selectores se ven los números que salen de la elección.

- **Cómo está hecho:** la plantilla (`plantilla` en `config/clasicos.json`) trae espacios `{parametro}`,
  y `opciones` los llena:
  - `parametros`: de 3 a 5 números (vidas, velocidades, intervalos, aumentos). Cada uno tiene un valor
    por dificultad y, si el ritmo lo afecta, un multiplicador por ritmo (clásico = 1). Por ejemplo, la
    velocidad inicial de las polillas es 3,5, 4,5 o 5,5 casillas/s, y se multiplica por 0,8 en
    tranquilo y por 1,2 en frenético.
  - `controles`: el texto completo de la sección Controles para cada forma de jugar que tenga sentido
    (teclado, mouse, táctil).
  - `temas`: el texto de Tema y de Estilo, y las palabras del tema (`{jugador}`, `{perseguidores}`,
    `{poder}`…). Todos los temas de una plantilla usan esas palabras con el mismo género y número,
    así las reglas siguen bien escritas. Las palabras del tema también van en los criterios, en los
    controles («giran el colibrí») y en las descripciones del estado («lista de los corrales…»). Los
    nombres de los campos del estado no cambian, porque los leen los criterios.
  - `figuras` de cada tema: qué forma dibuja la vista previa del diseño para cada papel de la escena
    (`{"jugador": "oveja", "balsa": "fardo"}`). El primer tema no las necesita: usa las de la escena.
- **Por defecto no cambia nada:** con Normal + Clásico y los primeros controles y tema, el prompt es
  idéntico al de antes. `pruebas/prompts_de_referencia.json` guarda esos 14 textos y la prueba los
  compara letra por letra. Las opciones reemplazan texto de la plantilla, no lo agregan.
- **Edición a mano:** si escribes una sección a mano, las opciones que dependen de ella se marcan
  **personalizado** y ya no la pisan. Nunca se lee el texto de vuelta para reconstruir las opciones:
  solo se compara cada sección con la que arman las opciones elegidas. **↺ volver a las opciones**
  reescribe esas secciones; Estilo queda como está porque es del editor de diseño.
- **Al crear el juego:** la interfaz manda las opciones (`opciones`) y el servidor vuelve a calcular
  qué secciones son a mano. Llena los criterios con los números elegidos y omite los que usan un número
  de una sección escrita a mano (`criterios_omitidos`). Todo queda en `request.json` y en
  `metrics.json`, y las métricas comparan **por dificultad**, **por ritmo** y **por tema**.
- **Propiedad intelectual de los temas:** son propios (por ejemplo, un conejo que recoge zanahorias
  perseguido por comadrejas, o un espantapájaros contra una plaga de langostas). Evitan las figuras ya
  marcadas: bola que come, fantasmas, piezas de 4 bloques, gemas en columnas, plataformas rojas con
  escaleras, y también las que solo dan aviso (ranas al cruzar el camino, gorilas con barriles). Los 22
  temas nuevos (27 de noviembre de 2026) siguen las mismas reglas. La prueba pasa cada combinación por
  `config/marcas.json` y por los parecidos del diseño. El tema propio es texto libre y usa los avisos
  que ya existen.

**Prueba:** `python -m pruebas.probar_plantillas --navegador` recorre las 891 combinaciones de las 14
plantillas (dificultad × ritmo × controles × tema) y verifica:
- que no queden espacios `{…}` sin llenar, ni en el prompt, ni en los criterios, ni en el estado;
- que el prompt no pase de 3.000 caracteres, también con el Estilo del editor de diseño (el más largo
  mide 2.789);
- que no haya marcas ni parecidos con el diseño de fábrica, y que los números tengan sentido;
- que Normal + Clásico dé el prompt de antes;
- que el navegador arme exactamente el mismo prompt que Python.

Sin `--navegador` hace solo la parte de Python.

#### Criterios de aceptación por plantilla

Cada plantilla trae de 6 a 10 **criterios verificables** (`criterios`, 116 en total) y el **estado**
que el juego debe exponer para comprobarlos (`estado`). Por ejemplo, en el laberinto: «hay 3 polillas»,
«las polillas nunca atraviesan una pared», «al recoger todas las letras el nivel pasa a 2».

- **Cómo se verifica cada uno** (`como_verificar`): un campo del JSON que devuelve
  `window.render_game_to_text()` y cuándo mirarlo:

  | `ms` | Cuándo se mira | Ejemplo |
  |---|---|---|
  | `0` | al empezar la partida | `{"campo": "vidas", "ms": 0, "espera": "= 3"}` |
  | un número | tras esos ms de `advanceTime` | `{"campo": "tiempo", "ms": 5000, "espera": "< inicio"}` |
  | `"siempre"` | en todas las fotos de la simulación (cada 5 s) | `{"campo": "perseguidores_en_pared", "ms": "siempre", "espera": "= 0"}` |
  | con `accion` | en otra partida, tras llamar funciones de prueba y avanzar esos ms | `{"campo": "nivel", "accion": "completar_nivel", "ms": 2000, "espera": "= antes + 1"}` |
  | `"codigo"` | lo juzgan el tester y el playtester leyendo el código | `{"campo": "rastro", "ms": "codigo"}` |

  `espera` acepta:
  - `= N`, `<= N`, `> N`… N puede ser `inicio` (el valor al empezar) o `antes` (el valor antes de las
    acciones), con `+ M` o `- M`;
  - `entre A y B`, `existe`, `en a|b` (también `en true` y `en fin`) y `forma L` (3 celdas en L).

  Con `#campo` se cuentan los elementos de una lista; si el juego expone un número, se usa el número.
  Los detalles están en `app/unit/criterios.py`.
- **Funciones de prueba** (`pruebas` en la plantilla): lo que pasa a mitad de partida se mide
  forzándolo. El juego expone funciones en `window.__pruebas`, por ejemplo `completar_nivel()`,
  `inmortal()`, `perder_corales()` o `posar_suave()`. Por cada lista de acciones, el navegador empieza otra
  partida y lee el estado («antes»). Después llama a las funciones, avanza los ms con `advanceTime` sin
  teclas al azar y vuelve a leer el estado. Si el juego no expone una función que el spec pide, el
  criterio falla. Las acciones usan funciones y no teclas, porque con controles táctiles el juego puede
  no escuchar el teclado.
- **Cuántos son automáticos:** 102 de 116 (88 %), con un mínimo del 88 % por plantilla; antes eran 79
  (68 %). Los que quedan para el modelo son los que no se pueden forzar sin reescribir el juego, como el
  rastro de un perseguidor o una cadena de combos.
- **En el spec:** el orquestador le pasa los criterios y el estado al planner, que los copia tal cual
  con su id (`- [vidas-iniciales] …`). Puede agregar otros, pero no quitar ni cambiar ninguno. Si lo
  hace, el orquestador repone los originales y lo anota como traba (`criterio_quitado` o
  `criterio_cambiado`). Al final del spec agrega el contrato del estado.
- **Prueba automática:** si hay criterios, el navegador recarga el juego, lo empieza de cero y lee el
  estado a los 0 ms, cada 5 s y en los momentos que piden los criterios. El código decide los que tienen
  `espera`: pasa, falla o sin dato.
  - «A los 0 ms» se lee unos 0,1 a 0,2 s después de Enter. Espacio solo se pulsa si el juego sigue en la
    pantalla de inicio.
  - Si el juego expone una lista donde el criterio espera una cantidad (`nidos: [...]`), se cuentan sus
    elementos.
- **Tester y playtester:** reciben cada criterio con su resultado automático y reportan pasa o falla
  por cada uno. El playtester lo hace porque tiene la entrada `criterios`.
- **Una falla automática bloquea:** si un criterio que mide el código falla, el tester marca «falla»
  aunque el resto ande, y la unidad da otra vuelta hasta `max_rounds`. El modelo del tester igual se
  llama, para que juzgue los criterios «codigo». Se apaga con `"falla_automatica_bloquea": false` en
  `config/unit.json`; entonces el tester solo lo ve marcado y decide.
- **Métricas:** `metrics.json` guarda `criterios` (total, cumplidos, % y el detalle por criterio) y
  `criterios_por_version`. Para cada criterio manda el resultado automático; si no hay, el del tester;
  si tampoco, el del playtester. La tabla **por plantilla** muestra el promedio en la columna
  **criterios cumplidos**.

**Skills por plantilla** (`skills`): las de `skills/plataforma` que le tocan a cada rol en ese tipo.
En «Crea un clásico» reemplazan a las del rol en `config/unit.json`, y solo cuentan con `use_skills`
encendido.
- **El developer lleva 3:** la de su género (por ejemplo `laberintos-y-cuadricula` o `puzzles-de-caida`),
  `estado-para-pruebas` y una de apoyo.
- **Tope:** ningún rol pasa de unos 3.700 tokens de skills por llamada. `estructura-juego-canvas-un-archivo`
  y `bucle-de-juego-paso-fijo` quedaron solo para «Libertad creativa», porque juntas pasaban de 3.000 tokens.
- **Probadas:** las 22 skills activas pasan `python -m pruebas.probar_skills`, con 169 comprobaciones en el
  navegador: las 13 que usan las plantillas, las 6 de los roles y 3 de los agentes extra. Las 6 de los roles
  se rehicieron con las reglas de las nuevas: sección «Cómo se verifica», código probado y sin nombres de
  personas. Además, la escena de juego se llama `juego`, como en los criterios.
- **Medir los tokens:** con `skills.block_tokens` (ver `resources/opciones-y-criterios.md`).
- **¿Ayudan?** Las métricas tienen la tabla **crea un clásico · con y sin skills**, con aprobadas, vueltas,
  % de criterios automáticos cumplidos, tokens y tiempo. Solo cuenta las corridas medidas con los criterios
  actuales. El primer experimento (27 de noviembre de 2026) alcanzó 5 de 12 corridas antes del límite diario
  de Groq. Es una señal favorable pero no concluyente, y en el plan gratis las skills empujan los pedidos
  por encima de 8.000 tokens por minuto, hacia el modelo de respaldo. `use_skills` sigue apagado por defecto.
- **Siempre, aunque `use_skills` esté apagado:** `estado-para-pruebas` llega al developer en «Crea un clásico»
  (`skills_siempre` en `config/unit.json`, por modo y por rol). Es la que conecta el juego con los criterios.
  Suma ≈1.150 tokens por llamada del developer: entre ≈1.150 y ≈3.450 por corrida, según las vueltas. Con
  `use_skills` encendido se suma a las de la plantilla sin repetirse. `metrics.json` guarda `skills_siempre` y
  la tabla con y sin skills pone esas corridas en una columna aparte, **solo las de siempre**.

**Estado:** el 27 de noviembre de 2026 se corrieron con Groq laberinto, bloques e invasores en Normal con
un tema nuevo, y el laberinto en Difícil. Las cuatro se aprobaron con el 100 % de los criterios de la
plantilla, entre 68 s y 509 s y entre 33.000 y 83.000 tokens; en esos tokens cuenta también lo que se
pasó a Gemini cuando no cabía en el plan gratis de Groq. Las demás plantillas todavía no se corrieron con un
modelo real. La tabla **por plantilla** de las métricas irá diciendo qué tipos le cuestan más a la
unidad.

## Diseño visual

En **Crea un clásico** el editor tiene una tercera vista, **◑ diseño visual**. También se abre con el
enlace de la fila **Estilo** en la vista por secciones. Sirve para elegir el aspecto del juego en alto
nivel, sin escribirlo: lo que eliges se escribe en la sección **Estilo** del prompt y el resto de la
plantilla no cambia.

| Ajuste | Opciones | Qué cambia en el juego |
|---|---|---|
| Época | blanco y negro con franjas · monitor vectorial · 8 bits · 16 bits · neón moderno | La estética general. Cada época limita las técnicas de dibujo y los fondos, y trae sus valores por defecto. |
| Paleta | la de la plantilla y 11 generales; cada color se cambia con un selector | 7 colores con un papel fijo: fondo, escenario, jugador, peligros, premios, disparos y chispas, y textos. Pasan al spec en hex. |
| Dibujo | pixel art · formas · líneas | La técnica con la que el developer dibuja todo. |
| Píxel | 2× · 3× · 4× | El tamaño del bloque del pixel art. |
| Fondo | liso · estrellas · bandas · mosaico · escenario · grilla | La capa de atrás, precalculada. |
| Pantalla | limpia · líneas de barrido · monitor de tubo | Una capa precalculada encima del juego. |
| Efectos | sobrios · clásicos · explosivos | Partículas, «+puntos», sacudidas y pausas cortas. |
| HUD | marquesina · esquinas · panel lateral | Dónde van el puntaje, el récord y las vidas. |
| Letras | arcade · limpias | Mayúsculas monoespaciadas con sombra dura, o sans-serif con contorno. |

Cada tipo trae su perfil: época, paleta, fondo, HUD y efectos que van con su plantilla, y los nombres
de los colores según su mecánica. En el rompe-ladrillos, por ejemplo, los colores se llaman paleta,
ladrillos, cápsulas y pelota. Cada ajuste tiene su **?**, como las secciones.

**Vista previa.** Una escena aproximada del tipo, animada y dibujada con Canvas con lo elegido:
- el pixel art se dibuja en baja resolución, se reduce a los colores de la paleta y se amplía sin
  suavizado;
- en blanco y negro, las franjas tiñen la pantalla según la altura;
- el monitor vectorial dibuja solo contornos con halo.

Toma el tamaño del canvas y algunas cantidades de las reglas del prompt («Canvas de 800×600», «19×15
casillas de 28 px», «4 filas × 9 medusas», «entre 3 y 6 carriles»). Las escenas siguen nuestras
plantillas, no los clásicos: por ejemplo, 2 rocas en vez de 4 refugios, piezas de 3 frascos en L y ramas
sin escaleras. Muestra el estilo; no es el juego. Dibuja las figuras del tema elegido en «Rápido»: el
colibrí y las frutas, la oveja y los fardos, el dragón de papel y las velas.

### Reglas de diseño arcade

Salen de tres lugares, y las tres van al prompt:
- **La época:** son las estéticas del hardware de los arcades: monitores en blanco y negro con franjas
  de celofán (1976–79), vectoriales (1979–83), 8 bits con pocos colores por figura (1980–85), 16 bits
  con sombreado (1986–92) y los homenajes modernos con neón. Cada una trae 3 reglas y, como el
  hardware, limita lo que se puede hacer: un monitor vectorial no tiene rellenos.
- **El tipo:** 2 reglas del género por tipo. Por ejemplo, en el rompe-ladrillos «la pelota es lo más
  brillante», y en la nave con scroll «las balas enemigas son lo de más contraste».
- **Las de siempre**, tomadas de las skills `arte-con-codigo` y `ui-hud-y-accesibilidad`:
  - el jugador resalta;
  - peligros y premios se distinguen también por la forma;
  - el fondo no compite;
  - nunca más de 3 destellos por segundo;
  - figuras propias.

La paleta se revisa en vivo, y con **arreglar** se corrige el color:

| Chequeo | Cómo se mide | Mínimo |
|---|---|---|
| Jugador, peligros, premios y disparos se ven | contraste WCAG 2 contra el fondo | 3:1 |
| Los textos se leen | contraste WCAG 2 contra el fondo | 4,5:1 |
| El fondo no compite | luminosidad ≤ 30 %, o saturación ≤ 35 % con luminosidad ≤ 55 % | — |
| El jugador tiene un color propio | distancia RGB a peligros y premios | 70 |
| Peligros y premios no se confunden | distancia RGB, también simulando deuteranopía y protanopía (Machado y otros, 2009) | 60 |
| Fondo negro (vectorial) o casi negro (neón) | luminosidad ≤ 6 % o ≤ 12 % | — |

Los umbrales están en `chequeos` de `config/diseno.json`.

**Parecidos.** Algunas combinaciones acercan el juego al aspecto de un clásico concreto. Hay de dos
clases:

| Clase | Ejemplos | Dónde avisa | Arreglar |
|---|---|---|---|
| De diseño: época, colores, o colores con palabras | asteroides o aterrizaje en vectorial · rompe-ladrillos o invasores en blanco y negro · laberinto con pasillos negros, paredes azules y jugador amarillo · cruzar el camino con jugador verde · plataformas rojas con escaleras · bloques en 16 bits con gemas en columnas de 3 | en rojo, en los chequeos del diseño | pasa a la siguiente época sin parecidos, o cambia hasta 2 de los colores señalados (el fondo, al final) |
| De lo escrito: palabras del tema o las reglas | perseguidores con forma de fantasma o un jugador que es una bola que come · piezas de 4 bloques | debajo del editor, en todas las vistas | cambiar el texto |

Si el usuario deja un parecido activo, **el juego se puede jugar en privado, pero no publicar**:
- el servidor los vuelve a calcular con lo que de verdad se envía (`app/diseno.py` → `parecidos`) y los
  guarda en `request.json`;
- el reviewer los recibe en su mensaje: no reprueba solo por eso, pero revisa con más cuidado figuras,
  colores y disposición;
- `metrics.json` marca `propiedad_intelectual.publicable: false`, con el motivo, y la galería, cuando
  exista, solo debe aceptar juegos con `true`. Una marca en el juego final también lo deja en `false`
  (ver [Propiedad intelectual](#propiedad-intelectual)).

Los **avisos por tema** son más suaves y no bloquean: una rana en cruzar el camino, o un gorila con
barriles en plataformas. Salen debajo del editor y el reviewer también los ve. En el laberinto, además,
una regla del tipo pide figuras del tema y nada de bolas que comen ni fantasmas.

**También en la biblia y en el juego.** Los parecidos de lo escrito se buscan, además del prompt, en lo
que escriben los agentes (`app/diseno.py` → `parecidos_agregados`):
- **la biblia de lore**, apenas la escribe el lorista. Si trae uno, se le pide una vez que lo cambie por
  algo propio (otro animal, un objeto o un vehículo) y se vuelve a revisar. Si sigue igual, el juego queda
  para jugar en privado (motivo `parecido en la biblia (…)`). La biblia que el usuario revisó y editó no se
  reescribe, pero cuenta igual;
- **la versión final del juego**: el texto visible y también las cadenas, los nombres de variables y los
  comentarios del código (`colorRana` se lee «color rana»). Si aparece, el tester lo anota como
  **ADVERTENCIA DE PARECIDO** para el reviewer y el juego queda en privado (motivo `parecido en el juego (…)`).

Se buscan palabras completas («rana», no «Verdirrana») y no cuentan las negadas («sin ranas», «ni
fantasmas»). Ahí también bloquean los avisos, porque el usuario no los vio en el editor; si el parecido ya
estaba en el prompt, cuenta allí y no se repite.

Ni la interfaz ni el texto del prompt nombran juegos: los de referencia de cada época están en
`referencias`, que es documentación y no sale por la API (ver [Propiedad intelectual](#propiedad-intelectual)).

### Cómo llega a la unidad

- Al cambiar un ajuste se reescribe la sección Estilo, con unos 900 a 1.100 caracteres. Abajo se ve el
  texto y cómo queda el prompt contra el tope de 3.000. El laberinto, la plantilla más larga, queda en
  unos 2.760.
- Si escribes Estilo a mano, el diseño avisa y no lo pisa hasta que cambies algo o pulses **aplicar**.
- **↺ volver a la plantilla** también olvida el diseño de ese tipo.
- El diseño se guarda en el navegador, uno por tipo.
- Si la sección Estilo es exactamente la que armó el diseño, la corrida guarda los ajustes en
  `request.json` (`diseno`). Así se podrá comparar más adelante qué épocas le cuestan más a la unidad.
  Si queda un parecido de diseño activo, `diseno.parecido_activo` es `true`; la lista de parecidos,
  también los de lo escrito, va en `parecidos`.

### Editar el diseño

Todo está en `config/diseno.json`, sin tocar el código:
- `epocas`: texto para el prompt, reglas, técnicas y fondos permitidos, y valores por defecto.
- `paletas`: 7 colores `#rrggbb`. Las que tienen `tipo` son las de esa plantilla.
- `opciones`: cada ajuste con su ayuda y el texto de cada valor para el prompt.
- `tipos`: el perfil de cada tipo:
  - época y paleta por defecto;
  - `lienzo`, el canvas de la vista previa si las reglas no lo dicen;
  - nombres de los colores y variantes de tono, por ejemplo un color por fila de ladrillos;
  - franjas para la época en blanco y negro;
  - reglas;
  - parecidos: `epoca`, `colores` (papel → familia de color) y `texto` (palabras; basta una, o una de
    cada grupo si es una lista de listas). Se cumplen si se cumplen todas las condiciones que tiene.
    Con `"bloquea": false` es un aviso amable que no impide publicar.

`app/diseno.py` lo valida igual que las plantillas: lo mal escrito se corrige o se omite, y el aviso
sale en la interfaz. Un tipo nuevo de `config/clasicos.json` sin perfil usa uno genérico y una escena
genérica.

**Estado:** probado en la interfaz con Edge sin ventana: los 14 tipos y las 5 épocas, sin errores de
consola, y el **arreglar** de los parecidos de época, de colores y de colores con palabras. Una corrida
con el proveedor demo guardó los parecidos en `request.json`, los pasó al reviewer y marcó
`publicable: false`. Todavía no se corrió con un modelo real. Falta ver si el planner pasa la paleta y
las reglas al spec, y si el developer las respeta.

## Lore desde tus historias

En los dos modos, debajo del editor, el panel **📖 Lore desde tus cuentos o historias** permite subir
textos `.txt`, `.md`, `.pdf` o `.docx`, o pegarlos, hasta unos 60.000 caracteres en total (unas 25
páginas). Si se pasa, se rechaza con un mensaje claro.
- Los `.txt` y `.md` se leen en el navegador.
- Los `.pdf` y `.docx` (hasta 10 MB) los lee el servidor con `pypdf` y `python-docx`, en
  `POST /api/lore/leer`, y devuelve solo el texto. El archivo no se guarda.
- Un PDF escaneado, con contraseña o dañado da un mensaje que pide copiar y pegar el texto.

- **El lorista** (`lorista` en `config/unit.json`, agente extra de tipo notas con `after: "inicio"`,
  antes del planner) lee los textos y escribe una **biblia de lore** de hasta 1.500 caracteres: mundo,
  tono, lugares, personajes, objetos, conflicto, nombres propios inventados y una historia corta.
  - Si el texto es largo, lo resume por partes de 12.000 caracteres y después junta las notas.
  - Su prompt está en `app/prompts/lorista.md` y la lógica, en `app/lore.py`.
- **Antes de crear el juego:**
  - el panel muestra cuántos tokens extra gastará el lorista (lo calcula `POST /api/lore/estimar`);
  - **✦ crear la biblia de lore** la escribe con `POST /api/lore`;
  - el usuario la lee y la puede editar. Si no la crea, el lorista la escribe al empezar la corrida.
- **En la corrida:** la biblia llega al planner como sección aparte, fuera del tope de 3.000
  caracteres del prompt. Cambia el título, el tema, los nombres, los textos y una pantalla corta de
  historia; no cambia la mecánica ni los números de la plantilla. Queda en `runs/<id>/biblia.md`.
- **Criterios del lore:** con biblia, el orquestador agrega 2 criterios automáticos que mide el código en
  el texto que ve el jugador, en los dos modos. Van al spec con su id, cuentan en el % de criterios cumplidos
  y, si fallan, el tester marca falla, como los de la plantilla:
  - `lore-nombres`: aparecen todos los nombres de la línea «Nombres:» de la biblia;
  - `lore-historia`: hay pantalla de historia; el texto visible usa al menos 3 palabras de la línea
    «Historia:» (de 5 letras o más, sin contar los nombres).
- **En la revisión:** el reviewer también recibe la biblia (≈400 tokens más por llamada) y juzga si el
  juego la respeta: título, nombres, lugares, tono y pantalla de historia. Si la ignora o la contradice,
  lo pone en sus problemas y baja la fidelidad al spec, sin pedir cambios de mecánica ni números.
- **Privacidad:** los textos se guardan solo en `runs/<id>/lore/` (runs/ no va a git) y no entran en
  `request.json` ni en `metrics.json`. A los demás agentes les llega solo la biblia.
- **Propiedad intelectual:** es el riesgo más grande, porque alguien puede subir un libro con derechos.
  - Una casilla dice «el texto es mío, es de dominio público o tengo permiso». Sin ella, el juego
    queda para jugar en privado (motivo `lore subido sin confirmar derechos`).
  - Al subir sale el aviso: «Si el texto no es tuyo, el juego se puede jugar en privado, pero no
    publicar».
  - El lorista resume con sus palabras e inventa los nombres, y la biblia pasa por el filtro de marcas.
  - En «Crea un clásico», si la biblia trae una figura parecida al clásico de la plantilla (una rana en
    cruza el camino), se le pide al lorista una vez que la cambie; el panel de lore lo dice (ver
    [Diseño visual](#diseño-visual)).
  - El tester compara el texto visible del juego con los textos subidos. Si comparten **10 o más
    palabras seguidas**, lo anota como **ADVERTENCIA DE COPIA** para el reviewer y el juego no es
    publicable (motivo `el juego copia frases del texto subido`).

**Estado:** probado con Groq el 27 de noviembre de 2026, con «El renacuajo paseador» de Rafael Pombo (dominio
público). La biblia llegó al juego: título propio, pantalla de historia y los nombres inventados. El lorista
gastó unos 1.400 tokens. Cuando el prompt pidió copiar un verso, el planner se negó y no hubo nada que
detectar. Con una frase propia del usuario que el prompt pedía mostrar tal cual, el chequeo encontró la copia
y el juego quedó no publicable.

**Reevaluación** (28 de noviembre de 2026): `python -m pruebas.reevaluar <ids>` (o `--gemini`, `--todas`) vuelve
a evaluar corridas guardadas con las reglas de hoy, sin llamar a ningún modelo: parecidos en la biblia y en el
código, criterios del lore y si se puede publicar. Con `--guardar` lo anota en `metrics.json` y deja lo de antes
en `reevaluacion.antes`. La corrida de Gemini con la fábula pasó a no publicable («Color rana» e «iconos de rana»
en los comentarios) y falla los 2 criterios del lore (1 de 4 nombres, sin historia); las otras 3 de Gemini
siguen publicables.

## Proveedores y modelos

| Variable en `.env` | Proveedor | Nota |
|---|---|---|
| `GROQ_API_KEY` | Groq | Principal en la Fase 0. Rápido; límite de 8.000 tokens por minuto por modelo. |
| `GEMINI_API_KEY` | Google Gemini | Respaldo para las solicitudes que no caben en Groq. |
| `OPENROUTER_API_KEY` | OpenRouter | Opcional. Solo lista modelos gratis (`:free` o precio 0). |
| `ANTHROPIC_API_KEY` | Anthropic | **De pago**, opcional: Opus, Sonnet y Haiku 5.5 con la API nativa y caché de prompts. |
| `OPENAI_API_KEY` | OpenAI | **De pago**, opcional: los modelos de la cuenta, leídos de la API. |

Todos menos Anthropic pasan por el mismo cliente genérico (`app/models/openai_compat.py`), configurado en
`config/providers.json`: URL, espacio mínimo entre solicitudes y filtros de modelos. Para sumar otro
proveedor compatible basta con agregar una entrada ahí. Anthropic tiene su propio cliente
(`app/models/anthropic_client.py`), con la API nativa de Messages.

Modelos recomendados con el plan gratis de Groq, que ya vienen elegidos:

| Rol | Modelo | Por qué |
|---|---|---|
| planner | `openai/gpt-oss-120b` | Es el más capaz; diseña mejor las reglas y el balance. |
| developer | `openai/gpt-oss-120b` | Escribe el código más completo y con menos errores. |
| tester | `openai/gpt-oss-20b` | Es rápido, alcanza para revisar el código y cuida la cuota del 120b. |
| reviewer | `qwen/qwen3.8-27b` | Al ser de otra familia, opina sin heredar los sesgos del developer. |

Límites de los planes gratis:
- **429** (demasiadas solicitudes): se espera y se reintenta hasta 4 veces. El límite diario no se
  reintenta y corta la corrida con un mensaje claro.
- **413 de Groq:** Groq rechaza toda solicitud en la que lo que el modelo lee más lo que va a escribir
  supere 8.000 tokens. Pasa al corregir un juego mediano, porque el developer tiene que leer el spec y
  todo el código. Esa solicitud se repite con `fallback_model` de `config/unit.json` (hoy
  `gemini:gemini-3.5-flash`). Queda registrada como traba `too_large` y en `metrics.json` (`fallbacks`).
- **Modelos chicos:** `allam-2-7b` tiene 4.096 tokens de contexto en total. No alcanza para un juego.
- **Gemini (nov. 2026):** los modelos 2.5 ya no están disponibles para claves nuevas y los Pro no
  entran en el plan gratis. Responden 3.5 Flash, 3.5 Flash Lite, 3.7 Flash y 3.8 Flash.
  - **Gemini 3.x razona** y deja el razonamiento fuera de `completion_tokens`, aunque lo cobra. Desde el
    27 de noviembre de 2026 la diferencia con `total_tokens` cuenta como salida. Las corridas anteriores
    con Gemini marcan menos tokens de salida que los que gastaron.
  - **Respuestas cortadas:** el razonamiento puede gastar casi todo `max_tokens` y cortar la respuesta.
    El developer ya pedía continuar; ahora el planner también, porque un spec cortado llegaba al
    developer sin reglas ni puntaje.
  - **Cupo:** 20 pedidos por día y por modelo en el plan gratis (`gemini-3.8-flash`, según el 429 del 28 de
    noviembre de 2026); se renueva hacia las 3 a. m. de Bogotá. Los pedidos que fallan con 503 también cuentan.
  - **Herramientas:** aceptan `tools` y mandan su firma de razonamiento en `extra_content`, que el cliente
    devuelve tal cual (ver [Skills bajo demanda](#skills-bajo-demanda)).

### Proveedores de pago: Anthropic y OpenAI

Sirven para medir con modelos de pago. **Ningún valor por defecto los usa**: solo cuestan si eliges uno de sus modelos en
la interfaz o el perfil `anthropic` u `openai` de los experimentos (que además piden `--confirmar` y tienen tope). Las
claves van solo en `.env` (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`); `.env.example` trae solo los nombres. Nunca se
escriben en logs, métricas ni mensajes.

**Anthropic** (`app/models/anthropic_client.py`, SDK oficial `anthropic`): la API nativa de Messages, no la capa
compatible con OpenAI, para poder usar la caché de prompts. Los modelos son `claude-opus-5-5`, `claude-sonnet-5-5` y
`claude-haiku-5-5` (lista fija en `config/providers.json`). El orquestador sigue hablando en el formato de Chat
Completions y el cliente lo traduce:
- **Streaming** y continuación: `stop_reason: max_tokens` llega como respuesta cortada y el orquestador pide continuar.
- **Herramientas:** `leer_skill` en el formato de Anthropic (`name`, `description`, `input_schema`). En la ronda siguiente
  se devuelven tal cual los bloques de la respuesta, con el razonamiento y su firma, como pide la API.
- **Imágenes:** las capturas del juez final van como bloques `image` en base64.
- **Sin temperatura:** los modelos 5.5 no aceptan `temperature` (400), así que no se manda; por eso, con Claude las
  versiones en paralelo no varían la temperatura. El `reasoning_effort` del rol (low, medium) va en
  `output_config.effort`; el razonamiento es el adaptativo de cada modelo.
- **Errores:** 429 (con su `retry-after`), 500, 503 y 529 (sobrecarga, también en mitad del stream) se reintentan desde
  el orquestador; el SDK no reintenta solo. Con `--sin-reintentos-503`, un 529 corta como un 503. Un rechazo
  (`refusal`) no se reintenta; con `respaldo_por_rechazo` (encendido para Opus y Sonnet) la API lo repite ella misma
  con otro modelo, y si no acepta ese parámetro se sigue sin él.
- **Caché de prompts** (`cache_control`, 5 minutos). El orquestador marca qué parte de cada pedido es estable, sin
  cambiar el texto:
  1. el prompt de sistema: las instrucciones del rol y sus skills; lo que cambia en cada vuelta, como el formato de los
     parches, va después y sin marca;
  2. el principio del primer mensaje: el spec, que el developer, el tester y el reviewer reciben igual en cada vuelta;
     en la vuelta del esqueleto, también el esqueleto;
  3. el final del pedido, solo si es probable que se relea: con herramientas (rondas de `leer_skill`) o en una
     continuación o un reintento. En un pedido suelto esa marca solo pagaría la escritura (1,25×): en la prueba con la
     API simulada, marcar siempre el final salía más caro que no usar caché.

  Así, desde la vuelta 2 el developer lee de la caché su sistema y el spec, y en un experimento cada rol relee su prompt
  de sistema en la corrida siguiente si pasaron menos de 5 minutos. `"cache": false` en `config/providers.json` la apaga.

**OpenAI** (`openai_compat`, `https://api.openai.com/v1`): la lista de modelos se lee de la API cuando hay clave (sin
clave, vacía; no hay nombres inventados) y `exclude` quita los que no son de chat. Con `max_tokens_param:
max_completion_tokens` y `optional_params: [temperature]`: si un modelo rechaza la temperatura, se repite sin ella.
Cuenta aparte los tokens de razonamiento y los leídos de su caché si la API los informa. Herramientas e imágenes, como
con los demás proveedores. Un 429 por falta de saldo no se reintenta.

**Precios y costo real.** Los precios están en `precios` de cada proveedor en `config/providers.json`, con fuente y
fecha, en US$ por millón de tokens:

| Modelo | Entrada | Salida | Lectura de caché | Escritura de caché |
|---|---:|---:|---:|---:|
| Claude Opus 5.5 | 4 | 20 | 0,20 | 5 (1,25×) |
| Claude Sonnet 5.5 | 2 | 10 | 0,10 | 2,50 (1,25×) |
| Claude Haiku 5.5 (pedidos de hasta 100.000 tokens) | 0,10 | 0,50 | 0,01 (0,1×) | 0,125 (1,25×) |
| GPT-6 Sol (por verificar) | 2 | 10 | — | — |
| GPT-6 Luna (por verificar) | 0,10 | 0,50 | — | — |

La escritura en caché (1,25× la entrada) sale de la guía de caché de Anthropic; la lectura de Haiku (0,1×) es la regla
general de esa guía, y Haiku sobre 100.000 tokens cuesta US$0,50 / 2,50. Los de OpenAI salen de notas de prensa de
septiembre de 2026 y valen para los modelos cuyo id calza con `gpt-6*sol*` o `gpt-6*luna*`; la lectura de su caché se
cobra como entrada (por lo alto). `app/precios.py` calcula el costo de cada pedido con su caché, y `metrics.json` guarda:
- `costo_real_usd` y `costo_real` (total, por rol, si quedó algún modelo sin precio y qué precios están por verificar).
  Los proveedores con plan gratis (Groq, Gemini, OpenRouter) no tienen precio y su corrida queda sin costo real;
- `tokens_detalle`: entrada sin caché, escritura y lectura de caché, salida y razonamiento, por separado. Por rol,
  `tokens.<rol>` suma `cache_write`, `cache_read` y `reasoning` si el proveedor los informa. `tokens_total` sigue siendo
  toda la entrada más la salida, comparable con las corridas de antes;
- el **costo equivalente con Claude** (`claude_cost_usd_est`) sigue igual.

La pestaña de métricas muestra el **costo real por corrida** y, en la tabla **por método**, el **costo real promedio** y
el **costo por juego aprobado** (todo lo gastado, aprobadas o no, dividido por las aprobadas), con las corridas de
proveedores de pago. En la tabla de corridas, la celda del costo agrega «real US$…» con el detalle de la caché.

**Perfiles y tope de gasto** (`pruebas/perfiles.py`, en `experimento_metodos.py` y `experimento_skills.py`):
- `--perfil anthropic`: planner `claude-opus-5-5`, developer `claude-sonnet-5-5`, y tester, reviewer y playtester
  `claude-haiku-5-5` (los `claude_reference` de `config/unit.json`); con la cascada, el barato es Haiku.
- `--perfil openai`: lee los modelos de la cuenta y usa los que tienen precio: el más caro (Sol) para planner y developer
  y el más barato (Luna) para el resto y la cascada. Sin clave, o si la cuenta no tiene ninguno con precio, lo dice y no
  corre.
- `--tope` (US$, por defecto 25): antes de arrancar, el plan imprime las corridas, los tokens y el costo estimados y no
  arranca si el estimado pasa el tope (ni con `--confirmar`). Durante el experimento suma el costo real de cada corrida y
  se detiene al llegar al tope; la corrida en curso se corta ahí (estado `budget`). También comprueba que estén las
  claves antes de arrancar y se detiene si un proveedor se queda sin saldo o sobrecargado.
- `experimento_skills.py` ahora acepta `--repeticiones`.

El experimento completo con Anthropic (no se corrió; lo confirma Daniel):

```powershell
# 5 métodos × 3 plantillas × 3 repeticiones = 45 corridas · estimado ≈1,88 M de tokens, ≈US$5,91
python -m pruebas.experimento_metodos --perfil anthropic `
  --metodos completo,un_developer,juez_final,eficiente,investigacion `
  --plantillas laberinto,invasores,bloques-que-caen --repeticiones 3 --tope 15 --confirmar

# 3 modos de skills × 3 plantillas × 3 repeticiones = 27 corridas · estimado ≈1,84 M de tokens, ≈US$5,96
python -m pruebas.experimento_skills --perfil anthropic --modos mixto,fijas,ninguna `
  --plantillas laberinto,invasores,bloques-que-caen --repeticiones 3 --tope 10 --confirmar
```

Sin `--confirmar` solo imprimen el plan. El estimado sale de corridas con otros modelos (todavía no hay corridas con
Claude) y no descuenta la caché; Claude razona siempre y ese razonamiento se cobra como salida, así que el costo real
puede ser distinto. Con `--tope 15` y `--tope 10`, los dos juntos nunca pasan de US$25.

**Pruebas:** `python -m pruebas.probar_proveedores` (sin claves ni red, ≈5 min; `--rapido` sin corridas) prueba los dos
proveedores con respuestas simuladas de cada API, en SSE como las de verdad: el pedido, streaming, herramientas (con el
razonamiento devuelto), caché, imágenes, errores 429, 503 y 529 (también en mitad del stream), rechazos, el costo real
contra la cuenta a mano y los perfiles con el tope; con corridas del orquestador que responden como el demo. La API
simulada de Anthropic rechaza lo que rechaza la de verdad (temperature, más de 4 marcas de caché, un pedido que termina
en el asistente, herramientas sin el razonamiento que las precedió) y simula la caché. Hoy pasa **87 de 87**, y
`probar_mejoras` (113 de 113), `probar_metodos` (109 de 109) y `probar_arreglos` (56 de 56) siguen igual: con los demás
proveedores el pedido es el de siempre. `python -m pruebas.humo_proveedores` hace una sola llamada real por proveedor
con el modelo más barato y unos 100 tokens, solo si su clave está en `.env`; hoy no hay ninguna de las dos, así que no
llamó a nada.

## Qué hace cada rol

- **Orquestador** (código, sin LLM): recorre el grafo y aplica las reglas de paso. Si el tester falla,
  vuelve al developer sin pasar por el reviewer. Si el reviewer no aprueba (puntaje menor a 7), vuelve
  con sus instrucciones. También controla el presupuesto: `max_tokens_per_run` en `config/unit.json`
  (0 = sin límite).
- **Planner + game designer**: escribe el spec con mecánicas, balance numérico y criterios de aceptación.
- **Developer**: escribe el HTML completo. Si la respuesta se corta por largo, se le pide continuar.
- **Tester**, en dos partes:
  1. Código: chequeos estáticos (canvas, archivo completo, sin recursos externos ni localStorage,
     `node --check`) y una corrida en Edge o Chrome sin interfaz. Abre el juego, lo arranca, juega 4 s
     en tiempo real con teclas al azar, junta los errores de consola y toma una captura.
     Si el juego expone `window.advanceTime(ms)`, simula además 60 s de juego en pasos fijos, sin
     esperarlos, con teclas al azar. Si expone `window.render_game_to_text()`, guarda el estado en texto
     antes y después. Si el spec pide esos ganchos y faltan, el juego vuelve al developer.
     Los segundos se configuran en `browser_check` (`config/unit.json`).
  2. Modelo: solo si el código no encontró fallas, revisa el código contra los criterios.
- **Reviewer**: decide si se aprueba, con un puntaje de 0 a 10. Recibe también el estado en texto
  (`render_game_to_text`) tomado durante la prueba automática.

### Revisión con evidencia

Con `gemini-3.5-flash-lite`, el reviewer y el playtester ponían 9 o 10 con respuestas de una línea. Ahora
cada punto de su rúbrica lleva una cita (`app/unit/evidencia.py`):
- **reviewer:** fidelidad, jugabilidad, claridad, código y, si hay biblia, lore. Cita una línea del código
  o del estado;
- **playtester:** avance, dificultad, coherencia y ciclo. Cita una línea del estado o del reporte, porque
  no lee el código.

La respuesta trae `"rubrica": [{"punto", "puntos" o "cumple", "evidencia", "juicio"}]`. El código comprueba
que cada cita esté de verdad en lo que el agente recibió: ignora mayúsculas, espacios, comillas, un «línea
123:» delante y los «…». Una descripción («maneja bien las vidas») o una cita de menos de 8 caracteres no
cuentan.

Si falta la cita de algún punto, o la respuesta no es JSON, el orquestador lo trata como **revisión
incompleta** y se la pide otra vez, una sola vez, con la respuesta anterior y los puntos que faltan:
- si la segunda tampoco la trae, se usa igual y queda la traba `revision_incompleta`. El developer no puede
  arreglar una revisión floja;
- `metrics.json` guarda `evidencia`: revisiones, cuántas se pidieron otra vez y cuántas quedaron incompletas;
- los agentes extra que agregues a `config/unit.json` no la piden.

**Comparar modelos de reviewer:** `python -m pruebas.revisar <id> --modelo proveedor:modelo` llama solo al
reviewer sobre una corrida guardada, con el mismo spec, código, reporte, estado y biblia (1 o 2
solicitudes). Deja el resultado en `runs/<id>/revisiones/` y no toca la corrida.

**Prueba** (28 de noviembre de 2026), con el juego de la fábula (1 de 4 nombres de la biblia, sin pantalla
de historia):

| Reviewer | Veredicto | Lore | Salida | Tiempo |
|---|---|---|---:|---:|
| `gemini-3.5-flash-lite` | aprobado, 10/10, sin problemas | «nombres integrados correctamente»: no lo ve | 355 tokens | 3 s |
| `gemini-3.8-flash` | aprobado, 9/10, sin problemas | «podría mencionar más a Roedorio o Doña Mascota»: lo ve a medias, como sugerencia | 711 tokens | 145 s |

Los dos citaron líneas reales a la primera. La evidencia obliga a mirar el código, pero no a juzgar: el lore
incompleto lo frenan los criterios `lore-nombres` y `lore-historia`, que mide el código antes del reviewer.

Los prompts de cada rol están en `app/prompts/*.md` y se pueden editar sin reiniciar.

## Métodos de desarrollo

El usuario elige **cómo trabaja la unidad** para cada juego, y la unidad mide qué método es más eficiente en
**tokens por juego aprobado**. La base es `resources/mejoras-segun-la-academia.md`: hacer un juego es una tarea
secuencial, y la investigación dice que repartirla entre muchos agentes suele gastar más sin mejorar el resultado.
Los métodos son la forma de medirlo con nuestros datos.

Cada método es una combinación de 6 interruptores, en `config/metodos.json`, más 5 mejoras opcionales apagadas salvo en
«Investigación completa» (cascada, versiones en paralelo, notas en paralelo, una vuelta más tras el juez y criterios
generales: ver [Mejoras opcionales](#mejoras-opcionales)):

| Interruptor | Valores | Qué cambia |
|---|---|---|
| `planner` | `si` · `no` | Con `no`, en Crea un clásico el spec lo arma el orquestador con la plantilla y sus opciones (las secciones, los criterios y el contrato del estado), sin llamar a ningún modelo. En Libertad creativa no hay plantilla: el developer escribe primero un plan corto (título, reglas con números y de 5 a 8 criterios) y luego el código, en la misma llamada; el plan queda como `spec.md`. |
| `jueces` | `cada_vuelta` · `al_final` · `ninguno` | `cada_vuelta`: como hasta hoy, el modelo del tester, el reviewer y los filtros (el playtester) juzgan cada versión que pasa el código. `al_final`: el reviewer y los filtros juzgan **una sola vez**, cuando el código ya pasó sus criterios automáticos, y su veredicto es el final. `ninguno`: aprueba el verificador de código. Fuera de `cada_vuelta`, el tester es solo el verificador de código: no llama a su modelo. |
| `retroalimentacion` | `completa` · `precisa` | `precisa`: al fallar una vuelta, el developer recibe solo lo que falló (los criterios con lo que midió el navegador, los errores de consola, los bugs o lo que dijo el juez) y la parte del código implicada, sin el spec. Con `archivo_completo` recibe también el código entero, porque tiene que devolverlo. |
| `ediciones` | `archivo_completo` · `parches` | `parches`: desde la vuelta 2, el developer manda bloques de buscar y reemplazar. Si un parche no aplica, se le pide **una vez** el archivo completo. |
| `base` | `desde_cero` · `esqueleto` | `esqueleto`: en Crea un clásico, el developer recibe el esqueleto de la plantilla con los números de las opciones ya puestos y lo adapta con parches desde la vuelta 1. En Libertad creativa no hay plantilla: siempre `desde_cero`. Ver [Esqueletos y biblioteca de arreglos](#esqueletos-y-biblioteca-de-arreglos). |
| `biblioteca` | `no` · `si` | `si`: cuando falla un criterio automático o hay un error de consola, la retroalimentación trae hasta 3 arreglos que ya funcionaron en otras corridas (`config/arreglos.jsonl`). Los arreglos se guardan con cualquier método (se apaga con `guardar_arreglos` en `config/unit.json`). |

Los métodos que vienen:

| Método | planner | jueces | retroalimentación | ediciones | base | biblioteca | Quién trabaja |
|---|---|---|---|---|---|---|---|
| **Completo** (por defecto) | sí | en cada vuelta | completa | archivo completo | desde cero | no | todos, como hasta hoy |
| **Un solo developer** | no | ninguno | precisa | parches | esqueleto | no | el developer y el verificador de código |
| **Developer + juez final** | no | al final, solo el reviewer | precisa | parches | esqueleto | no | el developer, el verificador y el reviewer, que mira capturas del juego |
| **Eficiente** | no en Crea un clásico, sí en Libertad creativa | al final | precisa | parches | esqueleto | sí | el reviewer y el playtester juzgan una vez, al final |
| **Investigación completa** | no en Crea un clásico, sí en Libertad creativa | al final, con una vuelta más | precisa | parches | esqueleto | sí | como Eficiente, más cascada, 2 versiones en paralelo, notas en paralelo y criterios generales (ver [Mejoras opcionales](#mejoras-opcionales)) |
| **Personalizado** | a mano | a mano | a mano | a mano | a mano | a mano | lo que digan los interruptores |

**El método por defecto sigue siendo «Completo»**, el comportamiento de siempre: con él, los pedidos de cada rol
son los mismos de antes. Se cambia con `por_defecto` en `config/metodos.json`.

### Cómo funciona cada pieza

- **Spec de la plantilla** (sin planner, Crea un clásico): cada sección del prompt va como un título del spec (Idea,
  Tema, Objetivo, Controles, Reglas…), y después la estructura técnica con los ganchos de prueba, los criterios de
  la plantilla y del lore con su id y el contrato del estado. Con lore, la biblia va en una sección propia. Mide
  unas 70 líneas en el laberinto.
- **Jueces al final:** los filtros que van tras el developer y tras el tester, el reviewer y los filtros tras el
  reviewer juzgan en ese orden, una vez. El primero que no aprueba termina la corrida sin aprobar
  (traba `veredicto_final`).
- **Capturas para el juez:** con jueces al final, el reviewer recibe 2 capturas de la prueba automática (durante la
  partida y al final de la simulación) si su modelo acepta imágenes (`imagenes.modelos` en `config/metodos.json`:
  Gemini, Llama 4 en Groq, el demo). Si no, juzga con el estado en texto, como siempre. Si el modelo rechaza la
  imagen, la corrida sigue sin ella (traba `juez_sin_imagenes`). Cada imagen cuesta unos 260 tokens.
- **La parte del código implicada** (`app/unit/retro.py`) se busca por nombres: los campos del estado y las
  funciones de prueba de cada criterio que falló (`vidas`, `completar_nivel`…), los identificadores de los errores
  («dibujarNave is not defined») y los nombres de código que citan los problemas. De cada nombre van hasta 4
  apariciones, primero donde se define, con 3 líneas de contexto o la función entera, y nunca más de 150 líneas.
  Si no encuentra nada, va el código completo. En la prueba, con el juego del demo, van 43 de sus 207 líneas.
- **Parches** (`app/unit/parches.py`): el formato es `<<<<<<< BUSCAR` … `=======` … `>>>>>>> REEMPLAZAR`. Cada
  BUSCAR tiene que aparecer una sola vez; si no está tal cual, se prueba sin los espacios del final y sin números
  de línea copiados de los fragmentos. Si un bloque no aplica, no se aplica ninguno. Si el developer manda el
  archivo completo en vez de parches, se usa tal cual.

### En la interfaz

- **Selector «Método de desarrollo»**, debajo del equipo y antes de **▶ crear juego**, en los dos modos: una
  tarjeta por método con su línea de explicación. En **avanzado** están los 6 interruptores, con su ayuda al pasar
  el mouse; si mueves uno, el método pasa a Personalizado. La elección se guarda en el navegador. En Libertad
  creativa, «base» se ve desactivado: no hay plantilla de la que partir.
- **Panel de agentes:** los roles que no trabajan con el método se ven atenuados, con «no participa con este
  método»; el tester sin su modelo dice «solo verificador de código». También los chips del equipo en Libertad
  creativa. Al abrir una corrida vieja, los paneles toman el método de esa corrida.
- **Costo estimado:** sale de las corridas con el mismo método (las anteriores a los métodos cuentan como
  Completo). Si no hay ninguna, lo dice y estima con las de otros métodos sin los roles que no participan; ahí no
  cuentan los ahorros de los parches ni de la retroalimentación precisa.

### Registro y métricas

- `request.json` y `metrics.json` guardan `metodo`: id, nombre, los 6 interruptores y `solo_reviewer`; en
  `metrics.json`, también `jueces_activos` (los roles que juzgaron con un modelo). Las corridas anteriores a `base` y
  `biblioteca` cuentan como desde cero y sin biblioteca.
- `metrics.json` agrega `spec_origen` (planner, plantilla, plan del developer o idea), `jueces_al_final` (quién
  juzgó, si aprobó, quién no y cuántas capturas vio), `parches` (por vuelta: bloques, si aplicó, por qué no y si
  se pidió el archivo completo) y `retroalimentacion_precisa` (por vuelta: puntos, nombres buscados y líneas
  mostradas).
- En la pestaña de métricas, la tabla **por método**: corridas, aprobadas, vueltas, % de criterios automáticos
  cumplidos, tokens promedio, **tokens por juego aprobado** (la métrica principal: todos los tokens de las
  corridas terminadas del método, aprobadas o no, divididos por las aprobadas) y tiempo. Cuenta las corridas que
  registran el método, sin el demo. En la tabla de corridas, las que no son Completo llevan el nombre del método.

### El experimento

`pruebas/experimento_metodos.py` corre plantillas de Crea un clásico con varios métodos, como la interfaz (vista
Rápido, Normal + Clásico, tema por defecto, el playtester de la plantilla), con los mismos modelos en todos los
brazos y sin modelo de respaldo:

```powershell
python -m pruebas.experimento_metodos --metodos completo,un_developer,juez_final,eficiente,investigacion `
  --plantillas laberinto,invasores,bloques-que-caen --repeticiones 3 `
  --planner gemini:gemini-3.8-flash --developer gemini:gemini-3.7-flash --tester gemini:gemini-3.5-flash-lite `
  --reviewer gemini:gemini-3.8-flash --playtester gemini:gemini-3.5-flash-lite
```

- Antes de empezar imprime el plan (corridas, tokens y US$ estimados) y **solo arranca con `--confirmar`**. Con
  `--perfil groq-pago`, gpt-oss-120b de Groq en todos los roles (ver [Medir con Groq pago](#medir-con-groq-pago)); con
  `--perfil anthropic` u `--perfil openai`, modelos de pago, y `--tope` (US$25 por defecto) frena el gasto (ver
  [Proveedores de pago](#proveedores-de-pago-anthropic-y-openai)).

- Alterna los métodos (repetición → plantilla → método), así que si se corta, cada método tiene casi las mismas
  corridas.
- Se detiene si un modelo se queda sin cupo o el proveedor no responde, y dice cómo retomarlo con `--saltar N`.
- `--reintentos N` baja los reintentos del orquestador ante un 429 o un 503 solo en ese proceso: con el plan gratis
  de Gemini, cada reintento gasta cupo.
- Al final imprime la tabla por método de esa ejecución. `--demo --confirmar` lo corre con el modelo demo.
- **Prueba:** `python -m pruebas.probar_metodos` revisa los interruptores, los parches, la retroalimentación precisa
  y el costo estimado, y corre cada método con el demo en los dos modos (con `--rapido`, sin corridas). Hoy pasa
  109 de 109 comprobaciones (eran 121: desde que Un solo developer, Developer + juez final y Eficiente parten del
  esqueleto, sus corridas demo de Crea un clásico se aprueban en la vuelta 1 y no llegan a las comprobaciones de la
  vuelta 2, que siguen cubiertas en Libertad creativa). En Libertad creativa el demo se aprueba en 2 vueltas con todos los métodos: Completo
  gasta ≈15.900 tokens, Eficiente ≈10.500, Developer + juez final ≈6.900 y Un solo developer ≈3.000. Son tokens
  estimados de respuestas fijas: muestran que cada método llama a quien debe, no cuánto ahorra con un modelo real.
  En Crea un clásico, desde cero el demo nunca se aprueba, porque su juego no es el de la plantilla; con los métodos
  que parten del esqueleto, el demo solo le cambia el título y se aprueba en la vuelta 1.

**Estado** (29 de noviembre de 2026, noche): las 4 corridas reales con Gemini (laberinto, una por método; planner y
reviewer `gemini-3.8-flash`, developer `gemini-3.7-flash`, tester y playtester `gemini-3.5-flash-lite`) **no se
pudieron correr**. La primera, Completo (`20261129-205058-c955`), recibió un 503 de alta demanda y luego tiempo
agotado en el planner, y el experimento se detuvo solo. Una prueba de un pedido a `gemini-3.7-flash`, el único
modelo que necesita Un solo developer, también dio 503. Se gastaron 3 pedidos del cupo. Todavía no hay datos para
elegir método: el por defecto sigue en Completo.

## Esqueletos y biblioteca de arreglos

Son las dos mejoras de fondo de `resources/mejoras-segun-la-academia.md` (4.3), los equivalentes de la skill de
plantillas y la skill de depuración de OpenGame: que el developer no escriba cada juego desde cero, y que lo que ya se
arregló una vez sirva la próxima.

### Esqueletos de código por plantilla

Cada una de las 14 plantillas tiene un **juego mínimo que ya funciona**, en un solo HTML: `config/esqueletos/<tipo>.html`.
Trae:
- bucle de paso fijo con acumulador (`while (acumulado >= PASO)`), y `advanceTime` con los mismos pasos;
- teclado (flechas, WASD, Espacio, Enter, P para pausa) y táctil (el mouse cuenta como un dedo);
- pantallas de inicio (título, controles e historia), juego (HUD) y fin (puntaje y reintento);
- `render_game_to_text` con el estado que piden los criterios de la plantilla y `window.__pruebas` con sus funciones
  de prueba (más `inmortal`);
- la mecánica central en su forma mínima: el laberinto generado con sus 3 perseguidores (rastro, patrulla y faros), la
  formación que baja y las picadas, las piezas de 3 en L con cadenas, la física del aterrizaje… Lo que el esqueleto no
  trae va marcado con `PENDIENTE DEL SPEC` (por ejemplo, el imán de los asteroides);
- zonas marcadas con `═══ ADAPTA · … ═══` para lo que adapta el developer: **tema y nombres**, **textos que ve el
  jugador**, **historia del lore**, **colores** (los 7 papeles del editor de diseño) y **arte** (figuras genéricas:
  círculo, cuadro, rombo, triángulo y hexágono, fáciles de cambiar por las del tema).

**Los espacios `{…}`** se llenan al crear la corrida (`app/esqueletos.py`): los parámetros de las opciones como números
de JavaScript (`vidas: 3`, `vel_perseguidores: 4.5`), las palabras del tema y el texto de los controles (escapados, dentro
de cadenas), el título (el nombre del tema) y los colores del diseño elegido o, si no se abrió el editor, la paleta de
fábrica de la plantilla.

**Propiedad intelectual:** los esqueletos pasan los mismos filtros que los juegos: marcas en el texto visible y
parecidos con un clásico en todo el código, comentarios y nombres incluidos. No hay bola que come ni fantasmas (el
jugador del laberinto es un cuadro y los perseguidores, rombos), ni piezas de 4 bloques (son 3 en L y 5 colores), ni
gemas en columnas, ni plataformas rojas con escaleras.

**Cómo se usa:** con `base: esqueleto` (Un solo developer, Developer + juez final y Eficiente; Completo sigue desde
cero) y solo en Crea un clásico, el orquestador guarda el esqueleto lleno como `game_v0.html` y la vuelta 1 del developer
recibe el spec, el esqueleto y el pedido de adaptarlo **con parches**: tema, textos, arte, colores e historia en las
zonas ADAPTA, y la mecánica que el spec pida y el esqueleto no traiga, sin tocar el bucle ni los nombres del estado. Si
un parche no aplica, se pide una vez el archivo completo, como siempre. Si la plantilla no tiene esqueleto, la corrida
sigue desde cero (traba `sin_esqueleto`).

**Prueba:** `python -m pruebas.probar_esqueletos` llena cada esqueleto con Normal + Clásico, el tema por defecto y el
diseño de fábrica, y revisa las zonas, los ganchos, los espacios, `node --check`, los chequeos estáticos del tester, las
marcas y los parecidos; después lo corre en el navegador como el tester (4 s en tiempo real, 60 s simulados, fotos y
partidas de prueba) y exige cero errores de consola y al menos el 80 % de los criterios automáticos. Con
`--todas-las-opciones` revisa además, sin navegador, las 1.188 combinaciones de dificultad, ritmo, controles y tema.

| Esqueleto | Líneas | ≈ tokens | Criterios automáticos |
|---|---:|---:|---:|
| rompe-ladrillos | 326 | 3.580 | 7 de 7 |
| invasores | 331 | 3.760 | 8 de 8 |
| asteroides | 322 | 3.550 | 7 de 7 |
| nave-con-scroll | 321 | 3.710 | 7 de 7 |
| defensa-antimisiles | 321 | 3.680 | 7 de 7 |
| tiro-al-blanco | 297 | 3.230 | 7 de 7 |
| corredor-que-salta | 312 | 3.450 | 7 de 7 |
| laberinto | 393 | 4.590 | 9 de 9 |
| cruza-el-camino | 332 | 3.750 | 8 de 8 |
| serpiente | 286 | 3.240 | 7 de 7 |
| plataformas | 329 | 3.880 | 7 de 7 |
| bloques-que-caen | 311 | 3.410 | 7 de 7 |
| carretera | 284 | 3.220 | 7 de 7 |
| aterrizaje | 307 | 3.400 | 7 de 7 |

El esqueleto va una sola vez, en el pedido de la vuelta 1 (≈3.200 a 4.600 tokens de entrada); a cambio, la respuesta son
parches en vez de un archivo de 300 líneas.

**Estado** (30 de noviembre de 2026): una corrida real con Un solo developer en serpiente y developer
`groq:openai/gpt-oss-120b` (`20261130-114623-660f`) se aprobó en la vuelta 1: una llamada de 7.520 tokens de entrada y
2.371 de salida, 19 s, 7 de 7 criterios automáticos y el parche aplicado a la primera. El modelo cambió poco (el dibujo
del tren). La misma corrida con `gemini:gemini-3.7-flash` dio 503 y no se reintentó. Es una sola corrida: falta compararlo
con «desde cero» en el experimento.

Los 14 cumplen el **100 %** de sus criterios automáticos en las últimas corridas del banco (3 seguidas de los 14). Los
juegos usan azar, así que un criterio puede fallar alguna vez: en las primeras corridas fallaron uno de plataformas (una
bellota caía donde aparece el jugador) y uno de cruza el camino (los autos y los botes saltaban al dar la vuelta a la
pantalla); los dos están corregidos.

**Que los esqueletos crezcan con la experiencia:** hecho y opcional, con `proponer_mejoras_esqueletos` en
`config/unit.json` (apagado). Ver [Mejoras opcionales](#mejoras-opcionales).

### Biblioteca de arreglos verificados

**Qué se guarda:** cada vez que, en una corrida de Crea un clásico, un criterio automático o un error de consola falla en
una versión y pasa en la siguiente versión probada, se agrega una línea a `config/arreglos.jsonl` (`app/unit/arreglos.py`):

| Campo | Qué es |
|---|---|
| `plantilla` | el tipo de clásico |
| `tipo`, `criterio`, `clase` | criterio (su id y su tipo: inicio, siempre, tiempo, accion o texto) o error (clase: ReferenceError, SyntaxError…) |
| `firma` | en los errores, el mensaje sin nombres propios del código, números ni líneas: «ReferenceError: ‹x› is not defined» |
| `parche` | el cambio que lo arregló: los bloques de buscar y reemplazar que tocan lo que falló o, si fue un archivo completo, los trozos del diff alrededor (el de un error de sintaxis, cerca de su línea), hasta 1.800 caracteres |
| `modelo`, `fecha`, `corrida`, `versiones` | de dónde salió |
| `verificado` | `true`: el criterio o el error pasó de verdad en la versión siguiente |

Si nada del cambio toca lo que falló (otros nombres, otras líneas), no se guarda: pudo arreglarse de rebote.

**Privacidad y propiedad intelectual:** solo corridas de Crea un clásico y nunca las del demo. Del parche se quitan los
textos que ve el jugador (cadenas con palabras, el título y el texto del HTML → «texto») y los nombres del usuario o del
lore (los de la biblia, el título del spec y lo escrito a mano, también dentro de nombres de variables → «nombre»); las
cadenas de código (`'juego'`, `'#ff8800'`, `'ArrowLeft'`, `'bold 16px monospace'`) se quedan. Después, el registro pasa
por el filtro de marcas y por los parecidos de su plantilla: si encuentra algo, no se guarda. Un arreglo igual a otro ya
guardado no se repite.

**Siembra:** `python -m pruebas.sembrar_arreglos --guardar` recorre runs/. Hoy hay 20 corridas de Crea un clásico con un
modelo real y 12 pares de versiones probadas seguidas; en 2 algo pasó de fallar a pasar, y los 2 quedaron sembrados:
`SyntaxError: Unexpected identifier ‹x›` en invasores y `SyntaxError: Unexpected token ‹x›` en cruza el camino. Los dos
son el mismo problema: una respuesta cortada que, al continuar, volvió a empezar el archivo (`<!DOCTYPE html>` pegado a
mitad del script), y el arreglo fue quitar lo pegado. Desde el 30 de noviembre el orquestador lo detecta al unir la
continuación y lo repara (ver [Mejoras opcionales](#mejoras-opcionales)). Las demás fallas de esas corridas las encontró el modelo del tester,
no un criterio automático ni la consola, y no cuentan.

**Uso:** con `biblioteca: si` (Eficiente; también en Libertad creativa, donde busca por firma de error y por criterio),
cuando el verificador de código falla, la retroalimentación al developer termina con «ARREGLOS QUE FUNCIONARON ANTES»:
hasta 3, como diffs cortos (no como bloques de BUSCAR, para que no los copie como parches), en este orden:
1. misma plantilla y mismo criterio (o misma firma de error);
2. el mismo criterio en otra plantilla, o la misma firma;
3. el mismo tipo de criterio, o la misma clase de error.

Va uno por falla en cada nivel antes de repetir una falla. Cada arreglo se recorta a ≈180 tokens y el bloque no pasa
de ≈600. No se ofrecen arreglos de la misma corrida. En el panel del orquestador aparece «Fixes · biblioteca de
arreglos» con cuántos se ofrecieron, y otro cuando algo se arregla y se guarda.

**Medición:** `metrics.json` guarda `biblioteca`: si estaba activa, el tamaño de la biblioteca, qué arreglos se
ofrecieron para cada falla (`ofrecidos`), el **seguimiento** de cada falla (si pasó en la versión siguiente y cuántos
arreglos tenía) y lo guardado o descartado. La pestaña de métricas muestra la tabla **biblioteca de arreglos**: la tasa
de arreglo **con biblioteca** (fallas con arreglos ofrecidos), **con biblioteca, sin coincidencias** y **sin
biblioteca**, y la tabla **crea un clásico · base** (desde cero contra esqueleto: aprobadas, vueltas, criterios en la v1
y al final, tokens por juego aprobado). `metrics.json` también guarda `base` (el esqueleto usado, su tamaño y si se
adaptó con parches) y, en `huellas`, si la huella de cada skill ya venía en el esqueleto.

**Prueba:** `python -m pruebas.probar_arreglos` revisa los interruptores, las firmas, el parche que se guarda, el
anonimizado, los filtros, la búsqueda por niveles con su tope, la siembra y las tablas, y corre 4 corridas demo en el
laberinto con la biblioteca en un archivo temporal: Un solo developer desde el esqueleto, Completo desde cero, una corrida
sin biblioteca donde la v1 rompe las vidas y la v2 las arregla (se guarda el arreglo) y la misma con biblioteca (la v2
recibe ese arreglo y metrics.json lo registra).

## Mejoras opcionales

**El principio:** todas las mejoras que salen de la investigación (`resources/mejoras-segun-la-academia.md`) son
**opcionales**. El método por defecto, **Completo**, se comporta exactamente igual que antes: los mismos roles, los mismos
pedidos, la misma temperatura y la misma firma del método; en el demo gasta los mismos tokens (25.273 en el laberinto).
Cada mejora se enciende con un interruptor: en un método (en `config/metodos.json` o en **Personalizado**) o, si no cambia
cómo se hace el juego, con uno global en `config/unit.json`.

| Mejora | Interruptor | Dónde | Por defecto |
|---|---|---|---|
| Modelos en cascada | `cascada`: `no` · `si` | método | `no` |
| Versiones en paralelo | `versiones_paralelas`: `1` · `2` · `3` | método | `1` |
| Notas en paralelo con el developer | `notas_en_paralelo`: `no` · `si` | método | `no` |
| Una vuelta más tras el juez | `veredicto_jueces`: `unico` · `una_vuelta_mas` | método (solo con jueces al final) | `unico` |
| Criterios generales en Libertad creativa | `criterios_generales`: `no` · `si` | método (solo Libertad creativa) | `no` |
| Guardar arreglos en la biblioteca | `guardar_arreglos` | `config/unit.json` | encendido (como hasta hoy) |
| Esqueletos que crecen | `proponer_mejoras_esqueletos` | `config/unit.json` | apagado |
| Descarga sin funciones de prueba | botón **sin funciones de prueba ↓** | panel del juego | la descarga normal no cambia |

Y tres cosas que **no son mejoras** y valen con cualquier método:
- **un arreglo de un error:** la continuación de una respuesta cortada que vuelve a empezar el archivo (ver abajo);
- **parecidos en Libertad creativa** (`parecidos_en_libre` en `config/unit.json`, **encendido**): es protección de
  propiedad intelectual. Solo cambia avisos y si el juego se puede publicar, no cómo se hace;
- **aviso de juez débil** (`jueces_debiles` en `config/metodos.json`): si el reviewer o el playtester usan un modelo que
  suele aprobar casi todo. Los modelos por defecto no cambian.

### El método «Investigación completa»

Enciende todo: planner solo en Libertad creativa, esqueleto, parches, retroalimentación precisa, jueces al final con una
vuelta más, biblioteca de arreglos, cascada, 2 versiones en paralelo, notas en paralelo y, en Libertad creativa,
criterios generales. Está en la interfaz (una tarjeta más) y en `pruebas/experimento_metodos.py`, entre los métodos por
defecto, como `investigacion`.

### Cómo funciona cada una

- **Cascada** (`cascada: si`). El developer empieza con un modelo barato: `cascada.modelo_barato` de
  `config/metodos.json` (hoy `groq:openai/gpt-oss-20b`) o el que traiga el pedido (`metodo.modelo_barato`; el experimento
  tiene `--modelo-barato`). Si tras `cascada.vueltas` vueltas (hoy 1) la última versión no pasó el código (criterios
  automáticos, errores de consola o sin HTML), escala al modelo elegido para el developer y se queda ahí. Si la versión
  pasó el código y la frenó un juez, sigue el barato. El panel del developer muestra «barato → elegido» y
  `metrics.json → cascada` registra el modelo de cada versión, cuál hizo la versión final (y la aprobada) y los tokens de
  cada modelo. Con el demo, el barato también es el demo.
- **Versiones en paralelo** (`versiones_paralelas: 2` o `3`). En la vuelta 1, el mismo pedido va N veces a la vez, con la
  temperatura del developer (0,4) y después 0,8 y 1,1 (`versiones_paralelas.temperaturas_extra`). El código verifica cada
  versión como el verificador (chequeos estáticos, navegador y criterios automáticos; `game_v1_a.html`, `game_v1_b.html`…)
  y se queda la que cumple más criterios automáticos; si empatan, la de menos problemas del verificador y, después, la de
  menos tokens. Una versión cuyos parches no aplican no cuenta; si ninguna sirve, sigue la primera como si fuera la única.
  La elegida pasa por el tester como siempre. `metrics.json → versiones_paralelas` guarda todas, con sus tokens.
- **Notas en paralelo** (`notas_en_paralelo: si`). Los agentes de notas que van tras el planner (artista, sonido,
  dificultad) no dependen del código: corren a la vez que el developer de la vuelta 1, no antes. El developer de la vuelta
  1 no recibe sus notas; las reciben el tester, los jueces y el developer desde la vuelta 2.
- **Una vuelta más tras el juez** (`veredicto_jueces: una_vuelta_mas`, solo con jueces al final). Si el juez no aprueba,
  el developer recibe una vuelta más con lo que dijo (sus problemas e instrucciones) y esa versión se acepta si pasa los
  criterios del código, sin volver a juzgar. Si no los pasa, la corrida termina sin aprobar. Puede pasar de las vueltas
  máximas en 1. `metrics.json → jueces_al_final.vuelta_extra`.
- **Criterios generales** (`criterios_generales: si`, solo Libertad creativa). Como no hay plantilla, se agregan 7
  criterios automáticos que sirven para cualquier arcade, con un contrato de estado (`escena`: inicio, juego, pausa o fin;
  `puntos`; `jugador` con `{x, y}`) y dos funciones de prueba (`__pruebas.anotar()` y `__pruebas.perder()`):

  | id | Qué mide el código |
  |---|---|
  | `gen-estado` | `render_game_to_text()` devuelve un JSON con la escena y los puntos, y la escena siempre es una de las 4 |
  | `gen-empieza` | tras Enter, Espacio o un toque, la escena es «juego» |
  | `gen-control` | al mantener ← y ↑ durante 0,5 s, cambia `jugador` |
  | `gen-puntos` | `__pruebas.anotar()` sube el puntaje |
  | `gen-puntos-validos` | el puntaje nunca es negativo |
  | `gen-fin` | `__pruebas.perder()` lleva a «fin» y Enter reinicia |
  | `gen-sin-errores` | 0 errores de consola y 60 s de `advanceTime` con teclas al azar |

  Van al spec con su id (el planner los copia; sin planner, el developer los recibe para su plan), los mide el código y
  cuentan en el % y en la falla bloqueante, como los de las plantillas. Para eso hay dos chequeos nuevos en
  `app/unit/criterios.py`: `ms: "navegador"` (lee el reporte del navegador: `errores_consola`, `segundos_simulados`) y
  `espera: "cambia"` (con una acción, el campo es distinto de antes). `metrics.json → criterios_generales`.
- **Esqueletos que crecen** (`proponer_mejoras_esqueletos: true`, `app/mejoras_esqueletos.py`). Tras cada corrida
  aprobada que partió de un esqueleto, el diff entre `game_v0.html` y la versión final **fuera de las zonas ADAPTA** queda
  en `runs/<id>/mejoras_esqueleto.json`, sin los cambios de solo texto o nombres (iguales tras anonimizarlos) ni los que
  traen una marca. Si el mismo cambio (las mismas líneas, sin espacios de sobra) se repite en 3 corridas aprobadas de la
  plantilla con modelos distintos, se escribe `config/esqueletos/propuestas/<tipo>-<fecha>.md` con el diff anonimizado,
  las corridas y cómo aplicarlo y probarlo. **Nunca cambia el esqueleto**; una huella ya propuesta no se repite. El demo
  registra sus cambios pero nunca propone.
- **Descarga sin funciones de prueba** (`app/limpiar.py`, `GET /api/runs/<id>/sin-pruebas/<versión>`). El botón **sin
  funciones de prueba ↓** del panel del juego agrega al final del HTML un `<script>` que apaga `advanceTime`,
  `render_game_to_text` (devuelve «{}») y `window.__pruebas` (sus funciones no hacen nada) con funciones que no hacen nada;
  no borra código del juego. Antes de entregarlo lo prueba en el navegador contra el original: sin errores de consola
  nuevos y con el canvas que se dibuja y se mueve. Si el juego usaba `advanceTime` en su bucle, apaga solo `__pruebas`; si
  tampoco funciona, no lo entrega y lo dice. Queda en `runs/<id>/game_vN_sin_pruebas.html`. **La descarga normal no
  cambia.** En los 14 esqueletos: los 14 se limpian (se apagan los 3 ganchos) y siguen funcionando.
- **Parecidos en Libertad creativa** (`parecidos_en_libre: true`, `app/diseno.py → parecidos_libre`). Como no hay
  plantilla, se buscan los parecidos por texto de **todas** las plantillas en el prompt, la biblia y el código del juego,
  con palabras completas y sin las negadas («sin fantasmas», «ni ranas»). Cuentan como en Crea un clásico: aviso en el
  panel del orquestador y para el reviewer y, si bloquean, `publicable: false` con el motivo. Los que no estaban en el
  prompt y aparecen en la biblia o el juego bloquean. Hoy aplican 4 reglas: fantasmas o una bola que come (laberinto,
  bloquea), rana o sapo (cruza el camino, aviso), gorila o barriles (plataformas, aviso) y piezas de 4 bloques (bloques que
  caen, bloquea); las de época o colores necesitan el editor de diseño, que en Libertad creativa no hay.
- **Jueces débiles** (`config/metodos.json → jueces_debiles`, hoy `*:gemini-3.5-flash-lite`). Si el reviewer o un filtro
  como el playtester usan uno de esos modelos, la interfaz muestra «⚠ juez débil» al lado del modelo y el aviso «Este
  modelo suele aprobar casi todo; para juzgar se recomienda gemini-3.8-flash o superior.»; en la corrida, el aviso sale en
  el panel del juez y queda la traba `juez_debil` en `metrics.json`.

### Arreglo: la continuación que vuelve a empezar el archivo

Cuando una respuesta larga se corta y se pide continuar, el modelo a veces volvía a empezar el archivo (`<!DOCTYPE html>`
o `<html>` a mitad del script), la versión llegaba rota y se perdía una vuelta: las 2 semillas de la biblioteca de arreglos
son ese error. Ahora `app/unit/textutil.py → join_continuation` lo detecta al unir y se queda con la versión coherente:
- si el archivo ya se había cerrado antes de volver a empezar, descarta lo repetido;
- si la continuación trae el archivo entero, se queda ese (con el plan que iba antes del código);
- si también se cortó, sigue desde el archivo nuevo;
- si volvió a empezar sin terminar ni cortarse, pide la continuación otra vez, **una sola vez**, con la última línea
  escrita; si vuelve a pasar, descarta lo repetido.

Queda la traba `continuacion_reinicia`. Con el demo (`DemoClient.reinicio_al_continuar`), las 3 formas se aprueban en 2
vueltas, como sin el corte, con un solo `<!DOCTYPE` en `game_v1.html`.

### Medir con Groq pago

`pruebas/experimento_metodos.py` y `pruebas/experimento_skills.py` tienen el perfil **`--perfil groq-pago`**:
`groq:openai/gpt-oss-120b` en todos los roles y sin modelo de respaldo (con la cascada, el barato es `gpt-oss-20b`, también
en Groq). Antes de empezar imprimen el plan (cuántas corridas, tokens estimados de entrada y salida y costo en US$ por
método) y **solo arrancan con `--confirmar`** (también con `--demo`). El costo usa `precios_usd_por_mtok` de
`config/unit.json`: US$0,15 / 0,60 por millón para gpt-oss-120b y 0,075 / 0,30 para gpt-oss-20b (precios de referencia
de octubre y noviembre de 2026; revisarlos en groq.com/pricing). `--sin-reintentos-503` corta la corrida ante un 503.

```powershell
python -m pruebas.experimento_metodos --perfil groq-pago `
  --metodos completo,un_developer,juez_final,eficiente,investigacion `
  --plantillas laberinto,invasores,bloques-que-caen,serpiente,rompe-ladrillos,plataformas --repeticiones 3
# imprime el plan: 90 corridas, ≈3,45 millones de tokens, ≈US$0,89; para arrancar, agrega --confirmar
```

Con `--repeticiones 1` son 30 corridas, ≈1,15 millones de tokens y ≈US$0,30. Los tokens salen de las corridas reales de
runs/ con gpt-oss-120b en el developer; para Developer + juez final, Eficiente e Investigación completa todavía no hay
corridas, y el plan lo dice.

### Corridas reales (30 de noviembre de 2026)

Dos, en serpiente desde el esqueleto («Un solo developer» con cada mejora), con el plan gratis de Groq, sin modelo de
respaldo y sin reintentos ante un 503:

| Corrida | Mejora | Resultado |
|---|---|---|
| `20261130-181436-a3b9` | cascada: `gpt-oss-20b` → `gpt-oss-120b` | **Aprobada en la vuelta 1 con el modelo barato**: 1 llamada (7.520 de entrada, 6.344 de salida), 22 s, 7 de 7 criterios automáticos, parche aplicado. No hizo falta escalar. Al precio de referencia, ≈US$0,0025, casi lo mismo que la corrida con gpt-oss-120b (9.891 tokens, ≈US$0,0026): el 20b escribió 2,7 veces más tokens de salida. Cambió la paleta por colores propios, algo que ningún criterio automático mide. |
| `20261130-181511-1289` | 2 versiones en paralelo (gpt-oss-120b) | **Aprobada en la vuelta 1** con la versión a (temperatura 0,4: 10.077 tokens, 7 de 7). La b no llegó: dos pedidos de ≈7.600 tokens a la vez no caben en los 8.000 tokens por minuto del plan gratis (dos 429 y después un 413). Quedó registrada con su error y se eligió la a. 90 s, casi todo esperando el límite. |

Validan el mecanismo con un modelo real, no si conviene: las versiones en paralelo necesitan el plan pago.

### Pruebas

`python -m pruebas.probar_mejoras` revisa todo lo de esta sección con el demo y el navegador: 113 de 113 comprobaciones (partes 1 a 6, con corridas demo). Con `--rapido`,
solo las piezas; con `--solo 2,5`, algunas partes. `probar_metodos` y `probar_arreglos` siguen pasando (109 de 109 y
56 de 56).

## Agregar agentes

Se agregan roles nuevos en `agents` de `config/unit.json`, sin tocar el código. Cada agente tiene su
panel en la interfaz, su modelo y sus skills. Corre en el punto del flujo que elijas y puede ser de dos
tipos:

| `kind` | Qué hace |
|---|---|
| `notes` | Escribe notas. Las reciben los roles siguientes de la vuelta y, si hay otra vuelta, el developer. |
| `gate` | Aprueba o no, con puntaje. Si no aprueba, el juego vuelve al developer con sus instrucciones, como con el reviewer. |

```json
"agents": [
  {
    "id": "playtester",
    "label": "juega y opina",
    "description": "Lee el estado del juego tras 60 s simulados y decide si se puede jugar.",
    "enabled": false,
    "after": "tester",
    "kind": "gate",
    "inputs": ["spec", "reporte", "estado"],
    "default_model": "groq:openai/gpt-oss-20b",
    "skills": []
  }
]
```

- **`after`** puede ser `planner`, `developer`, `tester` o `reviewer`. Tras `tester` y `reviewer`, el
  agente corre solo si ese paso aprobó. Tras `planner` solo vale `notes`, porque todavía no hay juego.
- **`enabled`** dice si la casilla viene marcada en Libertad creativa. Cada usuario elige los suyos en
  la interfaz, y las plantillas de Crea un clásico traen los suyos. `description` es el texto de ayuda.
- **`inputs`** define qué lee el agente: `idea`, `spec`, `codigo`, `reporte`, `estado`
  (`render_game_to_text`) y `revision`. Cada punto del flujo tiene un valor por defecto. Sin `codigo` la
  solicitud es mucho más chica, lo que importa con el límite de Groq.
- **Prompt:** se toma de `app/prompts/<id>.md`. Si ese archivo no existe, se arma uno con `label` y
  `goal`. El formato de respuesta (viñetas o JSON) lo agrega el orquestador según `kind`.
- **Opcionales:** `max_tokens`, `temperature`, `reasoning_effort`, `approval_score` (por defecto el
  global) y `claude_reference`, que se usa para el costo estimado con Claude.
- **Errores de configuración:** si un agente está mal configurado, se ignora o se corrige, y el aviso
  sale en la interfaz y en el panel del orquestador.
- **Métricas:** los tokens de cada agente, sus rechazos y el orden del flujo quedan en `metrics.json`.

Vienen cuatro, sin marcar:
- **playtester:** filtro tras el tester. Lee el estado del juego tras 60 s simulados y juzga si se puede
  jugar, con una cita del estado o del reporte por punto (ver [Revisión con evidencia](#revisión-con-evidencia)).
  Su prompt está en `app/prompts/playtester.md`.
- **artista:** notas tras el planner. Propone paleta, formas y efectos baratos.
- **sonido:** notas tras el planner. Diseña de 4 a 6 efectos con Web Audio, sin archivos, con la tecla
  M para silenciar.
- **dificultad:** notas tras el planner. Revisa los números del spec para que el juego empiece fácil y
  suba de a poco, con un tope jugable.

Los tres últimos no tienen archivo de prompt: usan su `goal`. Leen solo la idea o el spec, así que
gastan poco. Con `use_skills` encendido, el artista recibe `arte-con-codigo` y `ui-hud-y-accesibilidad`
(≈1.930 tokens por llamada) y sonido recibe `sonido-con-web-audio` (≈1.230).

## Métricas

Cada corrida queda en `runs/<id>/`, carpeta que no se sube a git:
- el spec y cada versión del juego;
- los reportes del tester y del reviewer, con sus capturas;
- `events.jsonl`, el log completo, que se puede repetir con **ver**;
- `metrics.json`.

La sección **corridas** de la interfaz resume:
- el porcentaje de juegos que corren sin errores y el de aprobados;
- las vueltas promedio hasta aprobar;
- los tokens por rol (entrada, salida y llamadas);
- las **trabas** de coordinación: JSON inválido, respuestas cortadas, límites de la API, solicitudes
  que no caben en el plan, respuestas sin HTML, máximo de vueltas alcanzado, revisiones sin evidencia;
- **≈ costo con Claude**: los mismos tokens con los precios de referencia de `config/unit.json`
  (planner en Opus 5.5, developer en Sonnet 5.5, tester y reviewer en Haiku 5.5). Es una estimación:
  otro modelo usaría otra cantidad de tokens;
- **costo real** (solo las corridas con proveedores de pago): con los precios de `config/providers.json`, caché incluida;
  por corrida y, por método, el costo promedio y el costo por juego aprobado. `metrics.json` guarda `costo_real_usd`,
  `costo_real` y `tokens_detalle` (ver [Proveedores de pago](#proveedores-de-pago-anthropic-y-openai));
- **skills**: qué skills recibió cada rol y cuántos tokens de entrada suman. También hay una tabla
  **con / sin skills** con aprobadas, vueltas, problemas del tester, errores de consola y tokens. Solo
  cuenta prompts libres a los que la unidad no les agregó ganchos, para que la única diferencia entre
  los grupos sean las skills;
- **por modo de skills** y **skills pedidas** (ver [Skills bajo demanda](#skills-bajo-demanda)): qué skills
  leen los agentes, por rol y por plantilla, y cuáles nunca;
- **por método** (ver [Métodos de desarrollo](#métodos-de-desarrollo)): corridas, aprobadas, vueltas, criterios
  automáticos, tokens y **tokens por juego aprobado**, la métrica principal para elegir método;
- **mejoras opcionales**, en `metrics.json`: `cascada`, `versiones_paralelas`, `notas_en_paralelo`,
  `jueces_al_final.vuelta_extra`, `criterios_generales` y `mejoras_esqueleto` (ver [Mejoras opcionales](#mejoras-opcionales));
- **crea un clásico · base** y **biblioteca de arreglos** (ver [Esqueletos y biblioteca de
  arreglos](#esqueletos-y-biblioteca-de-arreglos)): desde cero contra el esqueleto, y la tasa de arreglo con
  biblioteca y sin ella;
- **por modo:** Libertad creativa contra Crea un clásico, con las mismas medidas;
- **por plantilla:** corridas, aprobadas, vueltas y tokens de cada tipo de clásico, y cuántas veces se
  editó la plantilla.

### Costo estimado antes de crear

Debajo de **▶ crear juego**, en los dos modos, la interfaz muestra algo como «costo estimado ≈ 65.000
tokens · ≈ US$0,23 con Claude · ≈ 2 min · de 4 corridas de esta plantilla con openai/gpt-oss-120b». Se
recalcula al cambiar de modo, de plantilla, de agentes extra, la casilla de skills, el lore o el modelo de
algún rol. Lo calcula `POST /api/estimar` (`app/estimar.py`) con los `metrics.json` reales:
- **De qué corridas sale:** las terminadas, aprobadas o no, sin errores ni el demo, y **con el mismo
  proveedor y modelo en el developer**, el rol que más gasta. Cada modelo gasta otra cantidad de tokens,
  razona o no, y tarda distinto: con Gemini las corridas tardaron el doble que con Groq.
  - Si no hay ninguna con ese modelo, usa todas y lo dice: «calculado con corridas de otro modelo».
  - Dentro de esas, usa las de la misma plantilla si son al menos 3; si no, las del mismo modo si son al
    menos 3; si tampoco, todas las del modelo. Dice cuántas son y, si son 1 o 2, avisa «puede variar
    mucho». Sin ninguna, dice «sin datos».
- **Roles base:** el promedio de tokens y llamadas de cada rol. Se le restan las skills que tuvo cada
  corrida y se le suman las de esta (tokens por llamada × llamadas), así cuenta prender o apagar skills.
- **Agentes extra:** el promedio de cada agente en las corridas del modelo donde corrió (si nunca corrió con
  ese modelo, en todas, y lo dice). Si nunca corrió, avisa «sin datos de …» y no suma.
- **Lore:** el lorista con la estimación del panel de lore, o lo que ya gastó si la biblia está hecha, y
  la biblia en el pedido del planner.
- **Tiempo:** también por modelo: la duración promedio del grupo sin sus agentes extra, más la de los agentes
  elegidos.
- **Costo con Claude:** los mismos precios de referencia de las métricas. Al pasar el mouse se ve el
  desglose por rol.
- **Método de desarrollo:** solo las corridas con el mismo método; si no hay, lo dice y usa las de otros métodos
  sin los roles que no participan (ver [Métodos de desarrollo](#métodos-de-desarrollo)).

No tiene en cuenta las vueltas máximas: el promedio ya incluye las vueltas que dieron esas corridas.

Con la configuración de Gemini del 27 de noviembre de 2026 (developer `gemini-3.7-flash`), el estimado sale
de las 4 corridas de Gemini, en cualquier plantilla: ≈50.000 tokens y ≈5 min. Esas 4 corridas se contaron
sin el razonamiento de Gemini (ver [Proveedores y modelos](#proveedores-y-modelos)), así que el estimado
queda por debajo de lo que gastaría una corrida nueva.

`metrics.json` guarda además el modo, la plantilla, si se editó y si se pidieron los ganchos de prueba.
En `propiedad_intelectual` anota las marcas que nombró la idea, el cambio que hizo el planner y las
marcas que el tester encontró en la versión final. Entre las trabas aparece `tester·marca`.

## Skills

`skills/` guarda el conocimiento reutilizable de la unidad en formato `SKILL.md`, compatible con el
Claude Agent SDK. Hay 26 skills de plataforma:
- stacks por tipo de juego;
- catálogo de géneros;
- specs verificables;
- balance;
- bucle, entrada, colisiones y salto;
- game feel, arte, sonido y rendimiento;
- azar y generación procedural;
- UI y accesibilidad;
- pruebas y rúbrica de revisión;
- Python, Godot y publicación;
- y las 6 de los géneros de las plantillas: laberintos, formaciones, piezas que caen, naves, scroll y
  estado para pruebas.

Cada una trae metadatos (rol, género, motor, lenguaje) para filtrarla. El formato, las capas
(usuario > plataforma > comunidad) y el vocabulario están en `skills/README.md`.

Por defecto (modo `fijas`), cada rol recibe skills fijas al final de su prompt de sistema; también pueden llegar
como un catálogo que el agente lee bajo demanda (ver [Skills bajo demanda](#skills-bajo-demanda)). La lista
fija está en `roles.<rol>.skills` de `config/unit.json`:
- planner: `spec-verificable-para-juegos` y `generos-y-bucles-centrales`;
- developer: `estructura-juego-canvas-un-archivo` y `bucle-de-juego-paso-fijo`;
- tester: `pruebas-automaticas-de-juegos`;
- reviewer: `rubrica-de-revision-de-juegos`.

Esas 6, las 13 de las plantillas de «Crea un clásico» y 3 de los agentes extra están activas y pasan el
banco de pruebas (`python -m pruebas.probar_skills`):
- el **artista** lleva `arte-con-codigo` y `ui-hud-y-accesibilidad`;
- **sonido** lleva `sonido-con-web-audio`.

Las otras 4 siguen en borrador y no se cargan: `elegir-stack-por-tipo-de-juego`, `godot-4-buenas-practicas`,
`python-pygame-y-pyxel` y `exportar-y-publicar`. Hoy la unidad solo hace juegos en un HTML con Canvas y no
hay exportación ni galería. Además, su código no es JavaScript y el banco no lo puede probar.

Vienen apagadas (`use_skills: false`) porque suman entre 930 y 2.800 tokens por llamada, según el rol. Con el plan
gratis de Groq, eso hace que más solicitudes caigan en el respaldo. Se prenden con la casilla
**todas** de la interfaz o en `config/unit.json`. La excepción es `skills_siempre`: hoy,
`estado-para-pruebas` en el developer de «Crea un clásico» (ver [Skills por plantilla](#criterios-de-aceptación-por-plantilla)).

### Skills bajo demanda

Pegar todas las skills no escala: cuando los usuarios escriban las suyas habrá decenas. Por eso cada rol puede
recibir un **catálogo** corto y leer solo las que necesite. Lo decide `skills_modo` en `config/unit.json`, o el
selector **skills** de la interfaz para cada corrida:

| Modo | Pegadas en el prompt | Catálogo y `leer_skill` |
|---|---|---|
| `fijas` (por defecto) | las del rol o de la plantilla (con **todas** / `use_skills`) y las de `skills_siempre` | no |
| `mixto` | solo las de `skills_siempre` | sí, para el resto |
| `bajo_demanda` | ninguna | sí, también las de siempre |
| `ninguna` | ninguna, tampoco las de siempre | no |

- **El catálogo** va al final del prompt de sistema: nombre y descripción del frontmatter, recortada a ≈100
  tokens, de hasta 15 skills activas (`skills_catalogo_max`). Primero las del rol y de la plantilla, después las
  que le sirven según `metadata.roles`, con la capa `usuario` antes que `plataforma` y `comunidad`: una skill que
  escribas en `skills/usuario/` aparece en el catálogo de su rol. Mide unos 570 tokens en el planner, 600 en el
  reviewer, 1.150 en el tester y 1.410 en el developer.
- **La lectura** es una herramienta, `leer_skill(nombre)`, con las llamadas a funciones de la API compatible con
  OpenAI. Devuelve el cuerpo de la skill. Hasta 3 por respuesta (`skills_lecturas_max`), sin repetir; después el
  orquestador pide la respuesta con `tool_choice: "none"`. Cada lectura cuesta un pedido más al modelo, con todo
  el contexto.
- **Sin herramientas:** si el proveedor las rechaza (un 400 que habla de tools o functions), la corrida pasa sola
  al protocolo de texto con ese modelo: el agente escribe `LEER_SKILL: nombre` y el orquestador le devuelve las
  skills en una sola ronda. También se atiende ese pedido si un modelo lo escribe en vez de llamar a la
  herramienta. `skills_protocolo: "texto"` lo usa desde el inicio.
- **Gemini** acepta la herramienta por su API compatible: la pide, manda su firma de razonamiento en
  `extra_content` y el cliente la devuelve tal cual en el pedido siguiente (comprobado con
  `gemini-3.5-flash-lite`). Groq y OpenRouter también la aceptan según su documentación; no se probó.
- **En el panel** de cada agente: «Catalog(N skills)» la primera vez que trabaja y «Skill(nombre) · leyó la
  skill · ≈tokens · vuelta N» por cada lectura. En la línea del modelo, «pide nombre».
- **En `metrics.json`**, por rol (`skills.<rol>`): `catalogo`, `leidas` (nombre, vuelta, tokens, por herramienta
  o por texto), `pedidos_de_skills` y `tokens_pedidos_de_skills` (los pedidos que solo pedían skills), y
  `tokens_total`, que suma las fijas, el catálogo en cada llamada y lo leído. Arriba, `skills_modo` y `huellas`.
- **Huellas:** 17 skills con código traen `metadata.huella`, una expresión regular que delata lo que enseñan: el
  acumulador del paso fijo (`while (acumulado >= PASO)`), `window.__pruebas`, el BFS de los perseguidores, la
  curva de Bézier de las picadas… Al cerrar la corrida se buscan en la versión final y se anota si la skill
  estaba fija, se leyó, solo estaba en el catálogo o no llegó (`huellas.<skill>.developer`). Una huella también
  aparece si el spec pide lo mismo sin la skill: es una señal, no una prueba. Las 5 skills sin código (spec,
  géneros, balance, pruebas y rúbrica) no tienen huella.
- **En las métricas:** la tabla **por modo de skills** (aprobadas, vueltas, criterios automáticos, tokens, skills
  leídas y tiempo) y **skills pedidas**: las más leídas, por rol y por plantilla, y las que nunca se piden.
- **Costo estimado:** con catálogo suma el catálogo de cada rol; las skills que se lean no se saben antes.
- **Experimento:** `python -m pruebas.experimento_skills --modos mixto,fijas,ninguna --plantillas
  laberinto,invasores --planner proveedor:modelo …` corre plantillas en varios modos como la interfaz (vista
  Rápido, Normal + Clásico, tema por defecto), sin modelo de respaldo. Se detiene si un modelo se queda sin cupo o
  el proveedor no responde, y `--saltar N` lo retoma.

**Estado** (28 de noviembre de 2026): el experimento con Gemini (planner y reviewer `gemini-3.8-flash`, developer
`gemini-3.7-flash`, tester y playtester `gemini-3.5-flash-lite`) **no se pudo correr**. Los dos modelos flash
respondieron todo el día con 503 de alta demanda o con tiempo agotado, y los reintentos gastaron su cupo gratis de
20 pedidos por día: a las 22:05 daban 429. Lo único que se vio: el planner (`gemini-3.8-flash`) pidió por su cuenta
`spec-verificable-para-juegos` en su primera respuesta, y en una prueba aparte `gemini-3.5-flash-lite` pidió
`bucle-de-juego-paso-fijo` y respondió con lo que enseña. Los dos usaron bien la herramienta a la primera. Mientras
no haya datos, `skills_modo` sigue en `fijas`.

Ojo con el cupo de Gemini: con 20 pedidos por día y modelo, cada pedido que da 503 o tiempo agotado también cuenta,
y una corrida que falla en el planner gasta 5 (el primero y 4 reintentos).

## Lo aprendido hasta ahora

Son pocas corridas (una por condición), así que son señales, no conclusiones.

- **El límite real del plan gratis es el tamaño de cada solicitud**, no la cantidad de solicitudes.
  Corregir un juego mediano pide leer unos 6.000 tokens y escribir unos 5.000. No cabe en los 8.000
  de Groq, de ahí el respaldo.
- **Sin skills**, el planner escribió criterios que dependen de los FPS ("1 punto por frame"). El juego
  no tenía ganchos de prueba y no se aprobó en 3 vueltas.
- **Con skills**, el spec trajo números concretos y pidió los ganchos. El tester simuló 60 s en 0,8 s
  sin errores y encontró un bug real en la plantilla de la propia skill, que ya está corregido. La
  corrida se cortó en la corrección por el límite de Groq; el respaldo se agregó después.
- **La estimación de tokens** (caracteres ÷ 4) queda cerca de lo real en texto, unos 3 % por debajo.
  Groq calcula sus límites con su propia cuenta, más alta.

## Propiedad intelectual

El derecho de autor no protege las mecánicas, pero sí la expresión: personajes, arte, sonido, diseño
de niveles y la combinación de elementos. Los nombres de los juegos son marcas, y el nombre y la imagen
de una persona real no se usan sin su permiso. Por eso la unidad toma de los clásicos la mecánica y
nada más:

- **Plantillas:** tema, personajes, paleta, textos y niveles propios, y ningún número firma del
  original (puntajes, cantidades, tamaño del área de juego, umbral de vida extra). Si la mecánica firma
  viene de un juego de menos de 20 años, hay que revisar si tiene patentes.
- **Interfaz:** no muestra juegos de ejemplo ni marcas. Si el prompt nombra una de la lista, avisa que
  la unidad tomará solo la mecánica. Las ayudas **?** de idea, tema y estilo lo recuerdan.
- **Planner:** si la idea nombra un juego, una marca, un personaje o una persona real, toma solo el
  género y la mecánica, e inventa el nombre, los personajes y el arte. Lo que cambió lo anota bajo el
  título del spec (`> Propiedad intelectual: …`), y la interfaz lo muestra en su panel.
- **Reviewer:** reprueba si el juego muestra una marca, un personaje conocido o una persona real, o si
  copia un sprite, una melodía o un nivel reconocible. La rúbrica de revisión dice lo mismo.
- **Tester:** compara lo que ve el jugador (el título, los textos y las cadenas del código; no los
  nombres de variables ni los comentarios) con `config/marcas.json`, una lista simple de juegos,
  personajes y empresas. Si encuentra una, la anota como **ADVERTENCIA DE MARCAS** en el reporte y la
  decide el reviewer. La lista deja fuera nombres que también son palabras comunes (Defender, Contra,
  Celeste…) para no dar falsas alarmas.
- **Diseño visual:** avisa cuando la época, los colores o lo escrito acercan el juego a un clásico
  concreto, y ofrece **arreglar**. Si el usuario lo deja así, el juego queda para jugar en privado
  y el reviewer lo sabe (ver [Diseño visual](#diseño-visual)).
- **Publicable:** al cerrar la corrida, el orquestador decide si el juego final se puede publicar en la
  galería, en los dos modos. Queda en `publicable: false` si hay un parecido activo que bloquea (en el
  prompt, en la biblia o en el código del juego), si
  el tester encontró una marca en esa versión, si se subió lore sin confirmar los derechos o si el juego
  copia 10 o más palabras seguidas del texto subido (ver [Lore desde tus historias](#lore-desde-tus-historias)). Aunque el reviewer apruebe, una marca en el juego lo
  deja en privado. Los motivos van en `metrics.json` (`propiedad_intelectual.motivos_no_publicable`),
  y la corrida termina con el aviso «solo para jugar en privado» y el motivo.
- **Descarga:** un juego no publicable se puede descargar igual, pero el botón **descargar ↓** sale en color
  de aviso con «solo en privado: <motivo>», y al pulsarlo aparece «Este juego es solo para jugar en
  privado; no lo compartas», con el motivo. Lo lee de `metrics.json`, así que vale también para una corrida
  que se volvió a evaluar con `pruebas/reevaluar.py`. El archivo descargado trae las funciones de prueba
  (`window.__pruebas`, `advanceTime`), como el de la vista previa; el botón **sin funciones de prueba ↓** las apaga y
  comprueba que el juego siga funcionando (ver [Mejoras opcionales](#mejoras-opcionales)).
- **Libertad creativa:** como no hay plantilla, se buscan los parecidos por texto de todas las plantillas en el prompt, la
  biblia y el juego, con palabras completas y sin las negadas, y cuentan igual que en Crea un clásico
  (`parecidos_en_libre` en `config/unit.json`, encendido).

Probado con el modelo real: con la idea «Telebolito pero con futbolistas», el planner hizo un juego de
paletas con jugadores inventados y anotó el cambio.

**Antes de abrir una galería de la comunidad** falta:
- términos de uso en los que quien publica declare que no infringe derechos de terceros;
- un canal de reclamos y de retiro de contenido;
- un filtro de marcas en títulos y descripciones antes de publicar (`app/marcas.py` ya sirve para eso);
- rechazar los juegos con `propiedad_intelectual.publicable: false` en `metrics.json` (un parecido
  activo con un clásico o una marca en el juego).

Esto reduce los riesgos evidentes, pero no es asesoría legal: antes de lanzar hay que consultar con un
abogado de propiedad intelectual.

## Estructura

```
app/
  main.py                 API, eventos en vivo (SSE) y archivos estáticos
  clasicos.py             secciones del prompt y catálogo de Crea un clásico (config/secciones.json y clasicos.json)
  marcas.py               busca juegos, marcas y personajes conocidos (config/marcas.json) para avisar
  diseno.py               lee y valida el diseño visual de Crea un clásico (config/diseno.json)
  lore.py                 lore desde textos del usuario: partes, biblia, costo y chequeo de copia
  estimar.py              costo estimado de la próxima corrida con los datos reales de runs/
  metodos.py              métodos de desarrollo: los interruptores, las mejoras opcionales y quién participa (config/metodos.json)
  esqueletos.py           esqueletos de código por plantilla: los llena con las opciones y el diseño (config/esqueletos/)
  mejoras_esqueletos.py   esqueletos que crecen: los cambios fuera de las zonas ADAPTA y las propuestas
  limpiar.py              descarga sin funciones de prueba: apaga los ganchos y lo comprueba en el navegador
  precios.py              precios de los proveedores de pago (config/providers.json) y costo real de cada pedido
  models/                 capa propia de modelos
    base.py               interfaz común (ModelClient)
    openai_compat.py      cliente para APIs compatibles (OpenRouter, Gemini, Groq, OpenAI…)
    anthropic_client.py   cliente de Anthropic: API nativa de Messages con el SDK oficial y caché de prompts
    demo.py               proveedor simulado
    registry.py           arma los clientes desde config/providers.json
  unit/
    orchestrator.py       el grafo de roles, reglas de paso, presupuesto, respaldo y métricas
    agents.py             lee y valida los agentes extra de config/unit.json
    run.py                estado de la corrida y flujo de eventos
    skills.py             skills de cada rol: fijas, catálogo, leer_skill y huellas
    parches.py            ediciones por parches: bloques de buscar y reemplazar
    retro.py              retroalimentación precisa: lo que falló y la parte del código implicada
    arreglos.py           biblioteca de arreglos verificados: guardar, anonimizar, filtrar y ofrecer
    checks.py             pruebas del tester (estáticas + navegador)
    browser_check.py      script de Playwright que corre en un proceso aparte
    criterios.py          criterios de aceptación de las plantillas: spec, evaluación automática y %
    evidencia.py          revisión con evidencia: la cita de cada punto del reviewer y el playtester
    metrics.py            métricas agregadas
  prompts/                un prompt por rol
config/                   unit.json (unidad), metodos.json (métodos de desarrollo), providers.json (proveedores), secciones.json (secciones
                          del prompt y su ayuda), clasicos.json (plantillas), diseno.json (épocas,
                          paletas y reglas del diseño visual) y marcas.json (lista simple de marcas
                          para avisar)
  esqueletos/             un juego mínimo que ya funciona por plantilla (<tipo>.html), con espacios {…}
  arreglos.jsonl          biblioteca de arreglos verificados: una línea por arreglo (se versiona)
  esqueletos/propuestas/  propuestas de mejora de los esqueletos, para que las revise una persona (si se encienden)
skills/                   skills por capa (usuario, plataforma, comunidad)
web/                      interfaz (HTML, CSS y JS sin build); diseno.js y diseno.css son el diseño visual,
                          opciones.js y opciones.css la vista «Rápido», lore.js y lore.css el panel de lore,
                          metodo.js y metodo.css el selector de método
pruebas/                  probar_plantillas.py (las 14 plantillas con todas sus opciones), los prompts
                          de referencia, reevaluar.py (vuelve a evaluar corridas guardadas, sin API),
                          revisar.py (llama solo al reviewer sobre una corrida guardada),
                          experimento_skills.py (corre plantillas en varios modos de skills),
                          experimento_metodos.py (compara métodos de desarrollo), probar_metodos.py,
                          probar_esqueletos.py (los 14 esqueletos en el navegador), probar_arreglos.py
                          (base y biblioteca, con corridas demo), sembrar_arreglos.py (siembra desde runs/),
                          probar_mejoras.py (las mejoras opcionales, con corridas demo), perfiles.py (perfiles
                          groq-pago, anthropic y openai, plan con costo y tope de gasto de los experimentos),
                          probar_proveedores.py (Anthropic y OpenAI con sus APIs simuladas, costo real y tope) y
                          humo_proveedores.py (una llamada real por proveedor de pago, si hay clave)
runs/                     resultados de cada corrida (no se sube a git)
resources/                notas privadas del proyecto (no se suben a git)
```

## Siguiente paso: MVP con Anthropic

El cliente de Anthropic ya está (`app/models/anthropic_client.py`, registrado en `CLIENT_TYPES` y en
`config/providers.json`); los roles, el orquestador, el tester y las métricas no cambiaron. Falta medir:
1. pegar `ANTHROPIC_API_KEY` en `.env` y correr `python -m pruebas.humo_proveedores` (una llamada de unos 100 tokens);
2. correr el experimento con `--perfil anthropic` (ver [Proveedores de pago](#proveedores-de-pago-anthropic-y-openai)) y
   elegir el método por costo por juego aprobado.
