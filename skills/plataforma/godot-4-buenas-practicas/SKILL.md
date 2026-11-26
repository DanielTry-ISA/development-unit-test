---
name: godot-4-buenas-practicas
description: Buenas prácticas en Godot 4 con GDScript tipado - composición de escenas y nodos, _physics_process, CharacterBody2D y move_and_slide, mapa de entradas, señales, recursos para datos, tweens, ajustes para pixel art, construir nodos por código y exportar a web. Úsala cuando el juego deba ser exportable a escritorio, Steam o móvil, o el usuario pida Godot.
metadata:
  capa: plataforma
  estado: borrador
  version: "1"
  roles: "planner, developer"
  generos: "plataformas, arcade, shooter, puzzle, roguelike, tower-defense, estrategia, 3d"
  motores: "godot"
  lenguajes: "gdscript"
  tags: "godot, gdscript, escenas, senales, exportar, steam, pixel-art"
---

# Godot 4: buenas prácticas

Godot es libre (licencia MIT), liviano y exporta a web, Windows, macOS, Linux y móvil.
GDScript se parece a Python. Es el camino natural para que el juego del usuario sea "suyo" y exportable.

## Principios
- **Composición**: una escena por entidad (Jugador, Enemigo, Bala), hecha de nodos simples.
  El nivel instancia esas escenas.
- **GDScript tipado**: `var velocidad: float = 200.0`, `func _ready() -> void:`. Da errores antes y corre más rápido.
- **Física en `_physics_process(delta)`** (60 Hz fijos por defecto); efectos visuales en `_process(delta)`.
- **Señales para desacoplar**: el jugador emite `murio`; el HUD y el nivel escuchan. Nadie busca nodos con rutas largas.
- **Datos en recursos** (`.tres`): estadísticas de enemigos y armas fuera del código.
- **Autoloads** solo para lo realmente global (puntaje, audio). No los conviertas en un "dios" que sabe todo.

## Jugador de plataformas
```gdscript
extends CharacterBody2D

signal murio

@export var velocidad: float = 220.0
@export var altura_salto: float = 96.0
@export var tiempo_a_cima: float = 0.38

var gravedad: float
var vel_salto: float
var coyote: float = 0.0

func _ready() -> void:
    gravedad = 2.0 * altura_salto / pow(tiempo_a_cima, 2)
    vel_salto = 2.0 * altura_salto / tiempo_a_cima

func _physics_process(delta: float) -> void:
    velocity.x = Input.get_axis("izquierda", "derecha") * velocidad
    coyote = 0.1 if is_on_floor() else maxf(coyote - delta, 0.0)
    if Input.is_action_just_pressed("saltar") and coyote > 0.0:
        velocity.y = -vel_salto
        coyote = 0.0
    var multiplicador := 1.0 if velocity.y < 0.0 else 2.0   # cae más rápido de lo que sube
    velocity.y += gravedad * multiplicador * delta
    move_and_slide()
```
- Define las acciones (`izquierda`, `derecha`, `saltar`) en Project Settings → Input Map, no teclas sueltas.
- `Input.get_vector(...)` da movimiento en 8 direcciones ya normalizado y con zona muerta.

## Utilidades del motor
- Grupos: `add_to_group("enemigos")` y `get_tree().call_group("enemigos", "congelar")`.
- Esperas: `await get_tree().create_timer(0.5).timeout` (no bloquea el juego).
- Tweens: `create_tween().tween_property(sprite, "scale", Vector2(1.2, 0.8), 0.08)`.
- Screen shake: mueve `offset` de la `Camera2D` con la técnica de trauma (ver `game-feel-y-jugo`).

## Pixel art
- Project Settings → Rendering → Textures → Default Texture Filter: **Nearest**.
- Display → Window → Stretch: Mode `viewport` (pixel perfecto) o `canvas_items`, Aspect `keep`.

## Escenas generadas por un modelo
Los `.tscn` son texto, pero tienen ids y referencias que se rompen fácil al escribirlos a mano.
En prototipos generados, prefiere una escena mínima y crear los nodos por código en `_ready()`:

```gdscript
var forma := CollisionShape2D.new()
var caja := RectangleShape2D.new()
caja.size = Vector2(16, 24)
forma.shape = caja
add_child(forma)
```

## Exportar
- Instala las plantillas de exportación de la misma versión del editor.
- **Web**: genera `.html`, `.js`, `.wasm` y `.pck`. Nombra el HTML `index.html` y súbelo en zip a itch.io.
  Si el hosting no permite las cabeceras COOP/COEP, desactiva el soporte de hilos en la exportación web
  (opción disponible desde Godot 4.3).
- **Escritorio**: un ejecutable por sistema. Para Steam, ver `exportar-y-publicar`.
- La licencia MIT de Godot pide incluir su aviso de licencia en los créditos del juego.
