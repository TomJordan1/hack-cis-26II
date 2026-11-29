const API = window.API_URL;
const $ = (id) => document.getElementById(id);
let pagina = 1, total = 0, seleccionado = null;
const POR_PAGINA = 10;

async function api(ruta, opciones) {
  try {
    const r = await fetch(API + ruta, opciones);
    if (!r.ok) throw new Error("HTTP " + r.status);
    $("error").hidden = true;
    return await r.json();
  } catch (e) {
    $("error").textContent = "No se pudo conectar con la API (" + e.message + "). Si está en Render gratis, puede tardar ~30 s en despertar.";
    $("error").hidden = false;
    throw e;
  }
}

function esc(s) { const d = document.createElement("div"); d.textContent = s; return d.innerHTML; }

async function cargarLista() {
  const q = new URLSearchParams({ pagina, por_pagina: POR_PAGINA });
  for (const [k, id] of [["producto", "f-producto"], ["riesgo", "f-riesgo"], ["estado", "f-estado"]]) {
    if ($(id).value) q.set(k, $(id).value);
  }
  const d = await api("/alertas?" + q);
  total = d.total;
  $("items").innerHTML = d.items.map((c) => `
    <div class="fila ${c.id === seleccionado ? "sel" : ""}" data-id="${esc(c.id)}">
      <span class="prob">${Math.round(c.probabilidad * 100)}%</span>
      <div><strong>${esc(c.id)}</strong> · ${esc(c.producto)}<div class="sub">${esc(c.motivo)}</div></div>
      <div style="text-align:right"><span class="tag ${c.riesgo}">${c.riesgo}</span><div class="sub">${esc(c.estado)}</div></div>
    </div>`).join("") || '<p class="muted" style="padding:14px">Sin resultados.</p>';
  const paginas = Math.max(1, Math.ceil(total / POR_PAGINA));
  $("pag").textContent = `Página ${pagina} de ${paginas} · ${total} contratos`;
  $("prev").disabled = pagina <= 1;
  $("next").disabled = pagina >= paginas;
  document.querySelectorAll(".fila[data-id]").forEach((el) => el.onclick = () => verDetalle(el.dataset.id));
}

async function resumen() {
  const partes = [];
  for (const r of ["alto", "medio", "bajo"]) {
    const d = await api(`/alertas?riesgo=${r}&por_pagina=1`);
    partes.push(`<span class="chip ${r}">${r}: ${d.total}</span>`);
  }
  $("resumen").innerHTML = partes.join("");
}

async function verDetalle(id) {
  seleccionado = id;
  const c = await api("/contrato/" + encodeURIComponent(id));
  const max = Math.max(1, ...c.recorrido.map((x) => x.dias_atraso));
  $("detalle").innerHTML = `
    <h2>${esc(c.id)} · ${Math.round(c.probabilidad * 100)}%</h2>
    <span class="tag ${c.riesgo}">${c.riesgo}</span> <span class="sub">${esc(c.producto)} · estado: ${esc(c.estado)}</span>
    <h3>Señales</h3><ul>${c.senales.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>
    <h3>Acción sugerida</h3><p>${esc(c.accion)}</p>
    <h3>Recorrido ilustrativo (días de atraso por cuota)</h3>
    <div class="barras" style="margin-bottom:22px">${c.recorrido.map((x) =>
      `<div style="height:${Math.max(4, (x.dias_atraso / max) * 100)}%" title="${x.dias_atraso} días"><small>${x.cuota}</small></div>`).join("")}</div>
    <div class="acciones">
      <button class="pri" onclick="marcar('${esc(c.id)}','contactado')">Marcar contactado</button>
      <button onclick="marcar('${esc(c.id)}','resuelto')">Marcar resuelto</button>
    </div>`;
  document.querySelectorAll(".fila").forEach((el) => el.classList.toggle("sel", el.dataset.id === id));
}

async function marcar(id, estado) {
  await api("/estado", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, estado }) });
  await cargarLista();
  await verDetalle(id);
}

["f-producto", "f-riesgo", "f-estado"].forEach((id) => $(id).onchange = () => { pagina = 1; cargarLista(); });
$("prev").onclick = () => { pagina--; cargarLista(); };
$("next").onclick = () => { pagina++; cargarLista(); };
cargarLista().then(resumen).catch(() => {});
