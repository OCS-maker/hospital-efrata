/* Utilidades comunes del sistema (sin dependencias). */
(function () {
  "use strict";

  const csrf = () => document.querySelector('meta[name="csrf-token"]')?.content || "";

  /** fetch con CSRF; detecta sesión vencida y manda al inicio de sesión. */
  async function pedir(url, opciones = {}) {
    const cabeceras = Object.assign(
      { "X-CSRFToken": csrf(), Accept: "application/json" },
      opciones.headers || {}
    );
    const respuesta = await fetch(url, Object.assign({}, opciones, { headers: cabeceras, credentials: "same-origin" }));
    const tipo = respuesta.headers.get("content-type") || "";
    if (respuesta.status === 401 || (respuesta.redirected && respuesta.url.includes("/cuenta/entrar/"))) {
      window.location.href = "/cuenta/entrar/?inactividad=1";
      throw new Error("sesion");
    }
    if (respuesta.status === 403) {
      throw new Error("Tu usuario no tiene permiso para esta acción.");
    }
    if (!tipo.includes("application/json")) {
      if (opciones.html) return respuesta.text();
      throw new Error("Respuesta inesperada del servidor. Recarga la página.");
    }
    const datos = await respuesta.json();
    datos._status = respuesta.status;
    return datos;
  }

  const formatoPesos = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN", minimumFractionDigits: 2 });
  const pesos = (valor) => formatoPesos.format(Number(valor || 0));

  /** Convierte texto a número (acepta "1,250.50" o "$1250"). */
  const numero = (texto) => {
    const limpio = String(texto ?? "").replace(/[$,\s]/g, "");
    const n = Number.parseFloat(limpio);
    return Number.isFinite(n) ? n : 0;
  };

  const escapar = (texto) =>
    String(texto ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /** Retrasa una función hasta que el usuario deja de escribir. */
  const esperar = (fn, ms = 250) => {
    let t;
    return (...args) => {
      clearTimeout(t);
      t = setTimeout(() => fn(...args), ms);
    };
  };

  /** Ejecuta `fn` cada `ms` mientras la pestaña está visible. */
  function cadaCierto(fn, ms) {
    let id = null;
    const iniciar = () => {
      if (id === null) id = setInterval(fn, ms);
    };
    const detener = () => {
      clearInterval(id);
      id = null;
    };
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) detener();
      else {
        fn();
        iniciar();
      }
    });
    iniciar();
  }

  // Cerrar el menú de usuario al hacer clic fuera o con Escape.
  document.addEventListener("click", (e) => {
    document.querySelectorAll("details[data-menu][open]").forEach((d) => {
      if (!d.contains(e.target)) d.removeAttribute("open");
    });
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") document.querySelectorAll("details[data-menu][open]").forEach((d) => d.removeAttribute("open"));
  });

  // Botones que piden confirmación: <button data-confirmar="¿Seguro?">
  document.addEventListener("submit", (e) => {
    const boton = e.submitter;
    const mensaje = boton?.dataset.confirmar || e.target.dataset.confirmar;
    if (mensaje && !window.confirm(mensaje)) e.preventDefault();
  });

  // Diálogos: <button data-abrir="id-dialogo"> y <button data-cerrar>
  document.addEventListener("click", (e) => {
    const abrir = e.target.closest("[data-abrir]");
    if (abrir) {
      const dialogo = document.getElementById(abrir.dataset.abrir);
      dialogo?.showModal();
      dialogo?.querySelector("input, textarea, select")?.focus();
    }
    const cerrar = e.target.closest("[data-cerrar]");
    if (cerrar) cerrar.closest("dialog")?.close();
    if (e.target.closest("[data-imprimir-pagina]")) window.print();
  });

  /** <svg> de un ícono del juego del sistema. */
  const icono = (nombre, clase = "") =>
    `<svg class="icono ${clase}" aria-hidden="true" focusable="false"><use href="${document.body.dataset.iconos}#${nombre}"></use></svg>`;

  window.Efrata = { pedir, pesos, numero, escapar, esperar, cadaCierto, csrf, icono };
})();
