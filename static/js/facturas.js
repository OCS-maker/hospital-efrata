/* Facturas: suma de los pases elegidos para la factura. */
(function () {
  "use strict";
  const { pesos, numero } = window.Efrata;
  const form = document.querySelector("[data-factura]");
  if (!form) return;
  const casillas = Array.from(form.querySelectorAll('input[name="pases"]'));
  const texto = form.querySelector("[data-seleccion]");
  const total = form.querySelector("[data-total-seleccion]");
  const boton = form.querySelector("[data-capturar]");

  function actualizar() {
    const elegidas = casillas.filter((c) => c.checked);
    texto.textContent = elegidas.length
      ? `${elegidas.length} pase${elegidas.length === 1 ? "" : "s"} en esta factura`
      : "Ningún pase seleccionado";
    total.textContent = pesos(elegidas.reduce((s, c) => s + numero(c.dataset.monto), 0));
    boton.disabled = elegidas.length === 0;
    casillas.forEach((c) => c.closest("tr").classList.toggle("seleccionada", c.checked));
  }
  casillas.forEach((c) => c.addEventListener("change", actualizar));
  form.querySelectorAll(".mayusculas").forEach((input) =>
    input.addEventListener("blur", () => (input.value = input.value.toUpperCase().trim()))
  );
  actualizar();
})();
