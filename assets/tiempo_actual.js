export default function ({ data, parentElement, setStateValue }) {
  const indicador = parentElement.querySelector("span");
  if (indicador.dataset.iniciado) return;
  indicador.dataset.iniciado = "1";

  const url = new URL(data.url);
  url.search = new URLSearchParams(data.parametros);
  fetch(url, { signal: AbortSignal.timeout(8000) })
    .then(async (respuesta) => {
      const datos = respuesta.ok ? await respuesta.json() : {};
      setStateValue("respuesta", datos);
    })
    .catch(() => setStateValue("respuesta", {}));
}
