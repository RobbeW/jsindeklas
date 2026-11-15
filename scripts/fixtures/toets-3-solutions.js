// Synthetic reference programs used only by local regression checks.
module.exports = [
  'if (bedrag >= 60) { console.log("Korting toegepast."); }',
  'if (bedrag >= 50) { console.log("Gratis verzending."); } else { console.log("Verzendkosten betalen."); }',
  'if (bedrag >= 60) { bedrag = bedrag * 0.9; } else { bedrag = bedrag * 1.05; } console.log("Nieuw bedrag: " + bedrag);',
  'if (temp < 18) { console.log("Koud."); } else if (temp < 25) { console.log("Aangenaam."); } else { console.log("Warm."); }',
  'if (batterij <= 5) { console.log("Batterij leeg."); } else if (batterij <= 20) { console.log("Batterij laag."); } else { console.log("Batterij ok."); }',
  'if (snelheid === 0) { console.log("Stilstand."); } else { console.log("In beweging."); }',
  'if (postcode === "9000") { console.log("Postcode 9000 is voor Gent (stad)."); } else if (postcode === "9080") { console.log("Postcode 9080 is voor Lochristi."); } else if (postcode === "9940") { console.log("Postcode 9940 is voor Evergem."); } else { console.log("Onbekende postcode."); }',
  'if (lengte >= 140) { console.log("Toegang toegestaan."); } else if (begeleider) { console.log("Toegang toegestaan."); } else { console.log("Geen toegang."); }',
  'var percentage = (punten * 100) / max; var letter; if (percentage >= 85) { letter = "A"; } else if (percentage >= 70) { letter = "B"; } else if (percentage >= 50) { letter = "C"; } else { letter = "D"; } console.log("Beoordeling: " + letter + ".");',
];
