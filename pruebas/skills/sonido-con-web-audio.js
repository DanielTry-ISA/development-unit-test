// Sin preparación: los bloques de la skill crean el audio al primer gesto.
// @pruebas
(() => {
  let sinError = true;
  try { SFX.salto(); SFX.moneda(); ruido(); tono(); } catch (e) { sinError = false; }
  prueba("sin gesto, los efectos no fallan ni crean audio", sinError && audio === null);
  prueba("sin audio, sonar no hace nada", sonar("salto") === false);
  iniciarAudio();
  prueba("el gesto crea el contexto y el volumen maestro", audio instanceof AudioContext && maestro.gain.value === 0.5);
  const crearOsc = audio.createOscillator.bind(audio);
  let osciladores = 0;
  audio.createOscillator = () => { osciladores++; return crearOsc(); };
  SFX.moneda();
  prueba("la moneda son dos tonos", osciladores === 2);
  SFX.salto(); SFX.golpe();
  prueba("cada efecto crea su oscilador", osciladores === 4);
  ruido(0.2);
  prueba("el ruido usa un buffer de 1 s", bufferRuido !== null && bufferRuido.length === audio.sampleRate);
  let fuera = 0;
  for (let i = 0; i < 300; i++) { const v = variar(100); if (v < 92 || v > 108) fuera++; }
  prueba("variar queda dentro de ±8 %", fuera === 0);
  osciladores = 0;
  const primera = sonar("salto"), segunda = sonar("salto");
  prueba("la misma voz no suena dos veces en 40 ms", primera === true && segunda === false && osciladores === 1);
  window.dispatchEvent(new KeyboardEvent("keydown", { code: "KeyM" }));
  prueba("M silencia", silencio === true && sonar("moneda") === false);
  alternarSilencio();
  prueba("M otra vez devuelve el sonido", silencio === false);
})();
