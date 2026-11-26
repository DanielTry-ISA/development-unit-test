---
name: exportar-y-publicar
description: Llevar un juego de la plataforma a itch.io, Steam o la web propia - lista de revisión antes de publicar, empaquetado HTML para itch.io, exportación de escritorio con Godot, requisitos de Steam, licencias de motores y assets, y material de la página (capturas, GIF, descripción). Úsala cuando el usuario quiera publicar o exportar su juego.
metadata:
  capa: plataforma
  estado: borrador
  version: "1"
  roles: "planner, curador, reviewer"
  generos: "todos"
  motores: "canvas2d, godot, pygame, pyxel"
  lenguajes: "javascript, gdscript, python"
  tags: "publicar, exportar, itch-io, steam, licencias, distribucion"
---

# Exportar y publicar

El juego es del usuario: debe poder llevárselo. Esta skill cubre los destinos más comunes.
Los precios, límites y requisitos de cada tienda cambian: confírmalos en su documentación antes de prometerlos.

## Lista antes de publicar
- Pantalla de inicio con controles; pausa; silencio con M.
- Cero errores en consola durante varios minutos de juego.
- Funciona igual a 60 y a 144 Hz (todo multiplicado por `dt`).
- Funciona con teclado, y con toque si se marca como apto para móvil.
- Funciona sin internet: nada se descarga de fuera del paquete.
- Título de la pestaña y nombre del archivo con el nombre del juego.
- Créditos y licencias (ver abajo).

## itch.io (web)
- Tipo de proyecto **HTML**: sube un `.zip` con `index.html` en la raíz y todo lo que use al lado.
  Un juego de la Fase 1 es solo ese `index.html`.
- Marca el archivo como "se juega en el navegador" y ajusta el tamaño del visor al del canvas
  (o al tamaño lógico × 2), con botón de pantalla completa.
- Si el juego necesita `SharedArrayBuffer` (algunas exportaciones web de Godot con hilos), itch.io tiene
  una opción para habilitarlo.
- La página: 3–5 capturas, un GIF de 5–10 s mostrando el bucle central, descripción de 2–3 frases,
  controles y etiquetas del género.

## Escritorio y Steam
- Para escritorio, el camino recomendado desde la plataforma es **Godot** (ver `godot-4-buenas-practicas`):
  ejecutables para Windows, macOS y Linux.
- Steam requiere una cuenta de Steamworks y pagar una tarifa por juego (Steam Direct); revisa el valor
  y los requisitos actuales. Además pide imágenes de cápsula, capturas, tráiler y clasificación por edad.
- Integraciones opcionales (logros, nube) con el SDK de Steamworks; en Godot existen extensiones
  comunitarias. No son necesarias para publicar.

## Licencias
- Motores: Godot (MIT) pide incluir su aviso de licencia; revisa la licencia de cualquier librería usada.
- Assets de terceros: prefiere CC0; con CC-BY hay que dar crédito; fuentes con OFL se pueden incluir.
- Los juegos de la Fase 1 no traen assets de terceros: todo está hecho con código.
- No uses nombres, personajes, música ni arte de juegos o marcas existentes.

## Tamaño y rendimiento
- Web: cuanto más liviano, más gente lo juega hasta el final de la carga. Un HTML de la Fase 1 pesa KB.
- Comprime el zip y no incluyas archivos de desarrollo (fuentes de Aseprite, `.git`, borradores).
