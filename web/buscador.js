const formulario = document.querySelector('#busqueda');
const consulta = document.querySelector('#consulta');
const documento = document.querySelector('#documento');
const todos = document.querySelector('#todos');
const estado = document.querySelector('#estado');
const resultados = document.querySelector('#resultados');
const mas = document.querySelector('#mas');
const botonBuscar = formulario.querySelector('[type="submit"]');
const porLote = 15;

let db;
let catalogo;
let busqueda;
let mostradas = 0;

async function cargar(url) {
  const respuesta = await fetch(url);
  if (!respuesta.ok) throw new Error(`No se pudo cargar ${url}`);
  return respuesta;
}

async function abrirIndice() {
  const [{ default: iniciarSQLite }, indice, config] = await Promise.all([
    import('./sqlite/index.mjs'),
    cargar('./indice.sqlite').then((r) => r.arrayBuffer()),
    cargar('./config.json').then((r) => r.json()),
  ]);
  const sqlite = await iniciarSQLite();
  const database = new sqlite.oo1.DB();
  const memoria = sqlite.wasm.allocFromTypedArray(indice);
  const { capi } = sqlite;
  database.checkRc(capi.sqlite3_deserialize(
    database.pointer, 'main', memoria, indice.byteLength, indice.byteLength,
    capi.SQLITE_DESERIALIZE_FREEONCLOSE | capi.SQLITE_DESERIALIZE_READONLY,
  ));
  db = database;
  catalogo = config;

  document.querySelector('#alcance').textContent = `${config.paginas} páginas de ${config.documentos} documentos`;
  const opciones = Object.keys(config.fuentes).map((id) => new Option(id));
  document.querySelector('#documentos').replaceChildren(...opciones);
  estado.textContent = 'Escribe una pregunta o prueba una búsqueda de ejemplo.';
}

function raiz(palabra) {
  const recorte = palabra.length >= 8 ? 2 : palabra.length >= 6 ? 1 : 0;
  return palabra.slice(0, palabra.length - recorte);
}

function consultaTematica(texto) {
  const normalizado = texto.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  const palabras = normalizado.match(/[\p{L}\p{N}_'-]+/gu) ?? [];
  const grupos = [...new Set(palabras)].filter((p) => p.length > 2 && !catalogo.stopwords.includes(p));
  return grupos.map((palabra) => {
    const variantes = new Set([raiz(palabra)]);
    for (const [clave, traducciones] of Object.entries(catalogo.glosario)) {
      if (palabra.startsWith(clave.slice(0, Math.max(5, clave.length - 2)))) {
        for (const traduccion of traducciones) variantes.add(raiz(traduccion));
      }
    }
    return `(${[...variantes].map((v) => `contenido:"${v}"${/^\p{L}+$/u.test(v) ? '*' : ''}`).join(' OR ')})`;
  }).join(todos.checked ? ' AND ' : ' OR ');
}

const confusiones = { z: '2', o: '0', 5: '0', s: '0', b: '8', i: '1', l: '1' };

function consultaLiteral(texto) {
  return texto.replaceAll('"', '').split(/\s+/).filter((t) => /[\p{L}\p{N}]/u.test(t)).map((palabra) => {
    const codigo = /^[\p{L}\p{N}]+$/u.test(palabra);
    const equivoco = codigo && (/^\d{5,}$/.test(palabra) || (/\p{L}/u.test(palabra) && /\p{N}/u.test(palabra)));
    const literal = `contenido:"${palabra}"`;
    if (!equivoco) return literal;
    const canon = palabra.toLowerCase().replace(/[zo5sbil]/g, (letra) => confusiones[letra]);
    return `(${literal} OR canon:"k${canon}")`;
  }).join(' AND ');
}

function elemento(etiqueta, texto, clase) {
  const nodo = document.createElement(etiqueta);
  nodo.textContent = texto;
  if (clase) nodo.className = clase;
  return nodo;
}

function resultado(fila) {
  const articulo = elemento('article', '');
  const titulo = elemento('h3', fila.doc_id);
  titulo.append(elemento('span', `Página ${fila.pagina}`, 'pagina'));
  articulo.append(titulo);

  const fragmento = elemento('p', '', 'fragmento');
  for (const [i, pieza] of fila.fragmento.split(/[\u0001\u0002]/).entries()) {
    const texto = pieza.replace(/\s+/g, ' ');
    fragmento.append(i % 2 ? elemento('mark', texto) : document.createTextNode(texto));
  }
  articulo.append(fragmento);

  const detalle = elemento('details', '');
  detalle.append(elemento('summary', 'Leer el texto de la página'));
  detalle.append(elemento('p', fila.contenido.trim() || 'Página sin texto reconocible.', 'texto-ocr'));
  articulo.append(detalle);
  if (Object.hasOwn(catalogo.fuentes, fila.doc_id)) {
    const original = new URL(catalogo.fuentes[fila.doc_id]);
    original.hash = `page=${fila.pagina}`;
    const enlace = elemento('a', 'Abrir página en el National Security Archive', 'fuente');
    enlace.href = original.href;
    enlace.target = '_blank';
    enlace.rel = 'noopener noreferrer';
    articulo.append(enlace);
  }
  return articulo;
}

function mostrarResultados() {
  const filas = db.selectObjects(`
    SELECT doc_id, pagina, contenido,
           snippet(texto, 2, char(1), char(2), ' … ', 32) AS fragmento
    FROM texto
    WHERE texto MATCH ? AND (? = '' OR doc_id = ?)
    ORDER BY rank, doc_id, pagina
    LIMIT ? OFFSET ?`,
    [busqueda.fts, busqueda.documento, busqueda.documento, porLote + 1, mostradas]);
  const pagina = filas.slice(0, porLote);
  resultados.append(...pagina.map(resultado));
  mostradas += pagina.length;
  mas.hidden = filas.length <= porLote;
  if (mostradas) {
    const sustantivo = mostradas === 1 ? 'página' : 'páginas';
    estado.textContent = `${mostradas} ${sustantivo} para «${busqueda.texto}».`;
  } else {
    estado.textContent = 'Sin coincidencias. Prueba con menos palabras, un término en inglés u otro documento.';
  }
}

function modoSeleccionado() {
  return formulario.elements.modo.value;
}

function actualizarModo() {
  const literal = modoSeleccionado() === 'literal';
  todos.disabled = literal;
  consulta.placeholder = literal ? 'Escribe un nombre, una palabra o un código' : '¿Qué dicen los cables sobre Mapiripán?';
}

const carga = abrirIndice().catch((error) => {
  console.error(error);
  estado.textContent = 'No se pudo cargar el índice. Recarga la página para volver a intentarlo.';
});

formulario.addEventListener('submit', async (evento) => {
  evento.preventDefault();
  botonBuscar.disabled = true;
  await carga;
  botonBuscar.disabled = false;
  if (!db) return;
  resultados.replaceChildren();
  mostradas = 0;
  mas.hidden = true;
  const texto = consulta.value.trim();
  const fts = modoSeleccionado() === 'literal' ? consultaLiteral(texto) : consultaTematica(texto);
  if (!fts) {
    estado.textContent = 'Escribe una palabra de contenido o un código para buscar.';
    return;
  }
  busqueda = { texto, fts, documento: documento.value.trim() };
  mostrarResultados();
});

for (const modo of formulario.querySelectorAll('[name="modo"]')) {
  modo.addEventListener('change', actualizarModo);
}
for (const ejemplo of formulario.querySelectorAll('[data-ejemplo]')) {
  ejemplo.addEventListener('click', () => {
    formulario.elements.modo.value = ejemplo.dataset.modo ?? 'tema';
    actualizarModo();
    consulta.value = ejemplo.dataset.ejemplo;
    formulario.requestSubmit();
  });
}
mas.addEventListener('click', mostrarResultados);
