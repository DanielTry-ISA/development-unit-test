# Unidades de desarrollo · Fase 0

Una **unidad de desarrollo** es un equipo de agentes conectados a APIs de modelos. El usuario escribe
una idea y la unidad la convierte en un juego arcade 2D jugable, en un solo archivo HTML:

```
planner + game designer → developer → tester → reviewer
                              ↑__________|__________|     máximo 3 vueltas
```

Esta es la **Fase 0**: antes del MVP con la API de Anthropic, se prueba el flujo con APIs gratuitas.
El objetivo es medir cómo se coordinan los agentes:
- cuántos juegos corren sin errores;
- cuántas vueltas hacen falta hasta que el reviewer aprueba;
- en qué punto se traba la coordinación;
- cuántos tokens gasta cada rol.

No busca validar costos ni la calidad final.

La interfaz muestra un panel por agente con su log en vivo (pasos, resultados, diffs, tokens y tiempo).
También muestra la vista previa del juego y las métricas de todas las corridas.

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

1. Completa al menos una clave en `.env` y pulsa **↻** en la interfaz. No hace falta reiniciar.
2. Los modelos de cada rol vienen elegidos (`default_model` en `config/unit.json`). Se cambian en el pie
   de cada panel, o uno para todos arriba.
3. Escribe la idea y pulsa **▶ crear juego** (o Ctrl+Enter).

Idea de prueba, sencilla y fácil de verificar:

```
Un arcade donde controlas una canasta con las flechas izquierda y derecha y atrapas manzanas que caen
del cielo. Cada manzana vale 1 punto. Si dejas caer 3 manzanas pierdes. Cada 10 puntos las manzanas caen
un poco más rápido. Pantalla de inicio, puntaje visible arriba y pantalla de fin con opción de reintentar.
```

Sin clave puedes elegir el modelo **Demo (simulado)**: corre el flujo completo con respuestas fijas.
La versión 1 trae un error que el tester detecta en el navegador y la versión 2 lo corrige.
Las corridas demo salen en la tabla, pero no cuentan en las métricas.

## Proveedores y modelos

| Variable en `.env` | Proveedor | Nota |
|---|---|---|
| `GROQ_API_KEY` | Groq | Principal en la Fase 0. Rápido; límite de 8.000 tokens por minuto por modelo. |
| `GEMINI_API_KEY` | Google Gemini | Respaldo para las solicitudes que no caben en Groq. |
| `OPENROUTER_API_KEY` | OpenRouter | Opcional. Solo lista modelos gratis (`:free` o precio 0). |

Todos pasan por el mismo cliente genérico (`app/models/openai_compat.py`), configurado en
`config/providers.json`: URL, espacio mínimo entre solicitudes y filtros de modelos. Para sumar otro
proveedor compatible basta con agregar una entrada ahí.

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

Los prompts de cada rol están en `app/prompts/*.md` y se pueden editar sin reiniciar.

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
  que no caben en el plan, respuestas sin HTML, máximo de vueltas alcanzado;
- **≈ costo con Claude**: los mismos tokens con los precios de referencia de `config/unit.json`
  (planner en Opus 5.5, developer en Sonnet 5.5, tester y reviewer en Haiku 5.5). Es una estimación:
  otro modelo usaría otra cantidad de tokens;
- **skills**: qué skills recibió cada rol y cuántos tokens de entrada suman. También hay una tabla
  **con / sin skills** con aprobadas, vueltas, problemas del tester, errores de consola y tokens.

## Skills

`skills/` guarda el conocimiento reutilizable de la unidad en formato `SKILL.md`, compatible con el
Claude Agent SDK. Hay 20 skills de plataforma:
- stacks por tipo de juego;
- catálogo de géneros;
- specs verificables;
- balance;
- bucle, entrada, colisiones y salto;
- game feel, arte, sonido y rendimiento;
- azar y generación procedural;
- UI y accesibilidad;
- pruebas y rúbrica de revisión;
- Python, Godot y publicación.

Cada una trae metadatos (rol, género, motor, lenguaje) para filtrarla. El formato, las capas
(usuario > plataforma > comunidad) y el vocabulario están en `skills/README.md`.

En la Fase 0 cada rol recibe skills fijas, al final de su prompt de sistema. La lista está en
`roles.<rol>.skills` de `config/unit.json`:
- planner: `spec-verificable-para-juegos` y `generos-y-bucles-centrales`;
- developer: `estructura-juego-canvas-un-archivo` y `bucle-de-juego-paso-fijo`;
- tester: `pruebas-automaticas-de-juegos`;
- reviewer: `rubrica-de-revision-de-juegos`.

Esas 6 están activas; las otras 14 están en borrador y no se cargan hasta revisarlas.

Vienen apagadas (`use_skills: false`) porque suman entre 550 y 2.800 tokens por llamada, según el rol. Con el plan
gratis de Groq, eso hace que más solicitudes caigan en el respaldo. Se prenden con la casilla
**skills** de la interfaz o en `config/unit.json`.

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

## Estructura

```
app/
  main.py                 API, eventos en vivo (SSE) y archivos estáticos
  models/                 capa propia de modelos
    base.py               interfaz común (ModelClient)
    openai_compat.py      cliente para APIs compatibles (OpenRouter, Gemini, Groq…)
    demo.py               proveedor simulado
    registry.py           arma los clientes desde config/providers.json
  unit/
    orchestrator.py       el grafo de roles, reglas de paso, presupuesto, respaldo y métricas
    run.py                estado de la corrida y flujo de eventos
    skills.py             carga las skills de cada rol y las agrega a su prompt
    checks.py             pruebas del tester (estáticas + navegador)
    browser_check.py      script de Playwright que corre en un proceso aparte
    metrics.py            métricas agregadas
  prompts/                un prompt por rol
config/                   unit.json (unidad) y providers.json (proveedores)
skills/                   skills por capa (usuario, plataforma, comunidad)
web/                      interfaz (HTML, CSS y JS sin build)
runs/                     resultados de cada corrida (no se sube a git)
resources/                notas privadas del proyecto (no se suben a git)
```

## Siguiente paso: MVP con Anthropic

Para pasar al MVP:
1. Agregar en `app/models/` un cliente que implemente `ModelClient` con el SDK oficial de Anthropic.
2. Registrarlo en `CLIENT_TYPES` (`registry.py`) y en `config/providers.json`.

Los roles, el orquestador, el tester y las métricas no cambian.
