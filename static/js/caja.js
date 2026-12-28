/* Caja: cola en tiempo real y formulario de cobro. */
(function () {
  "use strict";
  const { pedir, pesos, numero, escapar, cadaCierto, icono } = window.Efrata;
  const $ = (sel, raiz = document) => raiz.querySelector(sel);
  const $$ = (sel, raiz = document) => Array.from(raiz.querySelectorAll(sel));

  const raiz = $("[data-caja]");
  const listaCola = $("[data-cola]");
  const panel = $("[data-panel]");
  const contador = $("[data-contador]");
  const indicador = $("[data-en-vivo]");
  let conocidos = new Set();
  let primeraCarga = true;
  let seleccionado = Number(raiz.dataset.seleccionado) || null;
  let enviando = false;

  /* ---------------- Cola ---------------- */
  function pintarCola(cola) {
    contador.textContent = cola.length;
    document.title = `${cola.length ? `(${cola.length}) ` : ""}Caja · Hospital Efrata`;
    if (!cola.length) {
      listaCola.innerHTML = `<li class="cola__vacia">${icono("check", "grande")}<br><strong>No hay pacientes esperando.</strong><br>Cuando recepción registre a alguien aparecerá aquí.</li>`;
    } else {
      listaCola.innerHTML = cola.map((r) => {
        const nuevo = !primeraCarga && !conocidos.has(r.id);
        const espera = r.espera_min >= 15 ? `<span class="espera-larga">${r.espera_min} min</span>` : `${r.espera_min} min`;
        return `<li><button type="button" class="cola__item${nuevo ? " nuevo" : ""}" data-registro="${r.id}" aria-current="${r.id === seleccionado}">
          <div class="fila entre"><span class="nombre">${escapar(r.paciente)}</span>
            ${r.estado === "PARCIAL" ? '<span class="estado estado-PARCIAL">Saldo</span>' : ""}</div>
          <div class="meta"><span>${escapar(r.hora)} · espera ${espera}${r.de_otro_dia ? " · de otro día" : ""}</span><span>${escapar(r.recepcionista)}</span></div>
          <ul class="servicios">${r.servicios.map((s) => `<li><b>${escapar(s.area)}</b> · ${escapar(s.concepto)}</li>`).join("")}</ul>
          <div class="meta"><span>${escapar(r.empresa)}</span><span class="total">${r.estado === "PARCIAL" ? "Resta " + pesos(numero(r.saldo)) : pesos(numero(r.total))}</span></div>
        </button></li>`;
      }).join("");
    }
    if (seleccionado && !cola.some((r) => r.id === seleccionado) && !enviando && $("[data-form-cobro]", panel)) {
      panel.insertAdjacentHTML("afterbegin",
        `<div class="aviso aviso-advertencia separacion-abajo" role="status">${icono("alerta")}<div>Este registro ya no está en la cola: otra caja lo cobró o se canceló.</div></div>`);
      $$("[data-cobrar]", panel).forEach((b) => (b.disabled = true));
      seleccionado = null;
    }
    conocidos = new Set(cola.map((r) => r.id));
    primeraCarga = false;
  }

  async function refrescar() {
    try {
      const datos = await pedir("/caja/api/cola/", { headers: { "X-Consulta-Automatica": "1" } });
      pintarCola(datos.cola || []);
      indicador.classList.remove("sin-conexion");
      indicador.textContent = `Al momento · ${datos.hora || ""}`;
    } catch (error) {
      indicador.classList.add("sin-conexion");
      indicador.textContent = "Sin conexión";
    }
  }

  listaCola.addEventListener("click", (e) => {
    const boton = e.target.closest("[data-registro]");
    if (boton) abrir(Number(boton.dataset.registro));
  });

  async function abrir(id) {
    seleccionado = id;
    $$("[data-registro]", listaCola).forEach((b) => b.setAttribute("aria-current", String(Number(b.dataset.registro) === id)));
    panel.innerHTML = '<div class="tarjeta vacio">Cargando…</div>';
    try {
      const html = await pedir(`/caja/registro/${id}/`, { headers: { "X-Fragmento": "1", Accept: "text/html" }, html: true });
      panel.innerHTML = html;
      prepararFormulario($("[data-form-cobro]", panel));
      history.replaceState(null, "", `?registro=${id}`);
      $("[data-form-cobro] input[data-monto]", panel)?.focus();
    } catch (error) {
      if (error.message !== "sesion") {
        panel.innerHTML = `<div class="aviso aviso-error">${icono("alerta")}<div>${escapar(error.message)}</div></div>`;
      }
    }
  }

  /* ---------------- Formulario de cobro ---------------- */
  const PISTAS = {
    EFECTIVO: "",
    DEBITO: "Autorización de la terminal",
    CREDITO: "Autorización de la terminal",
    TRANSFERENCIA: "Folio o clave de rastreo",
    ASEGURADORA: "Póliza o autorización",
  };

  function prepararFormulario(form) {
    if (!form) return;
    const maximo = numero(form.dataset.descuentoMax);
    const puedeAutorizar = form.dataset.puedeAutorizar === "1";

    $$("[data-pase]", form).forEach((bloque) => {
      const incluir = $("[data-incluir]", bloque);
      if (!incluir) return;
      const lineas = $$("[data-linea]", bloque);
      const primerMonto = $("[data-monto]", lineas[0]);
      primerMonto.dataset.automatico = "1";

      incluir.addEventListener("change", () => {
        bloque.classList.toggle("excluido", !incluir.checked);
        recalcular(form, maximo, puedeAutorizar);
      });
      $("[data-descuento]", bloque)?.addEventListener("input", () => recalcular(form, maximo, puedeAutorizar));
      $("[data-honorario]", bloque)?.addEventListener("input", () => recalcular(form, maximo, puedeAutorizar));
      $("[data-directo]", bloque)?.addEventListener("change", () => recalcular(form, maximo, puedeAutorizar));
      $$("[data-monto]", bloque).forEach((m) =>
        m.addEventListener("input", () => {
          m.dataset.automatico = "0";
          recalcular(form, maximo, puedeAutorizar);
        })
      );
      $$("[data-metodo]", bloque).forEach((sel) => {
        sel.addEventListener("change", () => {
          const ref = $("[data-ref]", sel.closest("[data-linea]"));
          ref.placeholder = PISTAS[sel.value] || "Autorización o folio";
          recalcular(form, maximo, puedeAutorizar);
        });
      });
      // Dividir: la línea nueva toma sola lo que falta; la cajera ajusta la primera.
      $("[data-dividir]", bloque).addEventListener("click", () => {
        const oculta = lineas.find((l) => l.hidden);
        if (!oculta) return;
        oculta.hidden = false;
        primerMonto.dataset.automatico = "0";
        $("[data-monto]", oculta).dataset.automatico = "1";
        $("[data-metodo]", oculta).value = "DEBITO";
        $("[data-metodo]", oculta).dispatchEvent(new Event("change"));
        primerMonto.focus();
        primerMonto.select();
        if (!lineas.some((l) => l.hidden)) $("[data-dividir]", bloque).hidden = true;
      });
      $$("[data-quitar-linea]", bloque).forEach((b) =>
        b.addEventListener("click", () => {
          const linea = b.closest("[data-linea]");
          linea.hidden = true;
          $("[data-monto]", linea).value = "";
          $("[data-monto]", linea).dataset.automatico = "0";
          $("[data-ref]", linea).value = "";
          $("[data-dividir]", bloque).hidden = false;
          if (lineas.filter((l) => !l.hidden).length === 1) primerMonto.dataset.automatico = "1";
          recalcular(form, maximo, puedeAutorizar);
        })
      );
      $("[data-anticipo]", bloque).addEventListener("change", () => recalcular(form, maximo, puedeAutorizar));
    });

    $("[data-forma-todos]", form)?.addEventListener("change", (e) => {
      $$("[data-pase]", form).forEach((bloque) => {
        const sel = $("[data-linea] [data-metodo]", bloque);
        if (sel) {
          sel.value = e.target.value;
          sel.dispatchEvent(new Event("change"));
        }
      });
    });
    $("[data-recibido]", form)?.addEventListener("input", () => recalcular(form, maximo, puedeAutorizar));

    form.addEventListener("submit", (e) => {
      if (!recalcular(form, maximo, puedeAutorizar)) {
        e.preventDefault();
        return;
      }
      enviando = true;
      const boton = $("[data-cobrar]", form);
      boton.disabled = true;
      boton.textContent = "Cobrando…";
    });
    recalcular(form, maximo, puedeAutorizar);
  }

  /** Mismo cálculo que Pase.calcular_total() en el servidor. */
  function totalPase(bloque) {
    if (bloque.dataset.primerCobro !== "1") return numero(bloque.dataset.saldo);
    const costo = numero(bloque.dataset.costo);
    const descuento = Math.min(Math.max(numero($("[data-descuento]", bloque)?.value), 0), 100);
    let total = Math.round(costo * (100 - descuento)) / 100;
    if ($("[data-directo]", bloque)?.checked) {
      total = Math.max(total - numero($("[data-honorario]", bloque)?.value), 0);
    }
    return Math.round(total * 100) / 100;
  }

  function pagadoPase(bloque) {
    return $$("[data-linea]", bloque)
      .filter((l) => !l.hidden)
      .reduce((s, l) => s + numero($("[data-monto]", l).value), 0);
  }

  function recalcular(form, maximo, puedeAutorizar) {
    let valido = true;
    let totalCobrar = 0;
    let efectivo = 0;
    let algunIncluido = false;

    $$("[data-pase]", form).forEach((bloque) => {
      const incluir = $("[data-incluir]", bloque);
      if (!incluir) return;
      const error = $("[data-error-pase]", bloque);
      error.hidden = true;
      if (!incluir.checked) return;
      algunIncluido = true;

      const total = totalPase(bloque);
      $("[data-mostrar-total]", bloque).textContent = pesos(total);
      const descuentoInput = $("[data-descuento]", bloque);
      const descuento = numero(descuentoInput?.value);
      const motivo = $("[data-motivo]", bloque);
      if (motivo) motivo.hidden = !(descuento > 0);

      const primer = $("[data-linea] [data-monto]", bloque);
      if (primer.dataset.automatico === "1") primer.value = total.toFixed(2);
      const visibles = $$("[data-linea]", bloque).filter((l) => !l.hidden);
      const ultima = $("[data-monto]", visibles[visibles.length - 1]);
      if (visibles.length > 1 && ultima.dataset.automatico === "1") {
        const otros = visibles.slice(0, -1).reduce((s, l) => s + numero($("[data-monto]", l).value), 0);
        ultima.value = Math.max(Math.round((total - otros) * 100) / 100, 0).toFixed(2);
      }

      const pagado = pagadoPase(bloque);
      const anticipo = $("[data-anticipo]", bloque).checked;
      const mensajes = [];
      if (descuento < 0 || descuento > 100) mensajes.push("El descuento debe estar entre 0 y 100 %.");
      else if (descuento > maximo && !puedeAutorizar) mensajes.push(`Un descuento mayor a ${maximo} % lo autoriza Cierre y facturación.`);
      if (descuento > 0 && !$("input", motivo || bloque)?.value.trim()) mensajes.push("Escribe el motivo del descuento.");
      if ($("[data-directo]", bloque)?.checked && numero($("[data-honorario]", bloque)?.value) <= 0) {
        mensajes.push("Escribe el honorario que el paciente le paga al médico.");
      }
      const diferencia = Math.round((total - pagado) * 100) / 100;
      if (diferencia < 0) mensajes.push(`El pago supera el total por ${pesos(-diferencia)}.`);
      else if (diferencia > 0 && !anticipo) mensajes.push(`Faltan ${pesos(diferencia)}. Divide el pago o márcalo como anticipo.`);
      else if (anticipo && pagado <= 0) mensajes.push("Escribe el monto del anticipo.");
      if (mensajes.length) {
        error.textContent = mensajes.join(" ");
        error.hidden = false;
        valido = false;
      }
      totalCobrar += pagado;
      $$("[data-linea]", bloque)
        .filter((l) => !l.hidden && $("[data-metodo]", l).value === "EFECTIVO")
        .forEach((l) => (efectivo += numero($("[data-monto]", l).value)));
    });

    const totalNodo = $("[data-total-cobrar]", form);
    if (totalNodo) totalNodo.textContent = pesos(totalCobrar);
    const recibidoInput = $("[data-recibido]", form);
    const cajaCambio = $("[data-caja-cambio]", form);
    if (recibidoInput && cajaCambio) {
      const recibido = numero(recibidoInput.value);
      const cambio = Math.round((recibido - efectivo) * 100) / 100;
      cajaCambio.classList.toggle("cambio", recibidoInput.value !== "" && cambio >= 0);
      cajaCambio.classList.toggle("falta", recibidoInput.value !== "" && cambio < 0);
      $("[data-etiqueta-cambio]", form).textContent = cambio < 0 && recibidoInput.value !== "" ? "Falta en efectivo" : "Cambio";
      $("[data-cambio]", form).textContent = recibidoInput.value === "" ? pesos(0) : pesos(Math.abs(cambio));
    }
    const boton = $("[data-cobrar]", form);
    if (boton && !enviando) boton.disabled = !valido || !algunIncluido;
    return valido && algunIncluido;
  }

  /* ---------------- Inicio ---------------- */
  pintarCola(JSON.parse(document.getElementById("cola-inicial").textContent).cola || []);
  cadaCierto(refrescar, 3000);
  if (seleccionado) abrir(seleccionado);
})();
