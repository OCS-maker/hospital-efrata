/* Pantalla de recepción: buscar o dar de alta al paciente, armar los servicios
   y enviarlos a caja. Los precios se muestran como referencia; el servidor
   siempre toma los del catálogo. */
(function () {
  "use strict";
  const { pedir, pesos, numero, escapar, esperar, cadaCierto, icono } = window.Efrata;

  const catalogo = JSON.parse(document.getElementById("catalogo").textContent);
  const $ = (sel, raiz = document) => raiz.querySelector(sel);
  const $$ = (sel, raiz = document) => Array.from(raiz.querySelectorAll(sel));

  const estudiosPorId = new Map(catalogo.estudios.map((e) => [e.id, e]));
  const medicosPorId = new Map(catalogo.medicos.map((m) => [m.id, m]));
  const areasPorId = new Map(catalogo.especialidades.map((a) => [a.id, a]));

  const estado = {
    paciente: null,      // paciente elegido del directorio
    nuevo: false,        // capturando paciente nuevo
    confirmarNuevo: false,
    similaresAltos: false,
    servicios: [],       // [{especialidad_id, medico_id, estudios:[ids], conceptos_libres:[{descripcion, precio}]}]
    enviando: false,
  };

  /* ---------------- Pestañas ---------------- */
  const pestanas = $$('[role="tab"]');
  function activarPestana(pestana) {
    pestanas.forEach((p) => {
      const activa = p === pestana;
      p.setAttribute("aria-selected", String(activa));
      p.tabIndex = activa ? 0 : -1;
      document.getElementById(p.getAttribute("aria-controls")).hidden = !activa;
    });
  }
  pestanas.forEach((p, i) => {
    p.addEventListener("click", () => activarPestana(p));
    p.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      const siguiente = pestanas[(i + (e.key === "ArrowRight" ? 1 : pestanas.length - 1)) % pestanas.length];
      siguiente.focus();
      activarPestana(siguiente);
    });
  });

  /* ---------------- Opciones de selects ---------------- */
  const selArea = $("#s-area");
  const selMedico = $("#s-medico");
  const selEmpresa = $("#v-empresa");
  const selRecomendacion = $("#v-recomendacion");
  catalogo.especialidades.forEach((a) => selArea.add(new Option(a.nombre, a.id)));
  catalogo.empresas.forEach((e) => selEmpresa.add(new Option(e.nombre, e.id)));
  selEmpresa.value = String(catalogo.particular_id);
  catalogo.recomendaciones.forEach((r) => selRecomendacion.add(new Option(r.nombre, r.id)));

  /* ---------------- Búsqueda de paciente ---------------- */
  const inputBuscar = $("#buscar-paciente");
  const listaResultados = $("#resultados-paciente");
  let resultados = [];
  let indiceActivo = -1;

  function mostrarResultados(lista, texto) {
    resultados = lista;
    indiceActivo = lista.length ? 0 : -1;
    if (!texto) {
      listaResultados.hidden = true;
      inputBuscar.setAttribute("aria-expanded", "false");
      return;
    }
    listaResultados.innerHTML = lista.length
      ? lista.map((p, i) => `
          <li role="option" id="op-${p.id}" data-indice="${i}" aria-selected="${i === 0}">
            <span class="id">${p.id}</span>
            <span><strong>${escapar(p.nombre_completo)}</strong><br>
              <span class="detalle">${escapar([p.edad, p.telefono, p.municipio].filter(Boolean).join(" · ") || "Sin más datos")}</span></span>
            <span class="detalle">${escapar(p.empresa)}</span>
          </li>`).join("")
      : `<li class="sin-resultados" role="option" aria-disabled="true">No encontramos a «${escapar(texto)}». Revisa la ortografía o da de alta un paciente nuevo.</li>`;
    listaResultados.hidden = false;
    inputBuscar.setAttribute("aria-expanded", "true");
    actualizarActivo();
  }

  function actualizarActivo() {
    $$("li[data-indice]", listaResultados).forEach((li) => {
      const activo = Number(li.dataset.indice) === indiceActivo;
      li.setAttribute("aria-selected", String(activo));
      if (activo) {
        inputBuscar.setAttribute("aria-activedescendant", li.id);
        li.scrollIntoView({ block: "nearest" });
      }
    });
  }

  const buscarPacientes = esperar(async () => {
    const texto = inputBuscar.value.trim();
    const soloDigitos = /^\d+$/.test(texto.replace(/[\s-]/g, ""));
    if (!texto || (!soloDigitos && texto.length < 3)) {
      mostrarResultados([], "");
      return;
    }
    try {
      const datos = await pedir(`/pacientes/api/buscar/?q=${encodeURIComponent(texto)}`);
      if (inputBuscar.value.trim() === texto) mostrarResultados(datos.resultados || [], texto);
    } catch (error) {
      if (error.message !== "sesion") mostrarResultados([], texto);
    }
  }, 220);

  inputBuscar.addEventListener("input", buscarPacientes);
  inputBuscar.addEventListener("keydown", (e) => {
    if (listaResultados.hidden || !resultados.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      indiceActivo = Math.min(indiceActivo + 1, resultados.length - 1);
      actualizarActivo();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      indiceActivo = Math.max(indiceActivo - 1, 0);
      actualizarActivo();
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (indiceActivo >= 0) elegirPaciente(resultados[indiceActivo]);
    } else if (e.key === "Escape") {
      mostrarResultados([], "");
    }
  });
  listaResultados.addEventListener("mousedown", (e) => {
    const li = e.target.closest("li[data-indice]");
    if (li) {
      e.preventDefault();
      elegirPaciente(resultados[Number(li.dataset.indice)]);
    }
  });
  inputBuscar.addEventListener("blur", () => setTimeout(() => mostrarResultados([], ""), 150));

  function elegirPaciente(p) {
    estado.paciente = p;
    estado.nuevo = false;
    estado.confirmarNuevo = false;
    mostrarResultados([], "");
    inputBuscar.value = "";
    $("[data-modo-buscar]").hidden = true;
    $("[data-paciente-nuevo]").hidden = true;
    const ficha = $("[data-paciente-elegido]");
    ficha.hidden = false;
    $('[data-p="id"]', ficha).textContent = p.id;
    $('[data-p="nombre"]', ficha).textContent = p.nombre_completo;
    $('[data-p="datos"]', ficha).textContent =
      [p.edad, p.telefono && `Tel. ${p.telefono}`, p.municipio, p.empresa].filter(Boolean).join(" · ") || "Sin más datos en el directorio";
    selEmpresa.value = String(p.empresa_id || catalogo.particular_id);
    $("#v-titular").value = p.titular || "MISMO";
    selRecomendacion.value = p.recomendacion_id ? String(p.recomendacion_id) : "";
    $("[data-aviso-privacidad]").hidden = !!p.acepta_aviso_privacidad;
    $("#acepta-aviso").checked = false;
    activarPestana($("#tab-registro"));
    ocultarError();
    actualizarEnvio();
  }

  $('[data-accion="cambiar-paciente"]').addEventListener("click", () => {
    estado.paciente = null;
    $("[data-paciente-elegido]").hidden = true;
    $("[data-modo-buscar]").hidden = false;
    $("[data-aviso-privacidad]").hidden = true;
    inputBuscar.focus();
    actualizarEnvio();
  });

  /* ---------------- Paciente nuevo ---------------- */
  const camposNuevo = $("[data-paciente-nuevo]");
  const cajaSimilares = $("[data-similares]");

  $('[data-accion="nuevo-paciente"]').addEventListener("click", () => {
    estado.nuevo = true;
    estado.paciente = null;
    $("[data-modo-buscar]").hidden = true;
    camposNuevo.hidden = false;
    $("[data-aviso-privacidad]").hidden = false;
    const texto = inputBuscar.value.trim();
    if (texto && !/\d/.test(texto)) {
      // Propone apellidos y nombre a partir de lo que se buscó: PATERNO MATERNO NOMBRE
      const partes = texto.toUpperCase().split(/\s+/);
      if (partes.length >= 3) {
        $("#p-paterno").value = partes[0];
        $("#p-materno").value = partes[1];
        $("#p-nombre").value = partes.slice(2).join(" ");
      } else if (partes.length === 2) {
        $("#p-paterno").value = partes[0];
        $("#p-nombre").value = partes[1];
      }
    }
    inputBuscar.value = "";
    $("#p-nombre").focus();
    revisarSimilares();
    actualizarEnvio();
  });

  $('[data-accion="cancelar-nuevo"]').addEventListener("click", () => {
    estado.nuevo = false;
    camposNuevo.hidden = true;
    $("[data-modo-buscar]").hidden = false;
    $("[data-aviso-privacidad]").hidden = true;
    cajaSimilares.hidden = true;
    inputBuscar.focus();
    actualizarEnvio();
  });

  function datosNuevo() {
    const datos = {};
    $$("input[name], select[name]", camposNuevo).forEach((campo) => {
      if (campo.type === "radio") {
        if (campo.checked) datos[campo.name] = campo.value;
      } else {
        datos[campo.name] = campo.value.trim();
      }
    });
    datos.empresa = selEmpresa.value;
    datos.recomendacion = selRecomendacion.value;
    datos.titular = $("#v-titular").value.trim() || "MISMO";
    return datos;
  }

  function edadDesde(fechaTexto) {
    if (!fechaTexto) return null;
    const n = new Date(`${fechaTexto}T12:00:00`);
    if (Number.isNaN(n.getTime())) return null;
    const hoy = new Date();
    let edad = hoy.getFullYear() - n.getFullYear();
    const m = hoy.getMonth() - n.getMonth();
    if (m < 0 || (m === 0 && hoy.getDate() < n.getDate())) edad -= 1;
    return edad;
  }

  $("#p-nacimiento").addEventListener("change", (e) => {
    const edad = edadDesde(e.target.value);
    $("[data-campo-tutor]").hidden = !(edad !== null && edad < 18);
  });

  const revisarSimilares = esperar(async () => {
    if (!estado.nuevo) return;
    const d = datosNuevo();
    if ((d.nombre || "").length < 2 || (d.apellido_paterno || "").length < 2) {
      cajaSimilares.hidden = true;
      estado.similaresAltos = false;
      actualizarEnvio();
      return;
    }
    const q = new URLSearchParams({
      nombre: d.nombre, apellido_paterno: d.apellido_paterno, apellido_materno: d.apellido_materno || "",
      fecha_nacimiento: d.fecha_nacimiento || "", telefono: d.telefono || "", curp: d.curp || "",
    });
    try {
      const datos = await pedir(`/pacientes/api/similares/?${q}`);
      pintarSimilares(datos.similares || []);
    } catch (error) {
      /* sin conexión: se revisa de nuevo al enviar */
    }
  }, 450);

  camposNuevo.addEventListener("input", (e) => {
    if (["nombre", "apellido_paterno", "apellido_materno", "fecha_nacimiento", "telefono", "curp"].includes(e.target.name)) {
      revisarSimilares();
    }
    e.target.closest(".campo")?.classList.remove("error");
    e.target.closest(".campo")?.querySelector(".mensaje-error")?.remove();
    actualizarEnvio();
  });

  function pintarSimilares(lista) {
    estado.similaresAltos = lista.some((s) => s.nivel === "alto");
    if (!estado.similaresAltos) estado.confirmarNuevo = false;
    if (!lista.length) {
      cajaSimilares.hidden = true;
      actualizarEnvio();
      return;
    }
    cajaSimilares.classList.toggle("alto", estado.similaresAltos);
    cajaSimilares.innerHTML = `
      <strong>${estado.similaresAltos ? "Este paciente parece estar ya registrado" : "Hay pacientes con un nombre parecido"}</strong>
      <p class="chico tenue">Si es alguno de ellos, úsalo para no duplicar su historial.</p>
      <ul>${lista.map((s, i) => `
        <li>
          <div><strong>ID ${s.id} · ${escapar(s.nombre_completo)}</strong>
            <div class="razones">${escapar([s.edad, s.telefono && "Tel. " + s.telefono, s.municipio].filter(Boolean).join(" · "))}</div>
            <div class="razones">${escapar(s.razones.join(" · "))}</div></div>
          <button type="button" class="boton boton-secundario boton-chico" data-usar="${i}">Usar este</button>
        </li>`).join("")}</ul>
      ${estado.similaresAltos ? `
        <label class="casilla separacion-arriba"><input type="checkbox" data-confirmar-nuevo ${estado.confirmarNuevo ? "checked" : ""}>
          <span>Revisé la lista con el paciente y <strong>es otra persona</strong>.</span></label>` : ""}`;
    cajaSimilares.hidden = false;
    $$("[data-usar]", cajaSimilares).forEach((b) =>
      b.addEventListener("click", () => {
        camposNuevo.hidden = true;
        cajaSimilares.hidden = true;
        elegirPaciente(lista[Number(b.dataset.usar)]);
      })
    );
    $("[data-confirmar-nuevo]", cajaSimilares)?.addEventListener("change", (e) => {
      estado.confirmarNuevo = e.target.checked;
      actualizarEnvio();
    });
    actualizarEnvio();
  }

  /* ---------------- Servicios ---------------- */
  const cajaEstudios = $("[data-estudios]");
  const listaEstudios = $("[data-lista-estudios]");
  const filtroEstudios = $("[data-filtro-estudios]");
  const libre = $("[data-libre]");
  const botonAgregar = $('[data-accion="agregar-servicio"]');

  function medicosDeArea(areaId) {
    const propios = catalogo.medicos.filter((m) => m.especialidades.includes(areaId));
    return propios.length ? propios : catalogo.medicos;
  }

  selArea.addEventListener("change", () => {
    const areaId = Number(selArea.value);
    selMedico.innerHTML = '<option value="">Sin asignar</option>';
    if (!areaId) {
      selMedico.disabled = true;
      cajaEstudios.hidden = true;
      libre.hidden = true;
      actualizarAgregar();
      return;
    }
    medicosDeArea(areaId).forEach((m) => selMedico.add(new Option(`${m.clave} · ${m.nombre}`, m.id)));
    selMedico.disabled = false;
    filtroEstudios.value = "";
    pintarEstudios();
    cajaEstudios.hidden = false;
    libre.hidden = false;
    actualizarAgregar();
  });

  function pintarEstudios() {
    const areaId = Number(selArea.value);
    const filtro = filtroEstudios.value.trim().toUpperCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    const marcados = new Set($$("input:checked", listaEstudios).map((i) => Number(i.value)));
    const lista = catalogo.estudios.filter((e) => {
      if (e.especialidad_id !== areaId) return false;
      if (!filtro) return true;
      const nombre = e.nombre.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
      return nombre.includes(filtro) || (e.clave || "").includes(filtro);
    });
    listaEstudios.innerHTML = lista.length
      ? lista.map((e) => `
          <li><label>
            <input type="checkbox" value="${e.id}" ${marcados.has(e.id) ? "checked" : ""}>
            <span>${escapar(e.nombre)}${e.tiempo_entrega ? `<br><small class="tenue">Entrega: ${escapar(e.tiempo_entrega)}</small>` : ""}</span>
            <span class="precio">${pesos(e.precio)}</span>
          </label></li>`).join("")
      : `<li class="estudios__vacio">${filtro ? "Ningún estudio coincide con el filtro." : "Esta área no tiene estudios en el catálogo. Usa un concepto libre."}</li>`;
  }

  filtroEstudios.addEventListener("input", pintarEstudios);
  listaEstudios.addEventListener("change", (e) => {
    const estudio = estudiosPorId.get(Number(e.target.value));
    if (e.target.checked && estudio?.medico_sugerido_id && !selMedico.value) {
      selMedico.value = String(estudio.medico_sugerido_id);
    }
    actualizarAgregar();
  });
  $("#l-descripcion").addEventListener("input", actualizarAgregar);
  $("#l-precio").addEventListener("input", actualizarAgregar);

  function seleccionActual() {
    const estudios = $$("input:checked", listaEstudios).map((i) => Number(i.value));
    const descripcion = $("#l-descripcion").value.trim();
    const precio = $("#l-precio").value.trim();
    const libres = descripcion ? [{ descripcion, precio: precio || "0" }] : [];
    return { estudios, libres };
  }

  function actualizarAgregar() {
    const { estudios, libres } = seleccionActual();
    const subtotal = estudios.reduce((s, id) => s + numero(estudiosPorId.get(id).precio), 0) +
      libres.reduce((s, l) => s + numero(l.precio), 0);
    botonAgregar.disabled = !selArea.value || (!estudios.length && !libres.length);
    $("[data-subtotal-area]").textContent = estudios.length || libres.length
      ? `${estudios.length + libres.length} concepto(s) · ${pesos(subtotal)}` : "";
  }

  botonAgregar.addEventListener("click", () => {
    const { estudios, libres } = seleccionActual();
    const especialidad_id = Number(selArea.value);
    const medico_id = selMedico.value ? Number(selMedico.value) : null;
    const existente = estado.servicios.find((s) => s.especialidad_id === especialidad_id && s.medico_id === medico_id);
    if (existente) {
      estudios.forEach((id) => { if (!existente.estudios.includes(id)) existente.estudios.push(id); });
      existente.conceptos_libres.push(...libres);
    } else {
      estado.servicios.push({ especialidad_id, medico_id, estudios, conceptos_libres: libres });
    }
    selArea.value = "";
    selArea.dispatchEvent(new Event("change"));
    $("#l-descripcion").value = "";
    $("#l-precio").value = "";
    libre.open = false;
    pintarResumen();
    selArea.focus();
  });

  function subtotalServicio(s) {
    return s.estudios.reduce((t, id) => t + numero(estudiosPorId.get(id)?.precio), 0) +
      s.conceptos_libres.reduce((t, l) => t + numero(l.precio), 0);
  }

  function pintarResumen() {
    const cuerpo = $("[data-resumen]");
    cuerpo.innerHTML = estado.servicios.map((s, i) => {
      const area = areasPorId.get(s.especialidad_id)?.nombre || "";
      const medico = s.medico_id ? medicosPorId.get(s.medico_id)?.clave || "" : "Sin asignar";
      const conceptos = [
        ...s.estudios.map((id) => estudiosPorId.get(id)?.nombre),
        ...s.conceptos_libres.map((l) => `${l.descripcion.toUpperCase()} (precio a mano)`),
      ];
      return `<tr>
        <td><strong>${escapar(area)}</strong><br><span class="chico tenue">${escapar(conceptos.join(", "))}</span></td>
        <td>${escapar(medico)}</td>
        <td class="derecha num">${pesos(subtotalServicio(s))}</td>
        <td><button type="button" class="quitar" data-quitar="${i}" aria-label="Quitar ${escapar(area)}">${icono("x", "chico")}</button></td>
      </tr>`;
    }).join("");
    $("[data-resumen-vacio]").hidden = estado.servicios.length > 0;
    $("[data-total]").textContent = pesos(estado.servicios.reduce((t, s) => t + subtotalServicio(s), 0));
    $$("[data-quitar]", cuerpo).forEach((b) =>
      b.addEventListener("click", () => {
        estado.servicios.splice(Number(b.dataset.quitar), 1);
        pintarResumen();
      })
    );
    actualizarEnvio();
  }

  /* ---------------- Envío ---------------- */
  const botonEnviar = $("[data-enviar]");
  const cajaError = $("[data-error]");

  function pacienteListo() {
    if (estado.paciente) return true;
    if (!estado.nuevo) return false;
    const d = datosNuevo();
    if (!d.nombre || !d.apellido_paterno) return false;
    if (estado.similaresAltos && !estado.confirmarNuevo) return false;
    return true;
  }

  function actualizarEnvio() {
    botonEnviar.disabled = estado.enviando || !pacienteListo() || estado.servicios.length === 0;
  }

  function mostrarError(mensaje) {
    cajaError.innerHTML = `${icono("alerta")}<div>${escapar(mensaje)}</div>`;
    cajaError.hidden = false;
  }
  function ocultarError() {
    cajaError.hidden = true;
  }

  function marcarErrores(errores) {
    Object.entries(errores || {}).forEach(([campo, mensajes]) => {
      const input = $(`[name="${campo}"]`, camposNuevo);
      const contenedor = input?.closest(".campo");
      if (!contenedor) return;
      contenedor.classList.add("error");
      contenedor.querySelector(".mensaje-error")?.remove();
      contenedor.insertAdjacentHTML("beforeend", `<p class="mensaje-error">${escapar(mensajes.join(" "))}</p>`);
    });
    const primero = $(".campo.error input", camposNuevo);
    primero?.focus();
  }

  $("#form-registro").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (botonEnviar.disabled) return;
    ocultarError();
    const avisoVisible = !$("[data-aviso-privacidad]").hidden;
    if (avisoVisible && !$("#acepta-aviso").checked) {
      mostrarError("Para registrar al paciente debe aceptar el Aviso de Privacidad.");
      $("#acepta-aviso").focus();
      return;
    }
    const cuerpo = {
      paciente_id: estado.paciente?.id || null,
      paciente: estado.paciente ? null : datosNuevo(),
      confirmar_nuevo: estado.confirmarNuevo,
      acepta_aviso: avisoVisible ? $("#acepta-aviso").checked : true,
      empresa_id: Number(selEmpresa.value) || null,
      titular: $("#v-titular").value.trim(),
      recomendacion_id: Number(selRecomendacion.value) || null,
      observaciones: $("#v-observaciones").value.trim(),
      servicios: estado.servicios,
    };
    estado.enviando = true;
    actualizarEnvio();
    botonEnviar.textContent = "Enviando…";
    try {
      const r = await pedir("/recepcion/api/registrar/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(cuerpo),
      });
      if (r.ok) {
        mostrarConfirmacion(r.registro);
        refrescarHoy();
      } else {
        if (r.similares) pintarSimilares(r.similares);
        if (r.errores) marcarErrores(r.errores);
        mostrarError(r.mensaje || "No se pudo registrar. Revisa los datos.");
      }
    } catch (error) {
      if (error.message !== "sesion") mostrarError(error.message || "Sin conexión con el servidor. Intenta de nuevo.");
    } finally {
      estado.enviando = false;
      botonEnviar.textContent = "Enviar a caja";
      actualizarEnvio();
    }
  });

  function mostrarConfirmacion(registro) {
    $("#form-registro").hidden = true;
    const panel = $("[data-confirmacion]");
    $('[data-c="titulo"]', panel).textContent = `Listo: ${registro.paciente}`;
    $('[data-c="numero"]', panel).textContent = `Registro ${registro.numero} · ID ${registro.paciente_id}`;
    $('[data-c="servicios"]', panel).innerHTML = registro.servicios.map((s) => `<li>${escapar(s)}</li>`).join("");
    panel.hidden = false;
    panel.focus();
  }

  $('[data-accion="otro-registro"]').addEventListener("click", () => {
    estado.paciente = null;
    estado.nuevo = false;
    estado.confirmarNuevo = false;
    estado.similaresAltos = false;
    estado.servicios = [];
    $("#form-registro").reset();
    $$("input, select", camposNuevo).forEach((c) => (c.type === "radio" ? (c.checked = false) : (c.value = "")));
    $$(".campo.error", camposNuevo).forEach((c) => c.classList.remove("error"));
    $$(".mensaje-error", camposNuevo).forEach((m) => m.remove());
    $("[data-campo-tutor]").hidden = true;
    selEmpresa.value = String(catalogo.particular_id);
    $("#v-titular").value = "MISMO";
    camposNuevo.hidden = true;
    cajaSimilares.hidden = true;
    $("[data-paciente-elegido]").hidden = true;
    $("[data-modo-buscar]").hidden = false;
    $("[data-aviso-privacidad]").hidden = true;
    $("[data-confirmacion]").hidden = true;
    $("#form-registro").hidden = false;
    selArea.dispatchEvent(new Event("change"));
    pintarResumen();
    inputBuscar.focus();
  });

  /* ---------------- Hoy en recepción (en vivo) ---------------- */
  const listaHoy = $("[data-lista-hoy]");
  const indicador = $("[data-en-vivo]");
  async function refrescarHoy() {
    try {
      const datos = await pedir("/recepcion/api/hoy/", { headers: { "X-Consulta-Automatica": "1" } });
      const registros = datos.registros || [];
      listaHoy.innerHTML = registros.length
        ? registros.map((r) => `
            <li>
              <span class="hora">${escapar(r.hora)}</span>
              <div><a href="${r.url}">${escapar(r.paciente)}</a>${r.mio ? '<span class="mio">Tuyo</span>' : ""}
                <div class="servicios">${escapar(r.servicios.join(" · "))}</div></div>
              <span class="estado estado-${r.estado}">${escapar(r.estado_texto)}</span>
            </li>`).join("")
        : '<li class="vacio-hoy"><span class="tenue">Todavía no hay registros hoy.</span></li>';
      indicador.classList.remove("sin-conexion");
      indicador.textContent = "Al momento";
    } catch (error) {
      indicador.classList.add("sin-conexion");
      indicador.textContent = "Sin conexión";
    }
  }
  cadaCierto(refrescarHoy, 6000);

  /* ---------------- Directorio ---------------- */
  const inputDirectorio = $("#buscar-directorio");
  const cajaDirectorio = $("[data-directorio-resultados]");
  inputDirectorio.addEventListener("input", esperar(async () => {
    const texto = inputDirectorio.value.trim();
    if (texto.length < 2) {
      cajaDirectorio.innerHTML = '<p class="tenue">Escribe para buscar. Se toleran acentos y faltas de ortografía.</p>';
      return;
    }
    try {
      const datos = await pedir(`/pacientes/api/buscar/?q=${encodeURIComponent(texto)}`);
      const lista = datos.resultados || [];
      cajaDirectorio.innerHTML = lista.length ? `
        <div class="tabla-envoltura"><table class="tabla densa">
          <thead><tr><th>ID</th><th>Paciente</th><th>Edad</th><th>Teléfono</th><th>Municipio</th><th></th></tr></thead>
          <tbody>${lista.map((p, i) => `<tr>
            <td class="negritas">${p.id}</td>
            <td><a href="${p.url}">${escapar(p.nombre_completo)}</a></td>
            <td>${escapar(p.edad)}</td><td class="num">${escapar(p.telefono)}</td><td>${escapar(p.municipio)}</td>
            <td><button type="button" class="boton boton-secundario boton-chico" data-registrar="${i}">Registrar</button></td>
          </tr>`).join("")}</tbody></table></div>`
        : `<p class="tenue">Sin resultados para «${escapar(texto)}».</p>`;
      $$("[data-registrar]", cajaDirectorio).forEach((b) =>
        b.addEventListener("click", () => elegirPaciente(lista[Number(b.dataset.registrar)]))
      );
    } catch (error) {
      cajaDirectorio.innerHTML = '<p class="texto-peligro">No se pudo buscar. Revisa la conexión.</p>';
    }
  }, 250));

  /* ---------------- Precios y preparaciones ---------------- */
  const inputPrecios = $("#precios-buscar");
  const selPrecios = $("#precios-area");
  catalogo.especialidades.forEach((a) => selPrecios.add(new Option(a.nombre, a.id)));
  function pintarPrecios() {
    const filtro = inputPrecios.value.trim().toUpperCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    const area = Number(selPrecios.value);
    const lista = catalogo.estudios.filter((e) => {
      if (area && e.especialidad_id !== area) return false;
      return !filtro || e.nombre.normalize("NFD").replace(/[\u0300-\u036f]/g, "").includes(filtro);
    });
    $("[data-lista-precios]").innerHTML = lista.length
      ? lista.map((e) => `<li>
          <div class="cabeza"><strong>${escapar(e.nombre)}</strong><strong class="num">${pesos(e.precio)}</strong></div>
          <div class="chico tenue">${escapar(areasPorId.get(e.especialidad_id)?.nombre || "")}${e.tiempo_entrega ? " · Entrega: " + escapar(e.tiempo_entrega) : ""}</div>
          ${e.preparacion ? `<p class="preparacion">${escapar(e.preparacion)}</p>` : ""}
        </li>`).join("")
      : '<li class="tenue">No hay estudios con ese nombre.</li>';
  }
  inputPrecios.addEventListener("input", esperar(pintarPrecios, 120));
  selPrecios.addEventListener("change", pintarPrecios);
  pintarPrecios();

  pintarResumen();
  const pacienteInicial = JSON.parse(document.getElementById("paciente-inicial")?.textContent || "null");
  if (pacienteInicial) {
    elegirPaciente(pacienteInicial);
    history.replaceState(null, "", window.location.pathname);
  } else {
    inputBuscar.focus();
  }
})();
