// @pruebas
(() => {
  prueba("rectángulos", chocanRect({ x: 0, y: 0, ancho: 10, alto: 10 }, { x: 9, y: 9, ancho: 5, alto: 5 })
    && !chocanRect({ x: 0, y: 0, ancho: 10, alto: 10 }, { x: 10, y: 0, ancho: 5, alto: 5 }));
  prueba("círculos sin raíz", chocanCirc({ x: 0, y: 0, r: 5 }, { x: 9, y: 0, r: 5 }) && !chocanCirc({ x: 0, y: 0, r: 5 }, { x: 10, y: 0, r: 5 }));
  prueba("círculo contra rectángulo", chocanCircRect({ x: 12, y: 5, r: 3 }, { x: 0, y: 0, ancho: 10, alto: 10 })
    && !chocanCircRect({ x: 14, y: 5, r: 3 }, { x: 0, y: 0, ancho: 10, alto: 10 }));
  const piso = { x: 0, y: 100, ancho: 200, alto: 20 }, pared = { x: 120, y: 0, ancho: 20, alto: 100 };
  const e = { x: 50, y: 50, ancho: 16, alto: 16, vx: 0, vy: 0, enPiso: false };
  for (let i = 0; i < 120; i++) { e.vy += 1400 / 60; moverConColision(e, 1 / 60, [piso, pared]); }
  prueba("cae y queda sobre el piso", e.enPiso && e.y === piso.y - e.alto && e.vy === 0);
  for (let i = 0; i < 120; i++) { e.vx = 300; moverConColision(e, 1 / 60, [piso, pared]); }
  prueba("la pared lo frena", e.x === pared.x - e.ancho);
  const grilla = construirGrilla([{ x: 10, y: 10 }, { x: 70, y: 10 }, { x: 20, y: 30 }]);
  prueba("grilla por celdas", grilla.get("0,0").length === 2 && grilla.get("1,0").length === 1);
  const paleta = { x: 100, ancho: 80 };
  const b1 = { x: 140, vx: 0, vy: 300 }; reboteEnPaleta(b1, paleta);
  prueba("al centro sale recta", Math.abs(b1.vx) < 1e-9 && b1.vy === -300);
  const b2 = { x: 180, vx: 100, vy: 300 }; reboteEnPaleta(b2, paleta);
  const ang = (Math.atan2(b2.vx, -b2.vy) * 180) / Math.PI;
  prueba("en el borde, 60°", Math.abs(ang - 60) < 1e-6);
  prueba("conserva la rapidez", Math.abs(Math.hypot(b2.vx, b2.vy) - Math.hypot(100, 300)) < 1e-9);
})();
