const API_BASE = ""; // Mismo origen (http://127.0.0.1:8000)

// Estado global
let mapa = null;
let capaMapa = null;
let ultimaOptimizacion = null;
let toastTimer = null;
let catalogoActual = [];
let prendaCheckout = null;
let tabActual = "catalogo";
const COLORES_RUTAS = ["#34d399", "#38bdf8", "#fbbf24", "#f472b6", "#a78bfa", "#fb923c"];

// Protección XSS para textos provenientes de BD/inputs
function esc(texto) {
  return String(texto ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function getAuth() {
  return {
    token: localStorage.getItem("merchart_token"),
    nombre: localStorage.getItem("merchart_nombre"),
    rol: localStorage.getItem("merchart_rol")
  };
}

function authHeaders(extra = {}) {
  const { token } = getAuth();
  return token ? { ...extra, Authorization: `Bearer ${token}` } : extra;
}

function notificar(mensaje, tipo = "ok") {
  const toast = document.getElementById("toast");
  toast.textContent = mensaje;
  toast.className = "fixed bottom-5 right-5 z-[100] max-w-md px-4 py-3 rounded-xl border text-sm font-medium shadow-2xl " +
    (tipo === "error"
      ? "bg-rose-600 border-rose-400 text-white"
      : "bg-emerald-600 border-emerald-400 text-white");
  toast.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.add("hidden"), 5500);
}

function mostrarErrorAuth(msg) {
  const box = document.getElementById("auth-error");
  if (!box) return;
  if (!msg) {
    box.classList.add("hidden");
    box.textContent = "";
  } else {
    box.textContent = msg;
    box.classList.remove("hidden");
  }
}

// ============================================================================
// PERMISOS VISUALES POR ROL Y NAVEGACIÓN
// ============================================================================

function aplicarPermisosUI() {
  const { token, rol } = getAuth();
  const esAdmin = rol === "ADMINISTRADOR";

  // Mostrar/ocultar pestañas del menú según rol
  document.getElementById("btn-tab-mis-pedidos").classList.toggle("hidden", !token);
  document.getElementById("btn-tab-logistica").classList.toggle("hidden", !esAdmin);
  document.getElementById("btn-tab-admin").classList.toggle("hidden", !esAdmin);

  // Paneles internos exclusivos de admin
  const panelUsr = document.getElementById("panel-crear-usuario-admin");
  if (panelUsr) panelUsr.classList.toggle("hidden", !esAdmin);

  // Si un cliente o invitado estaba en una pestaña privada, redirigir al Catálogo
  if ((!esAdmin && (tabActual === "logistica" || tabActual === "admin")) || (!token && tabActual === "mis-pedidos")) {
    cambiarTab("catalogo");
  }
}

function cambiarTab(tab) {
  const { token, rol } = getAuth();
  const esAdmin = rol === "ADMINISTRADOR";

  if ((tab === "logistica" || tab === "admin") && !esAdmin) {
    return notificar("Sección exclusiva para cuentas ADMINISTRADOR.", "error");
  }
  if (tab === "mis-pedidos" && !token) {
    abrirModalAuth();
    return;
  }

  tabActual = tab;
  ["catalogo", "briefs", "mis-pedidos", "logistica", "admin"].forEach(id => {
    document.getElementById(`tab-${id}`).classList.toggle("hidden", id !== tab);
    const btn = document.getElementById(`btn-tab-${id}`);
    if (btn) {
      btn.classList.toggle("active", id === tab);
      btn.classList.toggle("text-zinc-300", id !== tab);
    }
  });

  if (tab === "catalogo") cargarCatalogo();
  if (tab === "briefs") cargarArtistas();
  if (tab === "mis-pedidos") cargarMisPedidos();
  if (tab === "admin") cargarReportePedidos();
  if (tab === "logistica") {
    if (!mapa) inicializarMapa();
    setTimeout(() => {
      if (mapa) mapa.invalidateSize();
      ejecutarOptimizacion();
    }, 120);
  }
}

function renderizarZonaAuth() {
  const { token, nombre, rol } = getAuth();
  const zona = document.getElementById("zona-auth");
  if (token) {
    zona.innerHTML = `
      <span class="text-xs text-zinc-300">${esc(nombre)} <strong class="text-emerald-400">(${esc(rol)})</strong></span>
      <button onclick="cerrarSesion()" class="px-2.5 py-1 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs text-zinc-200">Salir</button>
    `;
  } else {
    zona.innerHTML = `
      <button onclick="abrirModalAuth()" class="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-zinc-950 font-semibold transition">
        Iniciar Sesión
      </button>
    `;
  }
  aplicarPermisosUI();
}

function abrirModalAuth() {
  mostrarErrorAuth("");
  document.getElementById("modal-auth").classList.remove("hidden");
}

function cerrarModalAuth() {
  mostrarErrorAuth("");
  document.getElementById("modal-auth").classList.add("hidden");
}

function alternarModoAuth(modo) {
  mostrarErrorAuth("");
  const esLogin = modo === "login";
  document.getElementById("form-login").classList.toggle("hidden", !esLogin);
  document.getElementById("form-registro").classList.toggle("hidden", esLogin);
  document.getElementById("btn-modo-login").className = esLogin
    ? "flex-1 py-1.5 rounded-lg bg-zinc-100 text-zinc-950 font-semibold"
    : "flex-1 py-1.5 rounded-lg bg-zinc-800 text-zinc-300";
  document.getElementById("btn-modo-reg").className = !esLogin
    ? "flex-1 py-1.5 rounded-lg bg-zinc-100 text-zinc-950 font-semibold"
    : "flex-1 py-1.5 rounded-lg bg-zinc-800 text-zinc-300";
}

async function ejecutarLogin(e) {
  e.preventDefault();
  mostrarErrorAuth("");
  const body = new URLSearchParams({
    username: document.getElementById("login-email").value.trim(),
    password: document.getElementById("login-pass").value
  });

  const resp = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body
  });
  const data = await resp.json();
  if (!resp.ok) {
    const msg = data.detail || "Error al iniciar sesión";
    mostrarErrorAuth(msg);
    return notificar(msg, "error");
  }

  localStorage.setItem("merchart_token", data.access_token);
  localStorage.setItem("merchart_nombre", data.usuario);
  localStorage.setItem("merchart_rol", data.rol);
  renderizarZonaAuth();
  cerrarModalAuth();
  notificar(`Bienvenido, ${data.usuario} (${data.rol})`);

  if (tabActual === "catalogo") cargarCatalogo();
  if (tabActual === "mis-pedidos") cargarMisPedidos();
  if (tabActual === "admin") cargarReportePedidos();
}

async function ejecutarRegistro(e) {
  e.preventDefault();
  mostrarErrorAuth("");
  const payload = {
    nombre_completo: document.getElementById("reg-nombre").value.trim(),
    email: document.getElementById("reg-email").value.trim(),
    telefono: document.getElementById("reg-tel").value.trim(),
    password: document.getElementById("reg-pass").value
  };
  const resp = await fetch(`${API_BASE}/usuarios`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  const data = await resp.json();
  if (!resp.ok) {
    const msg = data.detail || "No se pudo completar el registro";
    mostrarErrorAuth(msg);
    return notificar(msg, "error");
  }

  notificar("Cuenta creada con clave encriptada en PostgreSQL. Ahora inicia sesión.");
  alternarModoAuth("login");
  document.getElementById("login-email").value = payload.email;
}

function cerrarSesion() {
  localStorage.removeItem("merchart_token");
  localStorage.removeItem("merchart_nombre");
  localStorage.removeItem("merchart_rol");
  renderizarZonaAuth();
  notificar("Sesión cerrada.");
  cargarCatalogo();
}

// ============================================================================
// CATÁLOGO (NEGOCIO 2) + CHECKOUT INTUITIVO + MIS PEDIDOS
// ============================================================================

async function cargarCatalogo() {
  const resp = await fetch(`${API_BASE}/catalogo`);
  const data = await resp.json();
  catalogoActual = data.catalogo || [];
  const grid = document.getElementById("grid-catalogo");
  const esAdmin = getAuth().rol === "ADMINISTRADOR";

  const panelAdmin = document.getElementById("panel-admin-catalogo");
  if (panelAdmin) {
    panelAdmin.classList.toggle("hidden", !esAdmin);
    if (esAdmin) cargarArtistasEnSelect("prod-artista");
  }

  grid.innerHTML = catalogoActual.map(item => `
    <div class="bg-zinc-900 border border-zinc-800 rounded-xl overflow-hidden flex flex-col justify-between">
      <div>
        <div class="w-full aspect-square bg-zinc-950 border-b border-zinc-800 flex items-center justify-center overflow-hidden">
          ${item.imagen_url
            ? `<img src="${esc(item.imagen_url)}" alt="${esc(item.nombre_prenda)}" class="w-full h-full object-cover" />`
            : `<span class="text-xs text-zinc-600">Sin imagen cargada</span>`}
        </div>
        <div class="p-5 pb-3">
          <span class="text-[11px] uppercase tracking-wider text-emerald-400 font-semibold">${esc(item.nombre_artista)} · ${esc(item.tipo_prenda)}</span>
          <h3 class="text-base font-bold text-white mt-1">${esc(item.nombre_prenda)}</h3>
          <p class="text-xs text-zinc-400 mt-1">Confección estimada: ${item.tiempo_estimado_dias} días</p>
        </div>
      </div>

      <div class="p-5 pt-3 space-y-2.5 border-t border-zinc-800/80">
        <div class="flex items-center justify-between">
          <span class="text-xl font-bold text-white">${item.precio_base} Bs</span>
          <select id="talla-${item.id_prenda}" class="bg-zinc-950 border border-zinc-700 rounded px-2 py-1 text-xs">
            <option value="S">Talla S</option><option value="M">Talla M</option>
            <option value="L" selected>Talla L</option><option value="XL">Talla XL</option>
          </select>
        </div>
        <button onclick="abrirModalCheckout(${item.id_prenda})" class="w-full py-2 rounded-lg bg-zinc-100 hover:bg-emerald-400 text-zinc-950 font-semibold text-xs transition">
          Comprar / Pedir
        </button>
        ${esAdmin ? `
        <div class="grid grid-cols-2 gap-2">
          <label class="cursor-pointer text-center py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-200 border border-zinc-700 font-semibold text-xs transition">
            Subir Foto
            <input type="file" accept="image/png,image/jpeg,image/webp" class="hidden" onchange="subirImagenPrendaExistente(${item.id_prenda}, this)" />
          </label>
          <button onclick="eliminarPrenda(${item.id_prenda})" class="py-1.5 rounded-lg bg-rose-950/70 hover:bg-rose-600 text-rose-200 hover:text-white border border-rose-500/40 font-semibold text-xs transition">
            Eliminar (SP)
          </button>
        </div>` : ""}
      </div>
    </div>
  `).join("");
}

function abrirModalCheckout(idPrenda) {
  if (!getAuth().token) {
    notificar("Inicia sesión para realizar tu pedido.", "error");
    return abrirModalAuth();
  }
  const item = catalogoActual.find(p => p.id_prenda === idPrenda);
  if (!item) return;

  prendaCheckout = item;
  const tallaElegida = document.getElementById(`talla-${idPrenda}`)?.value || "L";

  const img = document.getElementById("chk-img");
  if (item.imagen_url) {
    img.src = item.imagen_url;
    img.classList.remove("hidden");
  } else {
    img.classList.add("hidden");
  }
  document.getElementById("chk-artista").textContent = `${item.nombre_artista} · ${item.tipo_prenda}`;
  document.getElementById("chk-nombre").textContent = item.nombre_prenda;
  document.getElementById("chk-precio-unit").textContent = `${item.precio_base} Bs c/u · Confección: ${item.tiempo_estimado_dias} días`;
  document.getElementById("chk-talla").value = tallaElegida;
  document.getElementById("chk-cantidad").value = 1;
  actualizarTotalCheckout();

  document.getElementById("checkout-form-wrap").classList.remove("hidden");
  document.getElementById("checkout-exito").classList.add("hidden");
  document.getElementById("modal-checkout").classList.remove("hidden");
}

function cerrarModalCheckout() {
  document.getElementById("modal-checkout").classList.add("hidden");
  prendaCheckout = null;
}

function actualizarTotalCheckout() {
  if (!prendaCheckout) return;
  const cant = Math.max(1, parseInt(document.getElementById("chk-cantidad").value || "1", 10));
  const total = (Number(prendaCheckout.precio_base) * cant).toFixed(2);
  document.getElementById("chk-total").textContent = `${total} Bs`;
}

async function confirmarPedidoPrenda(e) {
  e.preventDefault();
  if (!prendaCheckout) return;

  const btn = document.getElementById("btn-confirmar-checkout");
  btn.disabled = true;
  btn.textContent = "Procesando...";

  try {
    const talla = document.getElementById("chk-talla").value;
    const cantidad = Math.max(1, parseInt(document.getElementById("chk-cantidad").value || "1", 10));

    const resp = await fetch(`${API_BASE}/pedidos/prenda`, {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        id_prenda: prendaCheckout.id_prenda,
        talla,
        cantidad,
        referencia_pago: "QR-WEB"
      })
    });
    const data = await resp.json();
    if (!resp.ok) return notificar(data.detail || "Error al crear pedido", "error");

    document.getElementById("checkout-form-wrap").classList.add("hidden");
    const box = document.getElementById("checkout-exito");
    box.classList.remove("hidden");
    box.innerHTML = `
      <div class="p-4 rounded-xl bg-emerald-950/50 border border-emerald-500/40 space-y-2">
        <p class="font-semibold text-emerald-300">¡Pedido #${data.id_pedido} confirmado!</p>
        <p class="text-xs text-zinc-300">${cantidad}× ${esc(data.nombre_prenda)} (Talla ${esc(talla)}) — Total: <strong class="text-white">${data.total_bob} Bs</strong></p>
        <p class="text-xs text-zinc-400">Tu pedido quedó en estado <strong>PENDIENTE</strong>. Envía tu comprobante QR para pasar a confección.</p>
      </div>
      <div class="flex flex-col gap-2">
        <a href="${esc(data.whatsapp_pago_url)}" target="_blank" rel="noopener noreferrer"
           class="w-full text-center py-2.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-zinc-950 font-semibold text-xs">
          Enviar Comprobante QR por WhatsApp →
        </a>
        <button onclick="cerrarModalCheckout(); cambiarTab('mis-pedidos');"
                class="w-full py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-200 font-semibold text-xs">
          Ver Mis Pedidos
        </button>
      </div>
    `;
    notificar(`Pedido #${data.id_pedido} registrado correctamente.`);
  } finally {
    btn.disabled = false;
    btn.textContent = "Confirmar Pedido";
  }
}

async function cargarMisPedidos() {
  const tbody = document.getElementById("tabla-mis-pedidos");
  if (!getAuth().token) return;

  const resp = await fetch(`${API_BASE}/mis-pedidos`, { headers: authHeaders() });
  const data = await resp.json();
  if (!resp.ok) return notificar(data.detail || "No se pudo cargar tu historial", "error");

  if (!data.pedidos.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="p-6 text-zinc-500 text-center">Todavía no has realizado ningún pedido. Explora el Catálogo para empezar.</td></tr>`;
    return;
  }

  tbody.innerHTML = data.pedidos.map(p => `
    <tr class="hover:bg-zinc-950/60">
      <td class="p-3 font-mono text-zinc-400">#${p.id_pedido}</td>
      <td class="p-3 text-zinc-100 font-medium">${esc(p.item_solicitado)}</td>
      <td class="p-3 text-zinc-400">${esc(p.talla || "-")} × ${p.cantidad}</td>
      <td class="p-3 font-semibold text-white">${p.total} Bs</td>
      <td class="p-3"><span class="px-2 py-0.5 rounded-full text-[11px] ${p.estado_pago === "VERIFICADO" ? "bg-emerald-500/20 text-emerald-300" : "bg-amber-500/20 text-amber-300"}">${esc(p.estado_pago)}</span></td>
      <td class="p-3 text-zinc-300">${esc(p.estado_produccion)}</td>
      <td class="p-3">
        ${p.whatsapp_pago_url
          ? `<a href="${esc(p.whatsapp_pago_url)}" target="_blank" rel="noopener noreferrer" class="px-2.5 py-1 rounded bg-emerald-500 hover:bg-emerald-400 text-zinc-950 font-semibold">Pagar QR</a>`
          : `<span class="text-emerald-400">Confirmado</span>`}
      </td>
    </tr>
  `).join("");
}

async function cargarArtistasEnSelect(selectId) {
  const select = document.getElementById(selectId);
  if (!select) return;
  const resp = await fetch(`${API_BASE}/artistas`);
  const data = await resp.json();
  select.innerHTML = data.artistas.map(
    a => `<option value="${a.id_artista}">${esc(a.nombre_artista)} (${esc(a.genero_categoria)})</option>`
  ).join("");
}

function previsualizarImagenProd(input) {
  const wrap = document.getElementById("preview-prod-wrap");
  const img = document.getElementById("preview-prod-img");
  if (input.files && input.files[0]) {
    img.src = URL.createObjectURL(input.files[0]);
    wrap.classList.remove("hidden");
  } else {
    wrap.classList.add("hidden");
  }
}

async function crearPrendaCatalogo(e) {
  e.preventDefault();
  const formData = new FormData();
  formData.append("id_artista", document.getElementById("prod-artista").value);
  formData.append("nombre_prenda", document.getElementById("prod-nombre").value.trim());
  formData.append("tipo_prenda", document.getElementById("prod-tipo").value);
  formData.append("precio_base", document.getElementById("prod-precio").value);
  formData.append("tiempo_estimado_dias", document.getElementById("prod-dias").value);

  const fileInput = document.getElementById("prod-imagen");
  if (fileInput.files && fileInput.files[0]) {
    formData.append("imagen", fileInput.files[0]);
  }

  const resp = await fetch(`${API_BASE}/catalogo`, {
    method: "POST",
    headers: authHeaders(),
    body: formData
  });
  const data = await resp.json();
  if (!resp.ok) return notificar(data.detail || "No se pudo agregar la prenda", "error");

  notificar(data.mensaje);
  document.getElementById("form-crear-prenda").reset();
  document.getElementById("preview-prod-wrap").classList.add("hidden");
  cargarCatalogo();
}

async function subirImagenPrendaExistente(idPrenda, input) {
  if (!input.files || !input.files[0]) return;
  const formData = new FormData();
  formData.append("imagen", input.files[0]);

  const resp = await fetch(`${API_BASE}/catalogo/${idPrenda}/imagen`, {
    method: "PATCH",
    headers: authHeaders(),
    body: formData
  });
  const data = await resp.json();
  if (!resp.ok) return notificar(data.detail || "No se pudo subir la imagen", "error");

  notificar(data.mensaje);
  cargarCatalogo();
}

async function eliminarPrenda(idPrenda) {
  if (!confirm(`¿Eliminar prenda #${idPrenda}? Si tiene pedidos históricos, PostgreSQL aplicará baja lógica por excepción FK.`)) {
    return;
  }
  const resp = await fetch(`${API_BASE}/catalogo/${idPrenda}`, {
    method: "DELETE",
    headers: authHeaders()
  });
  const data = await resp.json();
  if (!resp.ok) return notificar(data.detail || "Error al eliminar prenda", "error");

  notificar(data.mensaje);
  cargarCatalogo();
}

// ============================================================================
// BRIEFS IA (NEGOCIO 1)
// ============================================================================

async function cargarArtistas() {
  cargarArtistasEnSelect("select-artista");
}

async function enviarSolicitudBrief(e) {
  e.preventDefault();
  if (!getAuth().token) return abrirModalAuth();

  const payload = {
    id_artista: Number(document.getElementById("select-artista").value),
    descripcion_cliente: document.getElementById("input-desc-brief").value.trim()
  };
  const resp = await fetch(`${API_BASE}/briefs/solicitar`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload)
  });
  const data = await resp.json();
  if (!resp.ok) return notificar(data.detail || "No se pudo crear el brief", "error");

  const box = document.getElementById("resultado-brief");
  box.classList.remove("hidden");
  box.innerHTML = `
    <p class="font-semibold text-emerald-300">¡Brief #${data.id_brief} registrado! (Pedido #${data.id_pedido} — ${data.monto_bob} Bs)</p>
    <p class="text-xs text-zinc-300">Tu diseño se desbloqueará automáticamente una vez confirmado tu pago por QR.</p>
    <a href="${esc(data.whatsapp_pago_url)}" target="_blank" rel="noopener noreferrer"
       class="inline-block mt-2 px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-zinc-950 font-semibold text-xs">
      Enviar Comprobante por WhatsApp →
    </a>
  `;
  document.getElementById("input-desc-brief").value = "";
}

// ============================================================================
// MÓDULO LOGÍSTICA IO (A12 — SOLO ADMINISTRADOR)
// ============================================================================

function inicializarMapa() {
  if (typeof L === "undefined") {
    document.getElementById("mapa-logistica").innerHTML =
      `<div class="h-full flex items-center justify-center text-xs text-zinc-400 p-6 text-center">
         Sin conexión a internet para cargar mapas Leaflet. El algoritmo del Método Húngaro y la matriz de validación siguen funcionando 100% offline.
       </div>`;
    return;
  }

  mapa = L.map("mapa-logistica").setView([-17.778, -63.182], 13);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap"
  }).addTo(mapa);

  capaMapa = L.layerGroup().addTo(mapa);

  mapa.on("click", async (ev) => {
    if (!document.getElementById("check-clic-mapa").checked) return;

    if (getAuth().rol !== "ADMINISTRADOR") {
      return notificar("Inicia sesión como ADMINISTRADOR para simular nuevos pedidos en el mapa.", "error");
    }

    const lat = Number(ev.latlng.lat.toFixed(6));
    const lon = Number(ev.latlng.lng.toFixed(6));
    const zona = prompt("Nombre corto de la zona para este nuevo pedido:", `Punto Mapa (${lat}, ${lon})`);
    if (!zona) return;

    const resp = await fetch(`${API_BASE}/logistica/pedidos-demo`, {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ direccion_entrega: zona, latitud: lat, longitud: lon, talla: "L" })
    });
    const data = await resp.json();
    if (!resp.ok) return notificar(data.detail || "No se pudo agregar el pedido", "error");

    notificar(`Pedido #${data.id_pedido} agregado en ${zona}. Recalculando Método Húngaro...`);
    ejecutarOptimizacion();
  });
}

async function ejecutarOptimizacion() {
  const criterio = document.getElementById("select-criterio").value;
  const offline = document.getElementById("check-offline").checked;

  try {
    const resp = await fetch(
      `${API_BASE}/logistica/optimizar?criterio=${criterio}&modo_offline=${offline}&incluir_geometrias=true`
    );
    const data = await resp.json();
    if (!resp.ok) return notificar(data.detail || "Error al optimizar", "error");

    ultimaOptimizacion = data;
    renderizarKPIs(data);
    renderizarMapa(data);
    renderizarAsignaciones(data);
    renderizarMatrizSolver(data);
  } catch (err) {
    notificar("No se pudo conectar con la API local en :8000", "error");
  }
}

function renderizarKPIs(data) {
  const u = data.unidad;
  const actual = data.plan_actual_orden_llegada.totales;
  const opt = data.plan_optimo_hungaro.totales;
  const ah = data.resumen_ahorro;

  const valActual = data.criterio_optimizacion === "costo" ? actual.costo_total_bob
    : data.criterio_optimizacion === "distancia" ? actual.distancia_total_km : actual.tiempo_total_min;
  const valOpt = data.criterio_optimizacion === "costo" ? opt.costo_total_bob
    : data.criterio_optimizacion === "distancia" ? opt.distancia_total_km : opt.tiempo_total_min;

  document.getElementById("kpi-actual").textContent = `${valActual} ${u}`;
  document.getElementById("kpi-actual-sub").textContent = `${actual.costo_total_bob} Bs · ${actual.distancia_total_km} km`;

  document.getElementById("kpi-optimo").textContent = `${valOpt} ${u}`;
  document.getElementById("kpi-optimo-sub").textContent = `${opt.costo_total_bob} Bs · ${opt.distancia_total_km} km`;

  document.getElementById("kpi-ahorro").textContent = `${ah.ahorro_criterio} ${u} (${ah.ahorro_porcentaje}%)`;
  document.getElementById("kpi-ahorro-sub").textContent = `Ahorro real: ${ah.ahorro_bob} Bs · ${ah.ahorro_km} km`;

  document.getElementById("kpi-fuente").textContent =
    data.fuente_distancias === "OSRM_CALLES_REALES" ? "OSRM (Calles Reales)" : "Modo Offline (Haversine)";
  document.getElementById("kpi-dim").textContent =
    `Matriz ${data.dimensiones.repartidores}x${data.dimensiones.pedidos} (${data.es_matriz_balanceada ? "Balanceada" : "Desbalanceada"})`;

  const espera = data.sin_asignar;
  const textos = [];
  if (espera.pedidos_en_cola_siguiente_ola.length) {
    textos.push(`${espera.pedidos_en_cola_siguiente_ola.length} pedido(s) en cola`);
  }
  if (espera.repartidores_en_espera.length) {
    textos.push(`${espera.repartidores_en_espera.length} moto(s) libre(s)`);
  }
  document.getElementById("estado-cola-espera").textContent = textos.join(" · ");
}

function renderizarMapa(data) {
  if (!mapa || !capaMapa) return;
  capaMapa.clearLayers();
  const puntos = [];

  data.plan_optimo_hungaro.asignaciones.forEach((asig, idx) => {
    const color = COLORES_RUTAS[idx % COLORES_RUTAS.length];

    if (asig.ruta_geometria && asig.ruta_geometria.length > 1) {
      const linea = L.polyline(asig.ruta_geometria, { color, weight: 4, opacity: 0.9 }).addTo(capaMapa);
      linea.bindTooltip(`${asig.repartidor} → Pedido #${asig.id_pedido}: ${asig.costo_estimado_bob} Bs (${asig.distancia_km} km)`);
    }

    L.circleMarker(asig.origen, {
      radius: 8, color: "#0ea5e9", fillColor: "#38bdf8", fillOpacity: 0.95, weight: 2
    }).bindPopup(`<strong>Repartidor:</strong> ${esc(asig.repartidor)}<br>Vehículo: ${esc(asig.vehiculo)}`).addTo(capaMapa);

    L.circleMarker(asig.destino, {
      radius: 8, color: "#e11d48", fillColor: "#fb7185", fillOpacity: 0.95, weight: 2
    }).bindPopup(
      `<strong>Pedido #${asig.id_pedido}</strong><br>${esc(asig.direccion_entrega)}<br>` +
      `Asignado a: <strong>${esc(asig.repartidor)}</strong><br>` +
      `Costo: ${asig.costo_estimado_bob} Bs · ${asig.distancia_km} km · ${asig.tiempo_estimado_min} min`
    ).addTo(capaMapa);

    puntos.push(asig.origen, asig.destino);
  });

  const enCola = data.sin_asignar?.pedidos_en_cola_siguiente_ola || [];
  enCola.forEach(p => {
    if (p.latitud != null && p.longitud != null) {
      const coord = [p.latitud, p.longitud];
      L.circleMarker(coord, {
        radius: 7, color: "#d97706", fillColor: "#fbbf24", fillOpacity: 0.95, weight: 2
      }).bindPopup(
        `<strong>Pedido #${p.id_pedido} (En cola)</strong><br>${esc(p.direccion)}<br>` +
        `<span style="color:#fbbf24;">Esperando siguiente ola de reparto</span>`
      ).addTo(capaMapa);
      puntos.push(coord);
    }
  });

  if (puntos.length > 0) {
    mapa.fitBounds(L.latLngBounds(puntos).pad(0.18));
  }
}

function renderizarAsignaciones(data) {
  const cont = document.getElementById("lista-asignaciones");
  cont.innerHTML = data.plan_optimo_hungaro.asignaciones.map((a, idx) => {
    const color = COLORES_RUTAS[idx % COLORES_RUTAS.length];
    return `
      <div class="p-3 rounded-lg bg-zinc-950 border border-zinc-800 space-y-1.5" style="border-left: 4px solid ${color};">
        <div class="flex items-center justify-between">
          <span class="font-semibold text-zinc-100">${esc(a.repartidor)}</span>
          <span class="px-2 py-0.5 rounded bg-zinc-800 text-emerald-400 font-semibold">${a.costo_estimado_bob} Bs</span>
        </div>
        <p class="text-zinc-300">→ <strong>Pedido #${a.id_pedido}</strong>: ${esc(a.direccion_entrega)}</p>
        <div class="flex items-center justify-between text-zinc-400 pt-1">
          <span>${a.distancia_km} km · ${a.tiempo_estimado_min} min</span>
          <button onclick='confirmarDespacho(${JSON.stringify({
            id_pedido: a.id_pedido,
            id_repartidor: a.id_repartidor,
            distancia_km: a.distancia_km,
            tiempo_estimado_min: a.tiempo_estimado_min,
            costo_estimado_bob: a.costo_estimado_bob,
            metodo_calculo: data.fuente_distancias === "OSRM_CALLES_REALES" ? "HUNGARO_OSRM" : "HUNGARO_OFFLINE"
          })})' class="px-2.5 py-1 rounded bg-emerald-600/20 hover:bg-emerald-600/40 text-emerald-300 border border-emerald-500/40 transition">
            Confirmar en BD
          </button>
        </div>
      </div>
    `;
  }).join("");
}

function renderizarMatrizSolver(data) {
  const m = data.matriz_para_solver;
  const paresOptimos = new Set(
    data.plan_optimo_hungaro.asignaciones.map(a => `${a.repartidor}||Pedido #${a.id_pedido} (${a.direccion_entrega})`)
  );

  let html = `<table class="w-full border-collapse text-xs"><thead><tr class="bg-zinc-950 text-zinc-400">
    <th class="p-2 border border-zinc-800 text-left">Repartidor \\ Pedido</th>`;
  m.columnas_pedidos.forEach(c => {
    html += `<th class="p-2 border border-zinc-800 text-center">${esc(c.split("(")[0].trim())}</th>`;
  });
  html += `</tr></thead><tbody>`;

  m.valores.forEach((fila, i) => {
    const repNombre = m.filas_repartidores[i];
    html += `<tr><td class="p-2 border border-zinc-800 font-medium text-zinc-200 whitespace-nowrap">${esc(repNombre)}</td>`;
    fila.forEach((val, j) => {
      const colNombre = m.columnas_pedidos[j];
      const esOptimo = paresOptimos.has(`${repNombre}||${colNombre}`);
      const clase = esOptimo
        ? "bg-emerald-500/25 text-emerald-300 font-bold border-emerald-500/60"
        : "text-zinc-300 border-zinc-800";
      html += `<td class="p-2 border text-center font-mono ${clase}">${val}</td>`;
    });
    html += `</tr>`;
  });
  html += `</tbody></table>`;

  document.getElementById("contenedor-matriz-solver").innerHTML = html;
}

async function copiarMatrizExcel() {
  if (!ultimaOptimizacion) return notificar("Ejecuta primero la optimización.", "error");
  const m = ultimaOptimizacion.matriz_para_solver;
  const lineas = [];
  lineas.push(["Repartidor / Pedido", ...m.columnas_pedidos].join("\t"));
  m.valores.forEach((fila, i) => {
    lineas.push([m.filas_repartidores[i], ...fila].join("\t"));
  });
  await navigator.clipboard.writeText(lineas.join("\n"));
  notificar("Matriz copiada. Pégala con Ctrl+V directo en Excel para validar con Solver.");
}

async function confirmarDespacho(payload) {
  if (getAuth().rol !== "ADMINISTRADOR") {
    return notificar("Inicia sesión como ADMINISTRADOR para confirmar despachos en PostgreSQL.", "error");
  }
  const resp = await fetch(`${API_BASE}/logistica/confirmar`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload)
  });
  const data = await resp.json();
  if (!resp.ok) return notificar(data.detail || "Error al confirmar en BD", "error");

  notificar(data.mensaje);
  ejecutarOptimizacion();
}

async function rehabilitarTodosRepartidores() {
  if (getAuth().rol !== "ADMINISTRADOR") {
    return notificar("Inicia sesión como ADMINISTRADOR para liberar repartidores.", "error");
  }
  const respEstado = await fetch(`${API_BASE}/logistica/estado`);
  const estado = await respEstado.json();
  for (const r of estado.repartidores) {
    if (!r.disponible) {
      await fetch(`${API_BASE}/logistica/repartidores/${r.id_repartidor}/disponibilidad`, {
        method: "PATCH",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ disponible: true })
      });
    }
  }
  notificar("Todos los repartidores están disponibles nuevamente.");
  ejecutarOptimizacion();
}

async function probarMatrizManual() {
  const texto = document.getElementById("input-matriz-manual").value.trim();
  const out = document.getElementById("resultado-matriz-manual");
  try {
    const matriz = texto.split(/\r?\n/).filter(l => l.trim()).map(linea =>
      linea.trim().split(/[\s,;]+/).map(v => {
        const num = Number(v);
        if (Number.isNaN(num)) throw new Error(`Valor no numérico: "${v}"`);
        return num;
      })
    );

    const resp = await fetch(`${API_BASE}/logistica/resolver-matriz-manual`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ matriz_costos: matriz })
    });
    const data = await resp.json();
    if (!resp.ok) {
      out.innerHTML = `<span class="text-rose-400">${esc(data.detail)}</span>`;
      return;
    }

    const pares = data.plan_optimo_hungaro.asignaciones.map(a => `F${a[0]+1}→C${a[1]+1} (${a[2]})`).join(", ");
    out.innerHTML = `
      <span class="text-emerald-400 font-semibold">Óptimo: ${data.plan_optimo_hungaro.costo_total}</span>
      · Actual: ${data.plan_actual.costo_total}
      · Ahorro: <strong class="text-amber-400">${data.ahorro.porcentaje}%</strong><br>
      <span class="text-zinc-400">Asignación: ${esc(pares)}</span>
    `;
  } catch (err) {
    out.innerHTML = `<span class="text-rose-400">${esc(err.message)}</span>`;
  }
}

// ============================================================================
// ADMIN & AUDITORÍA (SOLO ADMINISTRADOR)
// ============================================================================

async function cargarReportePedidos() {
  const tbody = document.getElementById("tabla-pedidos-admin");
  const esAdmin = getAuth().rol === "ADMINISTRADOR";
  document.getElementById("panel-crear-usuario-admin").classList.toggle("hidden", !esAdmin);

  if (!esAdmin) {
    tbody.innerHTML = `<tr><td colspan="8" class="p-4 text-amber-400 text-center">Debes iniciar sesión con una cuenta ADMINISTRADOR.</td></tr>`;
    return;
  }

  const resp = await fetch(`${API_BASE}/pedidos/reporte`, { headers: authHeaders() });
  const data = await resp.json();
  if (!resp.ok) return notificar(data.detail || "Error al cargar reporte", "error");

  tbody.innerHTML = data.pedidos.map(p => `
    <tr class="hover:bg-zinc-950/60">
      <td class="p-3 font-mono text-zinc-400">#${p.id_pedido}</td>
      <td class="p-3 text-zinc-100">${esc(p.cliente)}</td>
      <td class="p-3 text-zinc-200">${esc(p.item_solicitado)}</td>
      <td class="p-3 text-zinc-400">${esc(p.talla || "-")} × ${p.cantidad}</td>
      <td class="p-3 font-semibold text-white">${p.total}</td>
      <td class="p-3"><span class="px-2 py-0.5 rounded-full text-[11px] ${p.estado_pago === "VERIFICADO" ? "bg-emerald-500/20 text-emerald-300" : "bg-amber-500/20 text-amber-300"}">${esc(p.estado_pago)}</span></td>
      <td class="p-3 text-zinc-300">${esc(p.estado_produccion)}</td>
      <td class="p-3">
        ${p.estado_pago !== "VERIFICADO"
          ? `<button onclick="verificarPagoAdmin(${p.id_pedido})" class="px-2.5 py-1 rounded bg-emerald-500 hover:bg-emerald-400 text-zinc-950 font-semibold">Verificar Pago</button>`
          : `<span class="text-zinc-500">Auditado</span>`}
      </td>
    </tr>
  `).join("");
}

async function verificarPagoAdmin(idPedido) {
  const resp = await fetch(`${API_BASE}/pedidos/${idPedido}/estado-pago`, {
    method: "PATCH",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ nuevo_estado: "VERIFICADO" })
  });
  const data = await resp.json();
  if (!resp.ok) return notificar(data.detail || "Error al verificar", "error");

  const box = document.getElementById("alerta-trigger");
  box.classList.remove("hidden");
  box.innerHTML = `
    <div class="text-emerald-400 font-semibold mb-1">✓ Trigger PostgreSQL disparado automáticamente (auditoria_pedidos):</div>
    <pre class="text-zinc-300 overflow-x-auto">${esc(JSON.stringify(data.auditoria_generada_por_trigger, null, 2))}</pre>
  `;
  notificar(`Pedido #${idPedido} verificado y registrado en auditoría.`);
  cargarReportePedidos();
}

async function crearUsuarioInterno(e) {
  e.preventDefault();
  const payload = {
    nombre_completo: document.getElementById("adm-nombre").value.trim(),
    email: document.getElementById("adm-email").value.trim(),
    telefono: document.getElementById("adm-tel").value.trim(),
    password: document.getElementById("adm-pass").value,
    rol: document.getElementById("adm-rol").value
  };

  const resp = await fetch(`${API_BASE}/admin/usuarios`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload)
  });
  const data = await resp.json();
  if (!resp.ok) return notificar(data.detail || "No se pudo crear el usuario", "error");

  notificar(data.mensaje);
  document.getElementById("form-admin-usuario").reset();
}

// Arranque inicial: tienda abierta en Catálogo
document.addEventListener("DOMContentLoaded", () => {
  renderizarZonaAuth();
  cargarCatalogo();
});