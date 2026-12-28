/* Corte de caja: diferencia entre lo contado y lo que debe haber. */
(function () {
  "use strict";
  const { pesos, numero } = window.Efrata;
  const form = document.querySelector("[data-corte]");
  if (!form) return;
  const efectivo = numero(form.dataset.efectivo);
  const salidas = numero(form.dataset.salidas);
  const fondo = form.querySelector("[data-fondo]");
  const contado = form.querySelector("[data-contado]");
  const esperadoNodo = form.querySelector("[data-esperado]");
  const diferenciaNodo = form.querySelector("[data-diferencia]");
  const caja = form.querySelector("[data-caja-diferencia]");

  function calcular() {
    const esperado = Math.round((numero(fondo.value) + efectivo - salidas) * 100) / 100;
    esperadoNodo.textContent = pesos(esperado);
    caja.classList.remove("sobra", "falta");
    if (contado.value.trim() === "") {
      diferenciaNodo.textContent = "—";
      return;
    }
    const diferencia = Math.round((numero(contado.value) - esperado) * 100) / 100;
    if (diferencia === 0) diferenciaNodo.textContent = "Cuadra";
    else {
      diferenciaNodo.textContent = `${diferencia > 0 ? "Sobran" : "Faltan"} ${pesos(Math.abs(diferencia))}`;
      caja.classList.add(diferencia > 0 ? "sobra" : "falta");
    }
  }
  fondo.addEventListener("input", calcular);
  contado.addEventListener("input", calcular);
  calcular();
})();
