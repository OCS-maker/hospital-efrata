/* Impresión del pase: registra cada impresión y marca las siguientes como REIMPRESIÓN. */
(function () {
  "use strict";
  const { pedir } = window.Efrata;
  const tickets = Array.from(document.querySelectorAll(".ticket[data-pase]"));
  const boton = document.querySelector("[data-imprimir]");
  const volver = document.querySelector("[data-volver]");
  const estado = document.querySelector("[data-estado-impresion]");
  if (!tickets.length) return;

  const ids = tickets.map((t) => Number(t.dataset.pase));
  let impresoAqui = false;

  function avisar(texto) {
    estado.textContent = texto;
    estado.hidden = false;
  }

  // Se registra justo antes de imprimir (también con Ctrl+P).
  window.addEventListener("beforeprint", () => {
    if (impresoAqui) tickets.forEach((t) => t.classList.add("es-reimpresion"));
    pedir("/caja/api/impresion/", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pases: ids }),
      keepalive: true,
    }).catch(() => avisar("No se pudo registrar la impresión. Avisa a Cierre y facturación."));
  });

  window.addEventListener("afterprint", () => {
    impresoAqui = true;
    tickets.forEach((t) => t.classList.add("es-reimpresion"));
    avisar("Listo. Si el pase salió bien, vuelve a caja. Si lo imprimes otra vez saldrá marcado como reimpresión.");
    volver.focus();
  });

  boton.addEventListener("click", () => window.print());

  if (document.body.dataset.autoImprimir === "1") {
    // Quita ?imprimir=1 para que recargar la página no vuelva a imprimir.
    history.replaceState(null, "", window.location.pathname + window.location.search.replace(/([?&])imprimir=1&?/, "$1").replace(/[?&]$/, ""));
    document.fonts.ready.then(() => setTimeout(() => window.print(), 150));
  }
})();
