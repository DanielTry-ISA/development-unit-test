---
name: pruebas-automaticas-de-juegos
description: Qué y cómo probar en un juego - niveles de prueba (estática, humo, interacción, invariantes, resistencia, determinismo), ganchos de prueba (window.advanceTime, window.render_game_to_text), lista de bugs típicos para buscar leyendo el código y cómo reportarlos para que el developer los corrija a la primera. Úsala en el rol de tester.
metadata:
  capa: plataforma
  estado: activa
  version: "3"
  roles: "tester, developer"
  generos: "todos"
  motores: "canvas2d"
  lenguajes: "javascript, python"
  tags: "pruebas, qa, bugs, playtest, invariantes, determinismo, reporte"
---

# Pruebas automáticas de juegos

## Niveles de prueba
| Nivel | Qué comprueba | Quién en la plataforma |
|---|---|---|
| Estática | sintaxis, archivo completo, sin recursos externos ni almacenamiento | código |
| Humo | carga sin errores de consola, canvas no vacío | código (navegador sin interfaz) |
| Interacción | el canvas cambia con teclas y clics en 4 s de juego real | código (entradas simuladas) |
| Resistencia | 60 s de juego con teclas al azar sin errores ni congelarse | código, con `window.advanceTime` |
| Invariantes | reglas que nunca deben romperse (vidas ≥ 0, puntaje no baja) | modelo leyendo el código; reviewer con `render_game_to_text` |
| Determinismo | misma semilla + mismas entradas = mismo resultado | código, si el juego usa semilla |

Tu trabajo como modelo empieza donde termina el código: **leer el código contra los criterios del spec**
y encontrar bugs que el navegador no ve.

## Ganchos de prueba
El juego debe exponer (ver `estructura-juego-canvas-un-archivo` y `estado-para-pruebas`):
- `window.advanceTime(ms)`: avanza `ms` de lógica en pasos fijos, sin esperar en tiempo real. El tester
  automático lo llama en tramos de 250 ms con una tecla al azar sostenida hasta sumar 60 s.
- `window.render_game_to_text()`: el estado en JSON (escena, puntos, vidas, posiciones). Se lee al
  empezar, cada 5 s y en los momentos que piden los criterios, y se le pasa al reviewer.
- `window.__juego` y, si el spec lo pide, `window.__pruebas`: funciones que fuerzan una situación
  (`completar_nivel()`, `inmortal()`) para medir lo que pasa a mitad de partida.

Revísalos al leer el código: `advanceTime` debe llamar a la **misma función de pasos que el bucle**
(si tiene su propia lógica, la prueba mide otro juego) y `render_game_to_text` no debe modificar nada.
Si el reporte dice que no se simularon los 60 s, el criterio "sin errores durante 60 s" no está verificado.

## Criterios de la plantilla
En «Crea un clásico» recibes cada criterio con su resultado automático: PASA, FALLA o sin dato.
- Un automático que falla ya hace fallar la versión. Respétalo salvo que el código muestre que la
  medición está mal (un campo con otro nombre, una lista contada como número).
- Tu trabajo son los que dicen «codigo» y los «sin dato»: búscalos en el código y di pasa o falla.
- En un temporizador, menos de 1 s de diferencia con lo esperado no es falla: la foto se toma tarde.

## Bugs típicos: búscalos uno por uno
1. **Reinicio incompleto**: `reiniciar()` no limpia arreglos, temporizadores, velocidades o multiplicadores.
2. **Daño repetido**: el mismo enemigo quita varias vidas porque no se elimina ni hay invulnerabilidad.
3. **Puntaje por frame**: `puntos++` dentro del bucle sin `dt` ni evento.
4. **Teclas pegadas o perdidas**: no hay `blur` que limpie el estado; `keydown` sin revisar `e.repeat`;
   o las teclas "recién presionadas" se borran en frames donde no corrió ningún paso de lógica.
5. **Diagonal más rápida**: vector de movimiento sin normalizar.
6. **Delta sin tope**: tras cambiar de pestaña los objetos se teletransportan o atraviesan paredes.
7. **Borrar mientras se recorre**: `splice` en un `for` hacia adelante salta elementos.
8. **Estados sin salida**: no se puede empezar, pausar, salir de la pausa o reiniciar.
9. **Condición de fin frágil**: `if (vidas === 0)` cuando las vidas pueden saltar a -1.
10. **Aparición injusta**: enemigos que nacen encima del jugador o niveles sin camino posible.
11. **Temporizadores con `setTimeout`/`setInterval`**: siguen después del fin o se duplican al reiniciar.
12. **NaN**: división por cero al normalizar un vector nulo; una vez que aparece NaN, todo desaparece de la pantalla.
13. **Audio mudo**: `AudioContext` creado sin gesto del jugador y nunca reanudado.
14. **HUD ilegible**: texto que se sale del canvas o queda tapado.
15. **Velocidad ligada a FPS**: movimiento sin `dt` (va distinto a 60 y a 144 Hz).
16. **Ganchos que mienten**: `advanceTime` con lógica propia (no la del bucle), que solo avanza en la
    escena `juego` cuando el spec espera reinicio en `fin`, o `render_game_to_text` que cambia el estado.

## Cómo reportar un bug
Un bug útil tiene **dónde**, **qué pasa**, **qué debería pasar** y, si se puede, **cómo arreglarlo**:

> En `actualizar()`, al chocar con un pepino no se elimina el pepino ni hay invulnerabilidad, así que
> un solo pepino quita las 3 vidas en 3 frames seguidos. Debería quitar 1 vida: elimina el pepino al
> chocar o da 1 s de invulnerabilidad.

- Solo bugs que rompen el juego o criterios del spec que no se cumplen. El estilo y el gusto son del reviewer.
- Un bug por punto, ordenados de más a menos grave.
- No inventes: si no estás seguro de que algo falla, no lo reportes como bug.

## Para el developer: facilitar las pruebas
- Usa un generador con semilla (ver `azar-justo-y-procedural`).
- Expón los tres ganchos, siempre (también en la versión final):

```js
window.advanceTime = (ms) => { avanzar(ms / 1000); dibujar(); };   // misma avanzar() que el bucle
window.render_game_to_text = () => JSON.stringify({ escena: estado.escena, puntos: estado.puntos, vidas: estado.vidas });
window.__juego = { estado: () => estado };
```

- Todos los números en `CONFIG`: el tester puede comparar con el spec sin adivinar.

## Cómo se verifica
- Lo que el código ya midió llega en el reporte (errores de consola, canvas, 60 s simulados, criterios
  automáticos); `metrics.json` guarda tu veredicto, tus bugs y el pasa o falla de cada criterio.
- Un bug reportado sin lugar en el código o un «falla» sin criterio roto hacen dar vueltas de más: las
  métricas cuentan vueltas y problemas del tester por corrida.
- En el banco de skills, el fragmento de los ganchos corre en el navegador: `advanceTime` usa la misma
  `avanzar()`, el estado en texto es JSON y leerlo no cambia nada.
