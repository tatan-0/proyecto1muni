/* SGR La Serena · gráficos con Chart.js local (sin CDN).
 *
 * Cada gráfico se declara en el template con el parcial gestion/_grafico.html:
 *   <figure class="sgr-grafico" data-grafico="barras-meta" data-datos="id-del-json"> … </figure>
 * Los datos llegan con {{ datos|json_script:"id" }} y siempre hay una tabla con los mismos números:
 * si JavaScript o Chart.js no cargan, la tabla queda visible; si cargan, la tabla pasa a un
 * desplegable "Ver los datos" que sigue disponible para lectores de pantalla.
 *
 * Formato de datos (todas las funciones):
 *   { etiquetas: [...], series: [{ nombre, valores: [...], tipo?, color?, punteada? }],
 *     sufijo?: "%", max?: número, referencias?: [{ valor, etiqueta, color? }], centro?: texto }
 */
(function () {
  "use strict";

  const css = getComputedStyle(document.documentElement);
  const v = (nombre, defecto) => (css.getPropertyValue(nombre) || "").trim() || defecto;
  const COLORES = {
    rojo: v("--sgr-rojo", "#800000"),
    oro: v("--sgr-oro", "#e0a82e"),
    mar: v("--sgr-mar", "#1f6f8b"),
    tinta: v("--sgr-tinta", "#1f2a37"),
    gris: "#94a3b8",
    grisClaro: "#e7e1d6",
    // Mismos tonos que .ls-semaforo--VERDE / --AMBAR / --ROJO (versión de relleno, más saturada)
    VERDE: "#2f8f57",
    AMBAR: "#d99a1e",
    ROJO: "#b3261e",
    SIN_MATRIZ: "#94a3b8",
  };
  const PALETA = [COLORES.rojo, COLORES.mar, COLORES.oro, "#5b7f3a", "#7a4a8c", "#c2571a", "#3d6f6f", "#8c6d1f", "#4b5563", "#a33b5c"];
  const quieto = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const fmt = (n, sufijo) => {
    if (n === null || n === undefined || Number.isNaN(n)) return "—";
    const texto = Number(n).toLocaleString("es-CL", { maximumFractionDigits: 1 });
    return sufijo ? `${texto} ${sufijo}`.replace(" %", " %") : texto;
  };
  const colorSerie = (serie, i) => COLORES[serie.color] || serie.color || PALETA[i % PALETA.length];

  /* Líneas de referencia (meta 100 %, tope 120 %, máximo diario…) sin plugins externos */
  const lineasReferencia = {
    id: "sgrReferencias",
    afterDatasetsDraw(chart, _args, opciones) {
      const refs = (opciones && opciones.lineas) || [];
      if (!refs.length) return;
      const { ctx, chartArea } = chart;
      const horizontal = chart.options.indexAxis === "y";
      const eje = horizontal ? chart.scales.x : chart.scales.y;
      if (!eje) return;
      refs.forEach((ref, i) => {
        const p = eje.getPixelForValue(ref.valor);
        ctx.save();
        ctx.strokeStyle = COLORES[ref.color] || ref.color || COLORES.tinta;
        ctx.lineWidth = 2;
        ctx.setLineDash([6, 4]);
        ctx.beginPath();
        if (horizontal) { ctx.moveTo(p, chartArea.top); ctx.lineTo(p, chartArea.bottom); }
        else { ctx.moveTo(chartArea.left, p); ctx.lineTo(chartArea.right, p); }
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = ctx.strokeStyle;
        ctx.font = "600 11px system-ui, sans-serif";
        if (horizontal) {
          // Con varias líneas cercanas (meta y tope) las etiquetas se abren a cada lado para no solaparse.
          const lado = refs.length < 2 ? "center" : i % 2 === 0 ? "right" : "left";
          const dx = lado === "right" ? -4 : lado === "left" ? 4 : 0;
          ctx.textAlign = lado;
          ctx.fillText(ref.etiqueta, p + dx, chartArea.top - 4);
        }
        else { ctx.textAlign = "right"; ctx.fillText(ref.etiqueta, chartArea.right, p - 5); }
        ctx.restore();
      });
    },
  };

  /* Texto en el centro de las donas */
  const textoCentro = {
    id: "sgrCentro",
    afterDraw(chart, _args, opciones) {
      if (!opciones || !opciones.texto) return;
      const { ctx, chartArea } = chart;
      const x = (chartArea.left + chartArea.right) / 2;
      const y = opciones.mitad ? chartArea.bottom - 8 : (chartArea.top + chartArea.bottom) / 2;
      ctx.save();
      ctx.textAlign = "center";
      ctx.fillStyle = COLORES.tinta;
      ctx.font = "800 26px system-ui, sans-serif";
      ctx.fillText(opciones.texto, x, y - (opciones.subtexto ? (opciones.mitad ? 14 : 6) : -8));
      if (opciones.subtexto) {
        ctx.font = "500 12px system-ui, sans-serif";
        ctx.fillStyle = "#64748b";
        ctx.fillText(opciones.subtexto, x, y + (opciones.mitad ? 8 : 14));
      }
      ctx.restore();
    },
  };

  /* Marca de "esperado a hoy" sobre el medidor semicircular */
  const marcaEsperado = {
    id: "sgrMarca",
    afterDatasetsDraw(chart, _args, opciones) {
      if (!opciones || opciones.valor === undefined || opciones.valor === null) return;
      const meta = chart.getDatasetMeta(0);
      const arco = meta.data[0];
      if (!arco) return;
      const { x, y, innerRadius, outerRadius } = arco.getProps(["x", "y", "innerRadius", "outerRadius"], true);
      const max = opciones.max || 100;
      const angulo = Math.PI + (Math.min(opciones.valor, max) / max) * Math.PI;
      const ctx = chart.ctx;
      ctx.save();
      ctx.strokeStyle = COLORES.tinta;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(x + Math.cos(angulo) * (innerRadius - 6), y + Math.sin(angulo) * (innerRadius - 6));
      ctx.lineTo(x + Math.cos(angulo) * (outerRadius + 6), y + Math.sin(angulo) * (outerRadius + 6));
      ctx.stroke();
      ctx.fillStyle = COLORES.tinta;
      ctx.font = "600 11px system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(opciones.etiqueta || "Esperado", x + Math.cos(angulo) * (outerRadius + 20), y + Math.sin(angulo) * (outerRadius + 20));
      ctx.restore();
    },
  };

  const base = (datos) => ({
    responsive: true,
    maintainAspectRatio: false,
    animation: quieto ? false : { duration: 900, easing: "easeOutQuart" },
    plugins: {
      legend: { position: "bottom", labels: { usePointStyle: true, boxWidth: 10, font: { size: 12 } } },
      tooltip: {
        callbacks: {
          label: (c) => `${c.dataset.label || c.label}: ${fmt(c.parsed.y ?? c.parsed.x ?? c.parsed, datos.sufijo)}`,
        },
      },
      sgrReferencias: { lineas: datos.referencias || [] },
    },
  });

  function graficoTorta(canvas, datos) {
    const serie = datos.series[0];
    const colores = datos.etiquetas.map((e, i) => COLORES[(datos.colores || [])[i]] || (datos.colores || [])[i] || PALETA[i % PALETA.length]);
    const total = serie.valores.reduce((a, b) => a + Number(b || 0), 0);
    const opciones = base(datos);
    opciones.cutout = "58%";
    opciones.plugins.tooltip.callbacks.label = (c) => {
      const pct = total ? Math.round((c.parsed / total) * 1000) / 10 : 0;
      return `${c.label}: ${fmt(c.parsed)} (${fmt(pct, "%")})`;
    };
    opciones.plugins.sgrCentro = { texto: fmt(total), subtexto: total ? datos.centro || "en total" : `sin ${datos.centro || "datos"} aún` };
    const datasets = [{ label: serie.nombre, data: serie.valores, backgroundColor: colores, borderColor: "#fff", borderWidth: 2, hoverOffset: 6 }];
    // Sin datos, un anillo gris deja claro que el gráfico está vacío (la leyenda sigue mostrando las categorías).
    if (!total) datasets.push({ label: "Sin datos", data: [1], backgroundColor: [COLORES.grisClaro], borderWidth: 0, hoverOffset: 0 });
    if (!total) opciones.plugins.tooltip = { enabled: false };
    return new Chart(canvas, {
      type: "doughnut",
      data: { labels: datos.etiquetas, datasets },
      options: opciones,
      plugins: [textoCentro],
    });
  }

  function graficoBarrasMeta(canvas, datos) {
    const horizontal = datos.horizontal !== false;
    const opciones = base(datos);
    opciones.indexAxis = horizontal ? "y" : "x";
    const ejeValor = { beginAtZero: true, suggestedMax: datos.max || undefined, ticks: { callback: (n) => fmt(n, datos.sufijo) }, grid: { color: "rgba(0,0,0,.06)" } };
    const recortar = (t) => (t.length > 30 ? `${t.slice(0, 28)}…` : t);
    const ejeCategoria = {
      grid: { display: false },
      ticks: { autoSkip: false, callback(v) { return recortar(String(this.getLabelForValue(v))); } },
    };
    opciones.scales = horizontal ? { x: ejeValor, y: ejeCategoria } : { x: ejeCategoria, y: ejeValor };
    opciones.layout = { padding: { top: 16, right: 8 } };
    const datasets = datos.series.map((s, i) => ({
      label: s.nombre,
      data: s.valores,
      backgroundColor: s.colores ? s.colores.map((c) => COLORES[c] || c) : colorSerie(s, i),
      borderRadius: 6,
      maxBarThickness: 28,
    }));
    return new Chart(canvas, { type: "bar", data: { labels: datos.etiquetas, datasets }, options: opciones, plugins: [lineasReferencia] });
  }

  function graficoLineaAvance(canvas, datos) {
    const opciones = base(datos);
    opciones.interaction = { mode: "index", intersect: false };
    opciones.scales = {
      x: { grid: { display: false }, ticks: { maxTicksLimit: 10, maxRotation: 0 } },
      y: { beginAtZero: true, suggestedMax: datos.max || 100, ticks: { callback: (n) => fmt(n, datos.sufijo) }, grid: { color: "rgba(0,0,0,.06)" } },
    };
    const datasets = datos.series.map((s, i) => ({
      label: s.nombre,
      data: s.valores,
      borderColor: colorSerie(s, i),
      backgroundColor: colorSerie(s, i),
      borderWidth: s.punteada ? 2 : 3,
      borderDash: s.punteada ? [6, 5] : [],
      pointRadius: 0,
      tension: 0.25,
      spanGaps: true,
      fill: false,
    }));
    return new Chart(canvas, { type: "line", data: { labels: datos.etiquetas, datasets }, options: opciones, plugins: [lineasReferencia] });
  }

  function graficoMedidor(canvas, datos) {
    const valor = Number(datos.series[0].valores[0] || 0);
    const max = datos.max || 100;
    const lleno = Math.min(valor, max);
    const color = COLORES[datos.color] || COLORES.rojo;
    const opciones = base(datos);
    opciones.rotation = -90;
    opciones.circumference = 180;
    opciones.cutout = "72%";
    opciones.plugins.legend = { display: false };
    opciones.plugins.tooltip = { enabled: false };
    opciones.plugins.sgrCentro = { texto: fmt(valor, "%"), subtexto: datos.centro || "cumplimiento", mitad: true };
    opciones.plugins.sgrMarca = { valor: datos.esperado, max, etiqueta: `Esperado ${fmt(datos.esperado, "%")}` };
    opciones.layout = { padding: { top: 28, left: 24, right: 24, bottom: 6 } };
    return new Chart(canvas, {
      type: "doughnut",
      data: { labels: ["Cumplimiento", "Restante"], datasets: [{ data: [lleno, Math.max(max - lleno, 0)], backgroundColor: [color, COLORES.grisClaro], borderWidth: 0 }] },
      options: opciones,
      plugins: [textoCentro, marcaEsperado],
    });
  }

  const TIPOS = { torta: graficoTorta, "barras-meta": graficoBarrasMeta, linea: graficoLineaAvance, medidor: graficoMedidor };

  function iniciar() {
    if (typeof window.Chart === "undefined") return; // sin Chart.js: quedan las tablas
    document.querySelectorAll("figure[data-grafico]").forEach((fig) => {
      const fuente = document.getElementById(fig.dataset.datos);
      const canvas = fig.querySelector("canvas");
      const dibujar = TIPOS[fig.dataset.grafico];
      if (!fuente || !canvas || !dibujar) return;
      try {
        dibujar(canvas, JSON.parse(fuente.textContent));
        fig.classList.add("is-dibujado");
        const tabla = fig.querySelector("details.sgr-grafico-datos");
        if (tabla) tabla.open = false;
      } catch (error) {
        console.error("No se pudo dibujar el gráfico", fig.dataset.datos, error);
      }
    });
  }

  window.SGRGraficos = { graficoTorta, graficoBarrasMeta, graficoLineaAvance, graficoMedidor, iniciar, COLORES };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
  else iniciar();
})();
