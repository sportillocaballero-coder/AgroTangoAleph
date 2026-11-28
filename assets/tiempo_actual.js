async function consultar(url, intentos) {
  for (let intento = 0; intento < intentos; intento++) {
    const controlador = new AbortController();
    const limite = setTimeout(() => controlador.abort(), 8000);
    try {
      const respuesta = await fetch(url, { signal: controlador.signal });
      if (respuesta.ok) {
        return await respuesta.json();
      }
      if (respuesta.status < 500 && respuesta.status !== 408) break;
    } catch {
      // Un fallo de conexión o tiempo de espera permite un segundo intento.
    } finally {
      clearTimeout(limite);
    }
  }
  return {};
}

export default function ({ data, parentElement, setStateValue }) {
  const indicador = parentElement.querySelector("span");
  if (indicador.dataset.iniciado) return;
  indicador.dataset.iniciado = "1";

  const url = new URL(data.url);
  url.search = new URLSearchParams(data.parametros);
  consultar(url, data.reintentar ? 2 : 1).then(datos => setStateValue("respuesta", datos));
}
