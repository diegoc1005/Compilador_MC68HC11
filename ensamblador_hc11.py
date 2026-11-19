import os
import json
from analizador_lexico import CategoriaLexica


# Catálogo de los 10 errores requeridos en la especificación del proyecto (Requisito VIII)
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

# Mnemónicos de salto relativo (Modo REL)
MNEMONICOS_RELATIVOS = {
    "BRA", "BNE", "BEQ", "BCC", "BCS", "BGE", "BGT", "BHI", "BHS",
    "BLE", "BLO", "BLS", "BLT", "BMI", "BPL", "BVC", "BVS", "BRN", "BSR"
}

# Mnemónicos cuyo operando inmediato (IMM) es de 16 bits (2 bytes)
MNEMONICOS_IMM_16BITS = {"LDS", "LDD", "LDX", "LDY", "CPX", "CPY", "CPD", "ADDD", "SUBD"}

# Instrucciones especiales con múltiples operandos
MNEMONICOS_BITS_2OP = {"BCLR", "BSET"}
MNEMONICOS_BITS_3OP = {"BRCLR", "BRSET"}


class RegistroInstruccion:
    """Representa una instrucción ensamblada con su dirección, modo, opcode y bytes."""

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


class RegistroDirectiva:
    """Representa una directiva de ensamblador (ORG, EQU, FCB, END)."""

    def __init__(self, directiva, operandos, linea, columna, direccion=None):
        self.directiva = directiva
        self.operandos = operandos
        self.linea = linea
        self.columna = columna
        self.direccion = direccion
        self.bytes_datos = []


class RegistroEtiqueta:
    """Representa una etiqueta asociada a una localidad de memoria."""

    def __init__(self, nombre, linea, columna, direccion):
        self.nombre = nombre
        self.linea = linea
        self.columna = columna
        self.direccion = direccion


class RegistroError:
    """Representa un error detectado durante el ensamblado con su código oficial (001-010)."""

    def __init__(self, codigo, detalle, linea, columna, direccion=None):
        self.codigo = codigo
        self.titulo = CATALOGO_ERRORES.get(codigo, f"{codigo} ERROR")
        self.mensaje = f"{self.titulo} ({detalle})" if detalle else self.titulo
        self.detalle = detalle
        self.linea = linea
        self.columna = columna
        self.direccion = direccion


class EnsambladorHC11:
    """
    Motor de compilación en 2 pasadas para el lenguaje ensamblador del MC68HC11.
    - Primera pasada: Procesa directivas (ORG, EQU, FCB, END), registra etiquetas,
      determina modos de direccionamiento y calcula las direcciones de memoria.
    - Segunda pasada: Resuelve constantes, variables y etiquetas, calcula los saltos
      relativos en complemento a 2 y valida todos los errores del catálogo (001-010).
    """

    def __init__(self, elementos_lexicos, ruta_json=None):
        self.elementos = elementos_lexicos
        self.pos = 0
        self.actual = self.elementos[0] if self.elementos else None
        self.etiquetas = {}          # {nombre_etiqueta: direccion}
        self.simbolos_equ = {}       # {nombre_simbolo: valor}
        self.errores = []            # Lista de RegistroError
        self.contador_localidad = 0x8000
        self.direccion_inicial = None
        self.tiene_end = False

        if ruta_json is None:
            base = os.path.dirname(os.path.abspath(__file__))
            ruta_json = os.path.join(base, "set_instrucciones_hc11.json")

        with open(ruta_json, "r", encoding="utf-8") as f:
            self.catalogo_instrucciones = json.load(f)

    def avanzar(self):
        """Avanza al siguiente elemento léxico."""
        self.pos += 1
        if self.pos < len(self.elementos):
            self.actual = self.elementos[self.pos]
        else:
            self.actual = None

    def mirar_adelante(self, desplazamiento=1):
        """Consulta un elemento léxico futuro sin avanzar la posición actual."""
        idx = self.pos + desplazamiento
        if 0 <= idx < len(self.elementos):
            return self.elementos[idx]
        return None

    def ir_a_fin_de_linea(self):
        """Avanza hasta terminar el renglón actual."""
        while self.actual and self.actual.categoria not in (
            CategoriaLexica.FIN_LINEA, CategoriaLexica.FIN_ARCHIVO
        ):
            self.avanzar()
        if self.actual and self.actual.categoria == CategoriaLexica.FIN_LINEA:
            self.avanzar()

    def omitir_lineas_vacias(self):
        """Salta renglones vacíos o que solo contienen comentarios."""
        while self.actual and self.actual.categoria in (
            CategoriaLexica.FIN_LINEA, CategoriaLexica.COMENTARIO
        ):
            self.avanzar()

    def registrar_error(self, codigo, detalle, linea, col):
        """Agrega un error del catálogo (001-010) a la lista de errores."""
        err = RegistroError(codigo, detalle, linea, col, direccion=self.contador_localidad)
        self.errores.append(err)
        return err

    def convertir_numero(self, elem):
        """Convierte un elemento HEXADECIMAL o DECIMAL a entero y devuelve (valor, digitos_hex)."""
        if elem.categoria == CategoriaLexica.HEXADECIMAL:
            return int(elem.texto, 16), len(elem.texto)
        if elem.categoria == CategoriaLexica.DECIMAL:
            return int(elem.texto, 10), 0
        return None, 0

    def leer_componente_operando(self):
        """Lee un componente individual de la zona de operandos."""
        if not self.actual or self.actual.categoria in (
            CategoriaLexica.FIN_LINEA, CategoriaLexica.COMENTARIO, CategoriaLexica.FIN_ARCHIVO
        ):
            return None

        elem = self.actual

        # Modo inmediato (#)
        if elem.categoria == CategoriaLexica.GATO:
            self.avanzar()
            if not self.actual or self.actual.categoria in (
                CategoriaLexica.FIN_LINEA, CategoriaLexica.COMENTARIO, CategoriaLexica.FIN_ARCHIVO
            ):
                return {"tipo": "INVALIDO", "texto": "#"}
            sig = self.actual
            self.avanzar()
            if sig.categoria in (CategoriaLexica.HEXADECIMAL, CategoriaLexica.DECIMAL):
                val, long_hex = self.convertir_numero(sig)
                return {
                    "tipo": "INMEDIATO",
                    "es_simbolo": False,
                    "valor": val,
                    "long_hex": long_hex,
                    "texto": f"#{sig.texto}",
                }
            if sig.categoria in (CategoriaLexica.IDENTIFICADOR, CategoriaLexica.REGISTRO_IND):
                return {
                    "tipo": "INMEDIATO",
                    "es_simbolo": True,
                    "simbolo": sig.texto,
                    "valor": None,
                    "long_hex": 0,
                    "texto": f"#{sig.texto}",
                }
            return {"tipo": "INVALIDO", "texto": f"#{sig.texto}"}

        # Valor numérico directo o extendido
        if elem.categoria in (CategoriaLexica.HEXADECIMAL, CategoriaLexica.DECIMAL):
            self.avanzar()
            val, long_hex = self.convertir_numero(elem)
            prefijo = "$" if elem.categoria == CategoriaLexica.HEXADECIMAL else ""
            return {
                "tipo": "NUMERICO",
                "es_simbolo": False,
                "valor": val,
                "long_hex": long_hex,
                "texto": f"{prefijo}{elem.texto}",
            }

        # Registro X o Y
        if elem.categoria == CategoriaLexica.REGISTRO_IND:
            self.avanzar()
            return {"tipo": "REGISTRO", "valor": elem.texto, "texto": elem.texto}

        # Símbolo (etiqueta, constante o variable)
        if elem.categoria == CategoriaLexica.IDENTIFICADOR:
            self.avanzar()
            return {
                "tipo": "SIMBOLO",
                "es_simbolo": True,
                "simbolo": elem.texto,
                "valor": None,
                "texto": elem.texto,
            }

        self.avanzar()
        return {"tipo": "INVALIDO", "texto": elem.texto}

    def extraer_operandos_linea(self):
        """Extrae todos los operandos de una instrucción y agrupa los modos indexados (,X / ,Y)."""
        componentes = []
        while self.actual and self.actual.categoria not in (
            CategoriaLexica.FIN_LINEA, CategoriaLexica.COMENTARIO, CategoriaLexica.FIN_ARCHIVO
        ):
            if self.actual.categoria == CategoriaLexica.COMA:
                self.avanzar()
                continue
            comp = self.leer_componente_operando()
            if comp:
                componentes.append(comp)

        operandos = []
        i = 0
        while i < len(componentes):
            actual = componentes[i]
            if (
                i + 1 < len(componentes)
                and componentes[i + 1]["tipo"] == "REGISTRO"
                and actual["tipo"] in ("NUMERICO", "SIMBOLO")
            ):
                reg = componentes[i + 1]["valor"]
                operandos.append({
                    "tipo": "INDEXADO",
                    "registro": reg,
                    "es_simbolo": actual.get("es_simbolo", False),
                    "simbolo": actual.get("simbolo"),
                    "valor": actual.get("valor"),
                    "long_hex": actual.get("long_hex", 0),
                    "texto": f"{actual['texto']},{reg}",
                })
                i += 2
            else:
                operandos.append(actual)
                i += 1
        return operandos

    def procesar_equ(self, nombre_simbolo, linea, col):
        """Procesa la directiva EQU asociando un valor numérico a un símbolo."""
        self.avanzar()  # Consumir EQU
        if not self.actual or self.actual.categoria in (
            CategoriaLexica.FIN_LINEA, CategoriaLexica.COMENTARIO, CategoriaLexica.FIN_ARCHIVO
        ):
            err = self.registrar_error("005", f"EQU sin valor para {nombre_simbolo}", linea, col)
            self.ir_a_fin_de_linea()
            return err

        elem_val = self.actual
        if elem_val.categoria in (CategoriaLexica.HEXADECIMAL, CategoriaLexica.DECIMAL):
            valor, _ = self.convertir_numero(elem_val)
            self.simbolos_equ[nombre_simbolo] = valor
            self.avanzar()
            self.ir_a_fin_de_linea()
            return RegistroDirectiva("EQU", [{"simbolo": nombre_simbolo, "valor": valor}], linea, col)

        err = self.registrar_error("007", f"Valor inválido en EQU: {elem_val.texto}", linea, col)
        self.ir_a_fin_de_linea()
        return err

    def procesar_directiva(self):
        """Procesa las directivas ORG, EQU, FCB y END."""
        directiva = self.actual.texto
        linea, col = self.actual.linea, self.actual.columna
        self.avanzar()

        if directiva == "ORG":
            if not self.actual or self.actual.categoria in (
                CategoriaLexica.FIN_LINEA, CategoriaLexica.COMENTARIO, CategoriaLexica.FIN_ARCHIVO
            ):
                err = self.registrar_error("005", "ORG carece de operando", linea, col)
                self.ir_a_fin_de_linea()
                return err

            if self.actual.categoria in (CategoriaLexica.HEXADECIMAL, CategoriaLexica.DECIMAL):
                dir_org, _ = self.convertir_numero(self.actual)
                if dir_org < 0 or dir_org > 0xFFFF:
                    err = self.registrar_error("007", f"ORG fuera de rango: ${dir_org:X}", linea, col)
                    self.ir_a_fin_de_linea()
                    return err
                self.contador_localidad = dir_org
                if self.direccion_inicial is None:
                    self.direccion_inicial = dir_org
                self.avanzar()
                self.ir_a_fin_de_linea()
                return RegistroDirectiva("ORG", [{"direccion": dir_org}], linea, col, direccion=dir_org)

            err = self.registrar_error("007", f"Operando inválido en ORG: {self.actual.texto}", linea, col)
            self.ir_a_fin_de_linea()
            return err

        if directiva == "EQU":
            if self.actual and self.actual.categoria == CategoriaLexica.IDENTIFICADOR:
                simbolo = self.actual.texto
                return self.procesar_equ(simbolo, linea, col)
            err = self.registrar_error("005", "Directiva EQU incompleta", linea, col)
            self.ir_a_fin_de_linea()
            return err

        if directiva == "FCB":
            ops = self.extraer_operandos_linea()
            self.ir_a_fin_de_linea()
            if not ops:
                return self.registrar_error("005", "FCB carece de operando(s)", linea, col)

            reg = RegistroDirectiva("FCB", ops, linea, col, direccion=self.contador_localidad)
            bytes_fcb = []
            for op in ops:
                if op["tipo"] == "NUMERICO":
                    val = op["valor"]
                elif op["tipo"] == "SIMBOLO" and op["simbolo"] in self.simbolos_equ:
                    val = self.simbolos_equ[op["simbolo"]]
                else:
                    return self.registrar_error("001", op.get("texto", ""), linea, col)

                if val < 0 or val > 0xFF:
                    return self.registrar_error("007", op.get("texto", ""), linea, col)
                bytes_fcb.append(val & 0xFF)

            reg.bytes_datos = bytes_fcb
            if self.direccion_inicial is None:
                self.direccion_inicial = self.contador_localidad
            self.contador_localidad += len(bytes_fcb)
            return reg

        if directiva == "END":
            self.tiene_end = True
            self.ir_a_fin_de_linea()
            return RegistroDirectiva("END", [], linea, col, direccion=self.contador_localidad)

        err = self.registrar_error("004", directiva, linea, col)
        self.ir_a_fin_de_linea()
        return err

    def procesar_instruccion(self):
        """Analiza una instrucción en la Primera Pasada y calcula su tamaño en bytes."""
        mnemonico = self.actual.texto
        linea, col = self.actual.linea, self.actual.columna
        dir_actual = self.contador_localidad

        # Error 004: Mnemónico inexistente
        if mnemonico not in self.catalogo_instrucciones:
            self.avanzar()
            self.ir_a_fin_de_linea()
            return self.registrar_error("004", mnemonico, linea, col)

        # Error 009: Instrucción carece de al menos un espacio relativo al margen
        if col == 1:
            self.avanzar()
            self.ir_a_fin_de_linea()
            return self.registrar_error("009", mnemonico, linea, col)

        self.avanzar()
        operandos = self.extraer_operandos_linea()
        self.ir_a_fin_de_linea()

        modos_disponibles = self.catalogo_instrucciones[mnemonico]

        # 1. Instrucciones exclusivamente Inherentes (INH)
        if list(modos_disponibles.keys()) == ["INH"]:
            if operandos:
                return self.registrar_error("006", mnemonico, linea, col)
            opcode = modos_disponibles["INH"]
            tamano = len(opcode) // 2
            if self.direccion_inicial is None:
                self.direccion_inicial = dir_actual
            self.contador_localidad += tamano
            return RegistroInstruccion(mnemonico, "INH", [], opcode, linea, col, tamano, dir_actual)

        # 2. Instrucción sin operandos
        if not operandos:
            if "INH" in modos_disponibles:
                opcode = modos_disponibles["INH"]
                tamano = len(opcode) // 2
                if self.direccion_inicial is None:
                    self.direccion_inicial = dir_actual
                self.contador_localidad += tamano
                return RegistroInstruccion(mnemonico, "INH", [], opcode, linea, col, tamano, dir_actual)
            return self.registrar_error("005", mnemonico, linea, col)

        for op in operandos:
            if op["tipo"] == "INVALIDO":
                return self.registrar_error("007", op.get("texto", ""), linea, col)

        # 3. Instrucciones BCLR y BSET (2 operandos)
        if mnemonico in MNEMONICOS_BITS_2OP:
            if len(operandos) < 2:
                return self.registrar_error("005", mnemonico, linea, col)
            if len(operandos) > 2:
                return self.registrar_error("006", mnemonico, linea, col)

            primero = operandos[0]
            if primero["tipo"] == "INDEXADO":
                modo = f"IND,{primero['registro']}"
            elif primero["tipo"] in ("NUMERICO", "SIMBOLO"):
                modo = "DIR"
            else:
                return self.registrar_error("007", primero.get("texto", ""), linea, col)

            opcode = modos_disponibles[modo]
            tamano = (len(opcode) // 2) + 2
            if self.direccion_inicial is None:
                self.direccion_inicial = dir_actual
            self.contador_localidad += tamano
            return RegistroInstruccion(mnemonico, modo, operandos, opcode, linea, col, tamano, dir_actual)

        # 4. Instrucciones BRCLR y BRSET (3 operandos)
        if mnemonico in MNEMONICOS_BITS_3OP:
            if len(operandos) < 3:
                return self.registrar_error("005", mnemonico, linea, col)
            if len(operandos) > 3:
                return self.registrar_error("006", mnemonico, linea, col)

            primero = operandos[0]
            if primero["tipo"] == "INDEXADO":
                modo = f"IND,{primero['registro']}"
            elif primero["tipo"] in ("NUMERICO", "SIMBOLO"):
                modo = "DIR"
            else:
                return self.registrar_error("007", primero.get("texto", ""), linea, col)

            opcode = modos_disponibles[modo]
            tamano = (len(opcode) // 2) + 3
            if self.direccion_inicial is None:
                self.direccion_inicial = dir_actual
            self.contador_localidad += tamano
            return RegistroInstruccion(mnemonico, modo, operandos, opcode, linea, col, tamano, dir_actual)

        # 5. Instrucciones estándar de 1 operando
        if len(operandos) > 1:
            return self.registrar_error("006", mnemonico, linea, col)

        op = operandos[0]

        if mnemonico in MNEMONICOS_RELATIVOS:
            if op["tipo"] in ("INMEDIATO", "INDEXADO"):
                return self.registrar_error("007", op.get("texto", ""), linea, col)
            modo = "REL"
        elif op["tipo"] == "INMEDIATO":
            modo = "IMM"
        elif op["tipo"] == "INDEXADO":
            modo = f"IND,{op['registro']}"
        elif op["tipo"] == "NUMERICO":
            val = op["valor"]
            if val < 0 or val > 0xFFFF:
                return self.registrar_error("007", op["texto"], linea, col)
            if val <= 0xFF and "DIR" in modos_disponibles:
                modo = "DIR"
            elif "EXT" in modos_disponibles:
                modo = "EXT"
            else:
                modo = "DIR"
        elif op["tipo"] == "SIMBOLO":
            simbolo = op["simbolo"]
            if mnemonico in ("JMP", "JSR"):
                modo = "EXT"
            elif simbolo in self.simbolos_equ:
                val_sim = self.simbolos_equ[simbolo]
                if 0 <= val_sim <= 0xFF and "DIR" in modos_disponibles:
                    modo = "DIR"
                else:
                    modo = "EXT"
            else:
                modo = "EXT" if "EXT" in modos_disponibles else ("DIR" if "DIR" in modos_disponibles else "REL")
        else:
            return self.registrar_error("007", op.get("texto", ""), linea, col)

        if modo not in modos_disponibles:
            return self.registrar_error("006", f"{mnemonico} no admite {modo}", linea, col)

        opcode = modos_disponibles[modo]
        bytes_opcode = len(opcode) // 2

        if modo == "IMM":
            bytes_op = 2 if mnemonico in MNEMONICOS_IMM_16BITS else 1
            if not op["es_simbolo"]:
                limite = 0xFFFF if bytes_op == 2 else 0xFF
                if op["valor"] < 0 or op["valor"] > limite or (bytes_op == 1 and op.get("long_hex", 0) > 2):
                    return self.registrar_error("007", op["texto"], linea, col)
        elif modo in ("DIR", "REL") or modo.startswith("IND,"):
            if not op.get("es_simbolo", False) and op.get("valor") is not None:
                if op["valor"] < 0 or op["valor"] > 0xFF or op.get("long_hex", 0) > 2:
                    return self.registrar_error("007", op["texto"], linea, col)
            bytes_op = 1
        elif modo == "EXT":
            if not op.get("es_simbolo", False) and op.get("valor") is not None:
                if op["valor"] < 0 or op["valor"] > 0xFFFF or op.get("long_hex", 0) > 4:
                    return self.registrar_error("007", op["texto"], linea, col)
            bytes_op = 2
        else:
            bytes_op = 0

        tamano_total = bytes_opcode + bytes_op
        if self.direccion_inicial is None:
            self.direccion_inicial = dir_actual
        self.contador_localidad += tamano_total

        return RegistroInstruccion(mnemonico, modo, operandos, opcode, linea, col, tamano_total, dir_actual)

    def ejecutar_segunda_pasada(self, registros_pasada1):
        """
        Segunda Pasada:
        Resuelve todas las referencias a constantes (#EQU), variables (EQU) y etiquetas,
        calcula desplazamientos relativos y valida los errores 001, 002, 003, 007 y 008.
        """
        registros_finales = []

        for reg in registros_pasada1:
            if not isinstance(reg, RegistroInstruccion):
                registros_finales.append(reg)
                continue

            mnemonico = reg.mnemonico
            modo = reg.modo
            linea, col = reg.linea, reg.columna
            dir_inst = reg.direccion
            dir_siguiente = dir_inst + reg.tamano

            bytes_opcode = [int(reg.opcode_hex[i:i + 2], 16) for i in range(0, len(reg.opcode_hex), 2)]
            bytes_operando = []
            error = None

            if modo == "INH":
                reg.bytes_opcode = bytes_opcode
                reg.bytes_operando = []
                registros_finales.append(reg)
                continue

            if mnemonico in MNEMONICOS_BITS_2OP:
                op_dir, op_masc = reg.operandos[0], reg.operandos[1]

                if op_dir.get("es_simbolo"):
                    sim = op_dir["simbolo"]
                    if sim not in self.simbolos_equ:
                        error = self.registrar_error("002", sim, linea, col)
                    else:
                        val_dir = self.simbolos_equ[sim]
                else:
                    val_dir = op_dir["valor"]

                if not error and (val_dir < 0 or val_dir > 0xFF or op_dir.get("long_hex", 0) > 2):
                    error = self.registrar_error("007", op_dir["texto"], linea, col)

                if not error:
                    if op_masc.get("es_simbolo"):
                        sim = op_masc["simbolo"]
                        if sim not in self.simbolos_equ:
                            cod = "001" if op_masc["tipo"] == "INMEDIATO" else "002"
                            error = self.registrar_error(cod, sim, linea, col)
                        else:
                            val_masc = self.simbolos_equ[sim]
                    else:
                        val_masc = op_masc["valor"]

                if not error:
                    if val_masc < 0 or val_masc > 0xFF or op_masc.get("long_hex", 0) > 2:
                        error = self.registrar_error("007", op_masc["texto"], linea, col)
                    else:
                        bytes_operando = [val_dir & 0xFF, val_masc & 0xFF]

            elif mnemonico in MNEMONICOS_BITS_3OP:
                op_dir, op_masc, op_dest = reg.operandos[0], reg.operandos[1], reg.operandos[2]

                if op_dir.get("es_simbolo"):
                    sim = op_dir["simbolo"]
                    if sim not in self.simbolos_equ:
                        error = self.registrar_error("002", sim, linea, col)
                    else:
                        val_dir = self.simbolos_equ[sim]
                else:
                    val_dir = op_dir["valor"]

                if not error and (val_dir < 0 or val_dir > 0xFF or op_dir.get("long_hex", 0) > 2):
                    error = self.registrar_error("007", op_dir["texto"], linea, col)

                if not error:
                    if op_masc.get("es_simbolo"):
                        sim = op_masc["simbolo"]
                        if sim not in self.simbolos_equ:
                            cod = "001" if op_masc["tipo"] == "INMEDIATO" else "002"
                            error = self.registrar_error(cod, sim, linea, col)
                        else:
                            val_masc = self.simbolos_equ[sim]
                    else:
                        val_masc = op_masc["valor"]

                if not error and (val_masc < 0 or val_masc > 0xFF or op_masc.get("long_hex", 0) > 2):
                    error = self.registrar_error("007", op_masc["texto"], linea, col)

                if not error:
                    if op_dest.get("es_simbolo"):
                        etiq = op_dest["simbolo"]
                        if etiq in self.etiquetas:
                            dir_destino = self.etiquetas[etiq]
                        elif etiq in self.simbolos_equ:
                            dir_destino = self.simbolos_equ[etiq]
                        else:
                            error = self.registrar_error("003", etiq, linea, col)
                    else:
                        dir_destino = op_dest["valor"]

                if not error:
                    salto = dir_destino - dir_siguiente
                    if salto < -128 or salto > 127:
                        error = self.registrar_error("008", op_dest["texto"], linea, col)
                    else:
                        bytes_operando = [val_dir & 0xFF, val_masc & 0xFF, salto & 0xFF]

            else:
                op = reg.operandos[0]

                if op.get("es_simbolo"):
                    sim = op["simbolo"]
                    if modo == "IMM":
                        if sim not in self.simbolos_equ:
                            error = self.registrar_error("001", sim, linea, col)
                        else:
                            val = self.simbolos_equ[sim]
                    elif modo == "REL" or mnemonico in ("JMP", "JSR"):
                        if sim in self.etiquetas:
                            val = self.etiquetas[sim]
                        elif sim in self.simbolos_equ:
                            val = self.simbolos_equ[sim]
                        else:
                            error = self.registrar_error("003", sim, linea, col)
                    else:
                        if sim in self.simbolos_equ:
                            val = self.simbolos_equ[sim]
                        elif sim in self.etiquetas:
                            val = self.etiquetas[sim]
                        else:
                            error = self.registrar_error("002", sim, linea, col)
                else:
                    val = op["valor"]

                if not error:
                    if modo == "IMM":
                        if mnemonico in MNEMONICOS_IMM_16BITS:
                            if val < 0 or val > 0xFFFF:
                                error = self.registrar_error("007", op["texto"], linea, col)
                            else:
                                bytes_operando = [(val >> 8) & 0xFF, val & 0xFF]
                        else:
                            if val < 0 or val > 0xFF:
                                error = self.registrar_error("007", op["texto"], linea, col)
                            else:
                                bytes_operando = [val & 0xFF]
                    elif modo == "DIR" or modo.startswith("IND,"):
                        if val < 0 or val > 0xFF:
                            error = self.registrar_error("007", op["texto"], linea, col)
                        else:
                            bytes_operando = [val & 0xFF]
                    elif modo == "EXT":
                        if val < 0 or val > 0xFFFF:
                            error = self.registrar_error("007", op["texto"], linea, col)
                        else:
                            bytes_operando = [(val >> 8) & 0xFF, val & 0xFF]
                    elif modo == "REL":
                        salto = val - dir_siguiente
                        if salto < -128 or salto > 127:
                            error = self.registrar_error("008", op["texto"], linea, col)
                        else:
                            bytes_operando = [salto & 0xFF]

            if error:
                error.direccion = dir_inst
                registros_finales.append(error)
            else:
                reg.bytes_opcode = bytes_opcode
                reg.bytes_operando = bytes_operando
                registros_finales.append(reg)

        return registros_finales

    def analizar_renglon(self):
        """Analiza un renglón de código fuente durante la Primera Pasada."""
        nodos = []
        self.omitir_lineas_vacias()
        if not self.actual or self.actual.categoria == CategoriaLexica.FIN_ARCHIVO:
            return nodos

        elem = self.actual
        sig = self.mirar_adelante(1)

        # Declaración SIMBOLO EQU VALOR
        if (
            elem.categoria in (CategoriaLexica.IDENTIFICADOR, CategoriaLexica.ETIQUETA)
            and sig is not None
            and sig.categoria == CategoriaLexica.DIRECTIVA
            and sig.texto == "EQU"
        ):
            nombre = elem.texto
            lin, col = elem.linea, elem.columna
            self.avanzar()
            nodos.append(self.procesar_equ(nombre, lin, col))
            return nodos

        # Etiqueta con ':' explícito
        if elem.categoria == CategoriaLexica.ETIQUETA:
            nombre = elem.texto
            self.etiquetas[nombre] = self.contador_localidad
            nodos.append(RegistroEtiqueta(nombre, elem.linea, elem.columna, self.contador_localidad))
            self.avanzar()
            if not self.actual or self.actual.categoria in (
                CategoriaLexica.FIN_LINEA, CategoriaLexica.COMENTARIO, CategoriaLexica.FIN_ARCHIVO
            ):
                self.ir_a_fin_de_linea()
                return nodos
            elem = self.actual

        # Identificador en la columna 1 (Etiqueta en el margen izquierdo o Error 009)
        elif elem.categoria == CategoriaLexica.IDENTIFICADOR and elem.columna == 1:
            if elem.texto in self.catalogo_instrucciones:
                nodos.append(self.procesar_instruccion())
                return nodos
            nombre = elem.texto
            self.etiquetas[nombre] = self.contador_localidad
            nodos.append(RegistroEtiqueta(nombre, elem.linea, elem.columna, self.contador_localidad))
            self.avanzar()
            if not self.actual or self.actual.categoria in (
                CategoriaLexica.FIN_LINEA, CategoriaLexica.COMENTARIO, CategoriaLexica.FIN_ARCHIVO
            ):
                self.ir_a_fin_de_linea()
                return nodos
            elem = self.actual

        # Directiva (ORG, EQU, FCB, END)
        if elem.categoria == CategoriaLexica.DIRECTIVA:
            if elem.columna == 1:
                err = self.registrar_error("009", elem.texto, elem.linea, elem.columna)
                self.ir_a_fin_de_linea()
                nodos.append(err)
                return nodos
            nodos.append(self.procesar_directiva())
            return nodos

        # Instrucción del MC68HC11
        if elem.categoria in (CategoriaLexica.IDENTIFICADOR, CategoriaLexica.REGISTRO_IND):
            nodos.append(self.procesar_instruccion())
            return nodos

        err = self.registrar_error("004", elem.texto, elem.linea, elem.columna)
        self.ir_a_fin_de_linea()
        nodos.append(err)
        return nodos

    def compilar(self):
        """Ejecuta la Primera y Segunda Pasada del ensamblador."""
        pasada1 = []
        ultima_linea = 1

        while self.actual and self.actual.categoria != CategoriaLexica.FIN_ARCHIVO:
            ultima_linea = self.actual.linea
            pasada1.extend(self.analizar_renglon())
            if self.tiene_end:
                break

        # Error 010: NO SE ENCUENTRA END
        if not self.tiene_end:
            linea_fin = self.actual.linea if self.actual else ultima_linea
            pasada1.append(self.registrar_error("010", "", linea_fin, 1))

        resultado = self.ejecutar_segunda_pasada(pasada1)
        self.errores.sort(key=lambda e: (e.linea, e.columna))
        return resultado
