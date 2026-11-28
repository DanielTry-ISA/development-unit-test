---
name: sonido-con-web-audio
description: Efectos de sonido y música sintetizados con Web Audio, sin archivos - política de autoplay, envolventes, ruido para explosiones, volumen maestro y silencio, límite de voces y reloj de audio preciso para juegos de ritmo. Úsala al agregar sonido a un juego de un solo HTML.
metadata:
  capa: plataforma
  estado: activa
  version: "2"
  roles: "developer"
  generos: "todos"
  motores: "canvas2d, webaudio"
  lenguajes: "javascript"
  tags: "sonido, audio, web-audio, sfx, musica, ritmo, autoplay"
  huella: 'AudioContext'
---

# Sonido con Web Audio

## Autoplay: el audio arranca con un gesto del jugador
Los navegadores no dejan sonar audio hasta que el jugador hace clic o presiona una tecla.
Crea o reanuda el contexto en ese momento; si no, el juego queda mudo sin ningún error.

```js
let audio = null, maestro = null;
function iniciarAudio() {
  if (!audio) {
    audio = new AudioContext();
    maestro = audio.createGain();
    maestro.gain.value = 0.5;
    maestro.connect(audio.destination);
  }
  if (audio.state === 'suspended') audio.resume();
}
addEventListener('pointerdown', iniciarAudio);
addEventListener('keydown', iniciarAudio);
```

## Un efecto = oscilador + envolvente

```js
function tono({ freq = 440, freqFin = freq, dur = 0.12, tipo = 'square', vol = 0.3, retraso = 0 } = {}) {
  if (!audio) return;
  const t = audio.currentTime + retraso;            // retraso en s, medido con el reloj del audio
  const osc = audio.createOscillator();
  const gan = audio.createGain();
  osc.type = tipo;                                   // 'square', 'triangle', 'sawtooth', 'sine'
  osc.frequency.setValueAtTime(freq, t);
  osc.frequency.exponentialRampToValueAtTime(freqFin, t + dur);
  gan.gain.setValueAtTime(vol, t);
  gan.gain.exponentialRampToValueAtTime(0.0001, t + dur);   // sin clic al final
  osc.connect(gan).connect(maestro);
  osc.start(t);
  osc.stop(t + dur);
}

const variar = (f) => f * (0.92 + Math.random() * 0.16);   // ±8 % para no cansar
const SFX = {
  salto: () => tono({ freq: variar(300), freqFin: 600, dur: 0.15 }),
  moneda: () => { tono({ freq: 988, dur: 0.06 }); tono({ freq: 1319, dur: 0.12, retraso: 0.06 }); },
  golpe: () => tono({ freq: variar(160), freqFin: 60, dur: 0.2, tipo: 'sawtooth' }),
};
```

## Ruido (explosiones, golpes secos)
```js
let bufferRuido = null;
function ruido(dur = 0.3, vol = 0.4) {
  if (!audio) return;
  bufferRuido ??= (() => {
    const b = audio.createBuffer(1, audio.sampleRate, audio.sampleRate);
    const d = b.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    return b;
  })();
  const src = audio.createBufferSource();
  const filtro = audio.createBiquadFilter();
  const gan = audio.createGain();
  const t = audio.currentTime;
  src.buffer = bufferRuido;
  filtro.type = 'lowpass';
  filtro.frequency.setValueAtTime(3000, t);
  filtro.frequency.exponentialRampToValueAtTime(200, t + dur);
  gan.gain.setValueAtTime(vol, t);
  gan.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  src.connect(filtro).connect(gan).connect(maestro);
  src.start(t);
  src.stop(t + dur);
}
```

## Silencio con M y límite de voces
```js
let silencio = false;
const ultimaVez = {};                                      // efecto → cuándo sonó (s del reloj del audio)
function sonar(nombre) {                                   // el juego llama a sonar('salto'), no a SFX directo
  if (!audio || silencio) return false;
  const t = audio.currentTime;
  if (t - (ultimaVez[nombre] ?? -1) < 0.04) return false;  // la misma voz sonó hace menos de 40 ms
  ultimaVez[nombre] = t;
  SFX[nombre]();
  return true;
}
function alternarSilencio() {
  silencio = !silencio;
  if (maestro) maestro.gain.setValueAtTime(silencio ? 0 : 0.5, audio.currentTime);
}
addEventListener('keydown', (e) => { if (e.code === 'KeyM') alternarSilencio(); });
```

## Reglas
- Volumen maestro y tecla **M** para silenciar; muestra el estado en el HUD.
- Pocos efectos (4–6), cortos, que digan algo: salto, premio, golpe, fin de partida.
- El juego funciona igual sin audio: cada efecto empieza con `if (!audio) return`, y nada importante se
  comunica solo con sonido.

## Ritmo y música: usa el reloj del audio
`setTimeout` se desvía decenas de milisegundos. Usa dos relojes: un temporizador que despierta cada
~25 ms y el reloj del audio (`audio.currentTime`), que da el instante exacto. En cada despertar, agenda
las notas de los próximos ~100 ms con `osc.start(tiempoExacto)`.
En juegos de ritmo, compara el momento de la pulsación con `audio.currentTime` y permite calibrar un
desfase de latencia (el jugador toca al compás y se mide la diferencia promedio).

## Cómo se verifica
- El tester busca el «audio mudo» (un contexto creado sin gesto y nunca reanudado). En el navegador sin
  interfaz no suena nada, pero un efecto que lanza un error aparece como error de consola.
- Ningún criterio de las plantillas depende del sonido: el juego se tiene que poder jugar en silencio.
- En el banco de skills: antes del primer gesto ningún efecto falla; después hay contexto y volumen
  maestro, cada efecto crea sus nodos, el ruido usa un buffer de 1 s, la misma voz no suena dos veces en
  40 ms y M silencia.
