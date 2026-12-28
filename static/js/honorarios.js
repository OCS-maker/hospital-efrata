/* Honorarios: suma de lo seleccionado para pagar. */
(function () {
  "use strict";
  const { pesos, numero } = window.Efrata;
  const form = document.querySelector("[data-honorarios]");
  if (!form) return;
  const casillas = Array.from(form.querySelectorAll('input[name="pases"]'));
  const todos = form.querySelector("[data-todos]");
  const boton = form.querySelector("[data-pagar]");
  const texto = form.querySelector("[data-seleccion]");
  const total = form.querySelector("[data-total-seleccion]");
  if (!casillas.length || !boton) return;

  function actualizar() {
    const elegidas = casillas.filter((c) => c.checked);
    const suma = elegidas.reduce((s, c) => s + numero(c.dataset.monto), 0);
    texto.textContent = elegidas.length
      ? `${elegidas.length} honorario${elegidas.length === 1 ? "" : "s"} seleccionado${elegidas.length === 1 ? "" : "s"}`
      : "Nada seleccionado";
    total.textContent = pesos(suma);
    boton.disabled = elegidas.length === 0;
    if (todos) {
      todos.checked = elegidas.length === casillas.length;
      todos.indeterminate = elegidas.length > 0 && elegidas.length < casillas.length;
    }
    casillas.forEach((c) => c.closest("tr").classList.toggle("seleccionada", c.checked));
  }
  casillas.forEach((c) => c.addEventListener("change", actualizar));
  todos?.addEventListener("change", () => {
    casillas.forEach((c) => (c.checked = todos.checked));
    actualizar();
  });
  actualizar();
})();
