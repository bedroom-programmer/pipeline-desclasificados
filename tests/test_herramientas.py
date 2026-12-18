import json, tempfile, unittest
from pathlib import Path
import pytest
import revisar, generar_registros as g, procesar, indexar_texto


class Revision(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.rec = self.d / "r.json"; self.log = self.d / "log.jsonl"
        self.rec.write_text(json.dumps([{"doc_id": "a", "title_es": "t"}]))

    def test_verificacion_y_obsolescencia(self):
        r = revisar.cargar(self.rec)["a"]
        self.assertEqual(revisar.estado(r, {}), "pendiente")
        revisar.registrar("a", "verificado", "ana", records=self.rec, log=self.log)
        self.assertEqual(revisar.estado(r, revisar.decisiones(self.log)), "verificado")
        cambiado = {**r, "title_es": "otro"}
        self.assertEqual(revisar.estado(cambiado, revisar.decisiones(self.log)), "pendiente_obsoleta")

    def test_validaciones(self):
        with self.assertRaises(ValueError): revisar.registrar("a", "verificado", " ", records=self.rec, log=self.log)
        with self.assertRaises(ValueError): revisar.registrar("a", "rechazado", "ana", records=self.rec, log=self.log)
        with self.assertRaises(KeyError): revisar.registrar("zz", "verificado", "ana", records=self.rec, log=self.log)


class Generacion(unittest.TestCase):
    def test_citas_literales(self):
        pages = {1: "The Army  executed nine people."}
        d, bad = g.filtrar_citas({"key_quotes": [{"page": 1, "quote_en": "army executed NINE people"},
                                                  {"page": 1, "quote_en": "invented"}, {"page": 2, "quote_en": "x"}]}, pages)
        self.assertEqual(len(d["key_quotes"]), 1); self.assertEqual(len(bad), 2)


class Calidad(unittest.TestCase):
    def test_calidad(self):
        self.assertEqual(procesar.calidad(""), (0.0, 0.0))
        limpio, buenas = procesar.calidad("The army moved north today")
        self.assertGreater(buenas, 0.8); self.assertGreater(limpio, 0.95)
        self.assertLess(procesar.calidad("@#$ %^& ~~ ** || //")[1], 0.1)

    def test_indice(self):
        d = Path(tempfile.mkdtemp()); (d / "ocr" / "x").mkdir(parents=True)
        (d / "ocr/x/p0001.json").write_text(json.dumps(dict(doc_id="x", pagina=1, sha256="h", estado="ok", caracteres=60, texto="Paramilitares en Urabá " * 3)))
        indexar_texto.construir(d / "ocr", d / "i.sqlite")
        import sqlite3
        self.assertEqual(sqlite3.connect(d / "i.sqlite").execute("select count(*) from texto where texto match 'uraba'").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()


class Prioridad(unittest.TestCase):
    def test_primera_fuente_gana_y_acuerdo(self):
        import ocr_vision
        d = Path(tempfile.mkdtemp())
        for fuente in ("a", "b"):
            (d / fuente / "x").mkdir(parents=True); (d / fuente / "x" / "p0001.json").write_text("{}")
        self.assertEqual(indexar_texto.paginas([d / "a", d / "b"])[0].parent.parent.name, "a")
        self.assertGreater(ocr_vision.acuerdo("The Army stopped all programs", "the army STOPPED all programs."), 0.9)
        self.assertLess(ocr_vision.acuerdo("The Army stopped all programs", "xx yy zz ww"), 0.2)


def test_verificar_entorno_sin_pdfs(tmp_path):
    import procesar
    problemas = procesar.verificar_entorno(tmp_path)
    assert any("No hay PDFs" in p for p in problemas)


def test_busqueda_tolera_confusiones_z_2_y_5_0(tmp_path):
    import indexar_texto as ix, json, sqlite3
    d = tmp_path / "ocr" / "doc1"; d.mkdir(parents=True)
    (d / "p0001.json").write_text(json.dumps({"doc_id": "doc1", "pagina": 1, "sha256": "x", "estado": "ok", "caracteres": 90,
        "texto": "BOGOTA 11877 02 OF 05 2717492 exencion 20X1 y texto largo para pasar el minimo de caracteres"}))
    db = tmp_path / "i.sqlite"
    ix.construir(tmp_path / "ocr", db)
    con = sqlite3.connect(db)
    for consulta in ("271749Z", "2717492", "25X1", "20X1"):
        n = con.execute("SELECT count(*) FROM texto WHERE texto MATCH ?", (ix.consulta_fts(consulta),)).fetchone()[0]
        assert n == 1, consulta
    assert con.execute("SELECT count(*) FROM texto WHERE texto MATCH ?", (ix.consulta_fts("999999"),)).fetchone()[0] == 0


def test_preguntar_expande_espanol_a_ingles_y_cita(tmp_path):
    import preguntar, indexar_texto as ix, json
    d = tmp_path / "ocr" / "docA"; d.mkdir(parents=True)
    (d / "p0003.json").write_text(json.dumps({"doc_id": "docA", "pagina": 3, "sha256": "x", "estado": "ok", "caracteres": 120,
        "texto": "The paramilitary groups were accused of the massacre in Mapiripan; judges were bribed in the region."}))
    (tmp_path / "ocr" / "docB").mkdir()
    (tmp_path / "ocr" / "docB" / "p0001.json").write_text(json.dumps({"doc_id": "docB", "pagina": 1, "sha256": "y", "estado": "ok", "caracteres": 90,
        "texto": "Weather report for the capital with nothing relevant to the question asked here at all"}))
    db = tmp_path / "i.sqlite"
    ix.construir(tmp_path / "ocr", db)
    res = preguntar.buscar(db, "¿Qué dicen sobre paramilitares y la masacre de Mapiripán?")
    assert [(r["doc_id"], r["pagina"]) for r in res] == [("docA", 3)]
    assert preguntar.buscar(db, "sobornos a jueces")[0]["doc_id"] == "docA"
    assert preguntar.buscar(db, "paramilitares", doc="docB") == []
    assert preguntar.terminos("¿Qué dicen los cables sobre Urabá?") == ["uraba"]


def test_indice_de_consulta_usa_solo_documentos_del_catalogo(tmp_path):
    import sqlite3

    ocr = tmp_path / "ocr"
    for doc_id in ("publicado", "excluido"):
        carpeta = ocr / doc_id
        carpeta.mkdir(parents=True)
        (carpeta / "p0001.json").write_text(json.dumps({
            "doc_id": doc_id, "pagina": 1, "sha256": "x", "estado": "ok",
            "texto": "Sample text from the OCR.", "caracteres": 21,
        }))
    db = tmp_path / "indice.sqlite"
    indexar_texto.construir(ocr, db, documentos={"publicado"})
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT doc_id FROM paginas").fetchall() == [("publicado",)]
        assert con.execute("SELECT doc_id FROM texto").fetchall() == [("publicado",)]


def test_busqueda_sin_indice_local_usa_el_incluido(tmp_path, monkeypatch):
    local = tmp_path / "local.sqlite"
    incluido = tmp_path / "incluido.sqlite"
    incluido.touch()
    monkeypatch.setattr(indexar_texto, "INDICE_LOCAL", local)
    monkeypatch.setattr(indexar_texto, "INDICE_INCLUIDO", incluido)
    assert indexar_texto.indice_para_consulta(None) == incluido

    local.touch()
    assert indexar_texto.indice_para_consulta(None) == local
    assert indexar_texto.indice_para_consulta(incluido) == incluido


@pytest.mark.parametrize(("respuesta", "esperado"), [
    ("Se menciona a Castaño [1].", "Se menciona a Castaño [1]."),
    ("Cita inventada [9].", "no incluyó referencias válidas"),
    ("SIN_EVIDENCIA", "no aportan evidencia suficiente"),
])
def test_consulta_natural_busca_alternativas_y_comprueba_citas(monkeypatch, capsys, respuesta, esperado):
    import llm
    import preguntar

    prompts = []

    def completar(prompt, **opciones):
        assert opciones["backend"] == "openai"
        prompts.append(prompt)
        return "Castano" if len(prompts) == 1 else respuesta

    monkeypatch.setattr(llm, "elegir_backend", lambda pedido: pedido)
    monkeypatch.setattr(llm, "completar", completar)
    preguntar.main([
        "--natural", "--backend", "openai", "--db", str(indexar_texto.INDICE_INCLUIDO),
        "--doc", "nsarchive-ebb649-19980306", "--max", "1", "¿Quién aparece en el informe?",
    ])
    salida = capsys.readouterr().out
    assert esperado in salida
    assert "[1] nsarchive-ebb649-19980306" in salida
    assert "Cita inventada" not in salida
    assert len(json.loads(prompts[1])["paginas"]) == 1


def test_duplicados_agrupa_documentos_casi_identicos():
    import duplicados
    base = {f"palabra{chr(97 + i)}{chr(97 + j)}" for i in range(9) for j in range(12)}
    docs = {"a": base, "b": base | {"extrapalabra"}, "c": {f"otrotexto{chr(97 + i)}{chr(97 + j)}" for i in range(9) for j in range(12)}}
    pares, gr = duplicados.grupos(docs, 0.6)
    assert gr == [["a", "b"]] and pares[0][1:] == ("a", "b")


def test_localizar_cita_literal_parecida_y_ausente():
    import revisar
    pagina = "Relleno. " * 100 + "THE NINE WERE EXECUTED\nBY THE ARMY, and then dressed." + " Cola." * 100
    parte, frag = revisar.localizar("the nine were executed by the army", pagina)
    assert parte == 1.0 and ">>THE NINE WERE EXECUTED BY THE ARMY<<" in frag
    parte, _ = revisar.localizar("the nine were executed by the army", pagina.replace("EXECUTED", "EXECUTFD"))
    assert 0.8 <= parte < 1.0
    assert revisar.localizar("bananas were exported to Europe last winter", pagina)[0] < 0.5


def test_mejor_fuente_elige_el_ocr_que_contiene_la_cita(tmp_path):
    import revisar, json
    for nombre, texto in (("vision", "nada que ver aqui"), ("tess", "clear case of army complicity")):
        d = tmp_path / nombre / "doc"; d.mkdir(parents=True)
        (d / "p0002.json").write_text(json.dumps({"texto": texto}))
    parte, _, fuente = revisar.mejor_fuente("doc", 2, "clear case of army complicity", [tmp_path / "vision", tmp_path / "tess"])
    assert parte == 1.0 and fuente == "tess"
    assert revisar.mejor_fuente("doc", 9, "x", [tmp_path / "vision"])[2] == "sin OCR"
