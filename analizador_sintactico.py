import os
import json
from analizador_lexico import CategoriaLexica

# Catálogo oficial de los 10 errores requeridos (Requisito VIII)
CATALOGO_ERRORES = {
    "001": "001 CONSTANTE INEXISTENTE",
    "002": "002 VARIABLE INEXISTENTE",
    "003": "003 ETIQUETA INEXISTENTE",
    "004": "004 MNEMÓNICO INEXISTENTE",
    "005": "005 INSTRUCCIÓN CARECE DE OPERANDO(S)",
    "006": "006 INSTRUCCIÓN NO LLEVA OPERANDO(S)",
    "007": "007 MAGNITUD DE OPERANDO ERRONEA",
    "008": "008 SALTO RELATIVO MUY LEJANO",
    "009": "009 INSTRUCCIÓN CARECE DE ALMENOS UN ESPACIO RELATIVO AL MARGEN",
    "010": "010 NO SE ENCUENTRA END",
}

MNEMONICOS_REL = {
    "BRA", "BNE", "BEQ", "BCC", "BCS", "BGE", "BGT", "BHI", "BHS",
    "BLE", "BLO", "BLS", "BLT", "BMI", "BPL", "BVC", "BVS", "BRN", "BSR"
}
MNEMONICOS_IMM16 = {"LDS", "LDD", "LDX", "LDY", "CPX", "CPY", "CPD", "ADDD", "SUBD"}
MNEMONICOS_BITS = {"BCLR": 2, "BSET": 2, "BRCLR": 3, "BRSET": 3}


class NodoInstruccion:
    def __init__(self, mnemonico, modo, operandos, opcode_hex, linea, columna, tamano, direccion):
        self.mnemonico = mnemonico
        self.modo = modo
        self.operandos = operandos
        self.opcode_hex = opcode_hex
        self.linea = linea
        self.columna = columna
        self.tamano = tamano
        self.direccion = direccion
        self.bytes_opcode = []
        self.bytes_operando = []


class NodoDirectiva:
    def __init__(self, directiva, operandos, linea, columna, direccion=None):
        self.directiva = directiva
        self.operandos = operandos
        self.linea = linea
        self.columna = columna
        self.direccion = direccion
        self.bytes_datos = []


class NodoError:
    def __init__(self, codigo, detalle, linea, columna, direccion=None):
        self.codigo = codigo
        titulo = CATALOGO_ERRORES.get(codigo, f"{codigo} ERROR")
        self.mensaje = f"{titulo} ({detalle})" if detalle else titulo
        self.linea = linea
        self.columna = columna
        self.direccion = direccion


class AnalizadorSintactico:
    """Primera pasada: construye el AST, tabla de etiquetas/EQU y detecta errores sintácticos."""

    def __init__(self, elementos, ruta_json=None):
        self.elementos = elementos
        self.pos = 0
        self.actual = elementos[0] if elementos else None
        self.etiquetas = {}
        self.simbolos_equ = {}
        self.errores = []
        self.dir_actual = 0x8000
        self.dir_inicial = None
        self.tiene_end = False

        if ruta_json is None:
            ruta_json = os.path.join(os.path.dirname(os.path.abspath(__file__)), "set_instrucciones_hc11.json")
        with open(ruta_json, "r", encoding="utf-8") as f:
            self.catalogo = json.load(f)

    def avanzar(self):
        self.pos += 1
        self.actual = self.elementos[self.pos] if self.pos < len(self.elementos) else None

    def fin_de_renglon(self):
        return not self.actual or self.actual.categoria in (
            CategoriaLexica.FIN_LINEA, CategoriaLexica.COMENTARIO, CategoriaLexica.FIN_ARCHIVO
        )

    def saltar_renglon(self, linea_objetivo=None):
        lin = linea_objetivo if linea_objetivo is not None else (self.actual.linea if self.actual else None)
        while self.actual and self.actual.categoria != CategoriaLexica.FIN_ARCHIVO and self.actual.linea == lin:
            if self.actual.categoria == CategoriaLexica.FIN_LINEA:
                self.avanzar()
                break
            self.avanzar()

    def error(self, codigo, detalle, lin, col):
        nodo = NodoError(codigo, detalle, lin, col, self.dir_actual)
        self.errores.append(nodo)
        self.saltar_renglon(lin)
        return nodo

    def leer_numero(self, elem):
        if elem.categoria == CategoriaLexica.HEXADECIMAL:
            return int(elem.texto, 16), len(elem.texto)
        if elem.categoria == CategoriaLexica.DECIMAL:
            return int(elem.texto, 10), 0
        return None, 0

    def leer_operandos(self):
        partes = []
        while not self.fin_de_renglon():
            if self.actual.categoria == CategoriaLexica.COMA:
                self.avanzar()
                continue
            t = self.actual
            self.avanzar()
            if t.categoria == CategoriaLexica.GATO:
                if self.fin_de_renglon():
                    partes.append({"tipo": "INVALIDO", "texto": "#"})
                    continue
                v = self.actual
                self.avanzar()
                val, lhex = self.leer_numero(v)
                es_sim = v.categoria in (CategoriaLexica.IDENTIFICADOR, CategoriaLexica.REGISTRO_IND)
                partes.append({
                    "tipo": "INMEDIATO" if (val is not None or es_sim) else "INVALIDO",
                    "es_simbolo": es_sim, "simbolo": v.texto if es_sim else None,
                    "valor": val, "long_hex": lhex, "texto": f"#{v.texto}"
                })
            elif t.categoria in (CategoriaLexica.HEXADECIMAL, CategoriaLexica.DECIMAL):
                val, lhex = self.leer_numero(t)
                pref = "$" if t.categoria == CategoriaLexica.HEXADECIMAL else ""
                partes.append({"tipo": "NUMERICO", "es_simbolo": False, "valor": val, "long_hex": lhex, "texto": f"{pref}{t.texto}"})
            elif t.categoria == CategoriaLexica.REGISTRO_IND:
                partes.append({"tipo": "REGISTRO", "valor": t.texto, "texto": t.texto})
            elif t.categoria == CategoriaLexica.IDENTIFICADOR:
                partes.append({"tipo": "SIMBOLO", "es_simbolo": True, "simbolo": t.texto, "valor": None, "texto": t.texto})
            else:
                partes.append({"tipo": "INVALIDO", "texto": t.texto})

        operandos, i = [], 0
        while i < len(partes):
            if i + 1 < len(partes) and partes[i + 1]["tipo"] == "REGISTRO" and partes[i]["tipo"] in ("NUMERICO", "SIMBOLO"):
                reg = partes[i + 1]["valor"]
                p = dict(partes[i], tipo="INDEXADO", registro=reg, texto=f"{partes[i]['texto']},{reg}")
                operandos.append(p)
                i += 2
            else:
                operandos.append(partes[i])
                i += 1
        return operandos

    def procesar_directiva(self, nombre_equ=None):
        lin, col = self.actual.linea, self.actual.columna
        directiva = "EQU" if nombre_equ else self.actual.texto
        self.avanzar()

        if directiva == "ORG":
            if self.fin_de_renglon():
                return self.error("005", "ORG", lin, col)
            val, _ = self.leer_numero(self.actual)
            if val is None or not (0 <= val <= 0xFFFF):
                return self.error("007", self.actual.texto, lin, col)
            self.dir_actual = val
            if self.dir_inicial is None:
                self.dir_inicial = val
            self.saltar_renglon()
            return NodoDirectiva("ORG", [val], lin, col, val)

        if directiva == "EQU":
            if not nombre_equ:
                if self.fin_de_renglon() or self.actual.categoria != CategoriaLexica.IDENTIFICADOR:
                    return self.error("005", "EQU", lin, col)
                nombre_equ = self.actual.texto
                self.avanzar()
            if self.fin_de_renglon():
                return self.error("005", f"EQU {nombre_equ}", lin, col)
            val, _ = self.leer_numero(self.actual)
            if val is None:
                return self.error("007", self.actual.texto, lin, col)
            self.simbolos_equ[nombre_equ] = val
            self.saltar_renglon()
            return NodoDirectiva("EQU", [{"simbolo": nombre_equ, "valor": val}], lin, col)

        if directiva == "FCB":
            ops = self.leer_operandos()
            if not ops:
                return self.error("005", "FCB", lin, col)
            nodo = NodoDirectiva("FCB", ops, lin, col, self.dir_actual)
            if self.dir_inicial is None:
                self.dir_inicial = self.dir_actual
            self.dir_actual += len(ops)
            self.saltar_renglon()
            return nodo

        if directiva == "END":
            self.tiene_end = True
            self.saltar_renglon()
            return NodoDirectiva("END", [], lin, col, self.dir_actual)

    def procesar_instruccion(self):
        mnem, lin, col, dir_inst = self.actual.texto, self.actual.linea, self.actual.columna, self.dir_actual
        if mnem not in self.catalogo:
            return self.error("004", mnem, lin, col)
        if col == 1:
            return self.error("009", mnem, lin, col)

        self.avanzar()
        ops = self.leer_operandos()
        self.saltar_renglon()
        modos = self.catalogo[mnem]

        if list(modos.keys()) == ["INH"]:
            if ops:
                return self.error("006", mnem, lin, col)
            modo = "INH"
        elif not ops:
            if "INH" not in modos:
                return self.error("005", mnem, lin, col)
            modo = "INH"
        elif any(o["tipo"] == "INVALIDO" for o in ops):
            return self.error("007", mnem, lin, col)
        elif mnem in MNEMONICOS_BITS:
            req = MNEMONICOS_BITS[mnem]
            if len(ops) != req:
                return self.error("005" if len(ops) < req else "006", mnem, lin, col)
            modo = f"IND,{ops[0]['registro']}" if ops[0]["tipo"] == "INDEXADO" else "DIR"
        else:
            if len(ops) > 1:
                return self.error("006", mnem, lin, col)
            op = ops[0]
            if mnem in MNEMONICOS_REL:
                if op["tipo"] in ("INMEDIATO", "INDEXADO"):
                    return self.error("007", op["texto"], lin, col)
                modo = "REL"
            elif op["tipo"] == "INMEDIATO":
                modo = "IMM"
            elif op["tipo"] == "INDEXADO":
                modo = f"IND,{op['registro']}"
            elif op["tipo"] == "NUMERICO":
                modo = "DIR" if (0 <= op["valor"] <= 0xFF and "DIR" in modos) else "EXT"
            else:
                sim = op.get("simbolo")
                es_dir = (sim in self.simbolos_equ and 0 <= self.simbolos_equ[sim] <= 0xFF and "DIR" in modos and mnem not in ("JMP", "JSR"))
                modo = "DIR" if es_dir else ("EXT" if "EXT" in modos else "DIR")

        if modo not in modos:
            return self.error("006", f"{mnem} ({modo})", lin, col)

        opcode = modos[modo]
        extra = 0 if modo == "INH" else (MNEMONICOS_BITS[mnem] if mnem in MNEMONICOS_BITS else (2 if (modo == "EXT" or (modo == "IMM" and mnem in MNEMONICOS_IMM16)) else 1))
        tam = (len(opcode) // 2) + extra
        if self.dir_inicial is None:
            self.dir_inicial = dir_inst
        self.dir_actual += tam
        return NodoInstruccion(mnem, modo, ops, opcode, lin, col, tam, dir_inst)

    def analizar(self):
        ast, ultima_lin = [], 1
        while self.actual and self.actual.categoria != CategoriaLexica.FIN_ARCHIVO:
            if self.actual.categoria in (CategoriaLexica.FIN_LINEA, CategoriaLexica.COMENTARIO):
                self.avanzar()
                continue
            ultima_lin = self.actual.linea
            sig = self.elementos[self.pos + 1] if self.pos + 1 < len(self.elementos) else None

            if self.actual.categoria in (CategoriaLexica.IDENTIFICADOR, CategoriaLexica.ETIQUETA) and sig and sig.categoria == CategoriaLexica.DIRECTIVA and sig.texto == "EQU":
                sim = self.actual.texto
                self.avanzar()
                ast.append(self.procesar_directiva(nombre_equ=sim))
                continue

            if self.actual.categoria == CategoriaLexica.ETIQUETA or (self.actual.categoria == CategoriaLexica.IDENTIFICADOR and self.actual.columna == 1 and self.actual.texto not in self.catalogo):
                self.etiquetas[self.actual.texto] = self.dir_actual
                self.avanzar()
                if self.fin_de_renglon():
                    self.saltar_renglon()
                    continue

            if self.actual.categoria == CategoriaLexica.DIRECTIVA:
                ast.append(self.error("009", self.actual.texto, self.actual.linea, 1) if self.actual.columna == 1 else self.procesar_directiva())
            else:
                ast.append(self.procesar_instruccion())

            if self.tiene_end:
                break

        if not self.tiene_end:
            lin_fin = self.actual.linea if self.actual else ultima_lin
            ast.append(self.error("010", "", lin_fin, 1))
        return ast
