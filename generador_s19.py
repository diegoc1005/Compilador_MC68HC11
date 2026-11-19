from analizador_sintactico import (
    NodoInstruccion, NodoDirectiva, NodoError,
    MNEMONICOS_IMM16, MNEMONICOS_BITS
)


class GeneradorS19:
    """
    Segunda pasada y generador de archivos .S19:
    - Resuelve constantes (#EQU), variables (EQU), etiquetas y saltos relativos.
    - Detecta errores semánticos y de rango (001, 002, 003, 007, 008).
    - Genera el archivo .S19 en el formato propuesto (<DIRECCION> XX0 ... XXF)
      y en el formato oficial de Motorola (S1... / S9030000FC) con colores.
    """

    def __init__(self, ast, etiquetas, simbolos_equ, errores, dir_inicial=0x8000):
        self.ast = ast
        self.etiquetas = etiquetas
        self.simbolos = simbolos_equ
        self.errores = errores
        self.dir_inicial = dir_inicial if dir_inicial is not None else 0x8000
        self.segmentos = []
        self.total_bytes = 0

    def _error(self, codigo, detalle, nodo):
        err = NodoError(codigo, detalle, nodo.linea, nodo.columna, nodo.direccion)
        self.errores.append(err)
        return err

    def _resolver_valor(self, op, rol_esperado, nodo):
        """Resuelve un operando numérico o simbólico verificando errores 001, 002 y 003."""
        if not op.get("es_simbolo"):
            return op["valor"], None
        sim = op["simbolo"]
        if rol_esperado == "CONSTANTE":
            return (self.simbolos[sim], None) if sim in self.simbolos else (None, self._error("001", sim, nodo))
        if rol_esperado == "ETIQUETA":
            if sim in self.etiquetas:
                return self.etiquetas[sim], None
            if sim in self.simbolos:
                return self.simbolos[sim], None
            return None, self._error("003", sim, nodo)
        # VARIABLE
        if sim in self.simbolos:
            return self.simbolos[sim], None
        if sim in self.etiquetas:
            return self.etiquetas[sim], None
        return None, self._error("002", sim, nodo)

    def _validar_byte(self, val, op, nodo):
        if val is None or not (0 <= val <= 0xFF) or op.get("long_hex", 0) > 2:
            return self._error("007", op.get("texto", ""), nodo)
        return None

    def traducir_ast(self):
        """Ejecuta la Segunda Pasada rellenando los bytes de cada instrucción y directiva."""
        ast_resuelto = []
        seg_actual = None

        def agregar_bytes(direccion, lista_bytes, rol):
            nonlocal seg_actual
            if seg_actual is None or (seg_actual["inicio"] + len(seg_actual["bytes"]) != direccion):
                seg_actual = {"inicio": direccion, "bytes": []}
                self.segmentos.append(seg_actual)
            for b in lista_bytes:
                seg_actual["bytes"].append({"valor": b & 0xFF, "rol": rol})
                self.total_bytes += 1

        for nodo in self.ast:
            if isinstance(nodo, NodoDirectiva):
                if nodo.directiva == "ORG":
                    seg_actual = None
                elif nodo.directiva == "FCB":
                    datos, err = [], None
                    for op in nodo.operandos:
                        val, err = self._resolver_valor(op, "CONSTANTE", nodo)
                        if not err:
                            err = self._validar_byte(val, op, nodo)
                        if err:
                            break
                        datos.append(val & 0xFF)
                    if err:
                        ast_resuelto.append(err)
                        continue
                    nodo.bytes_datos = datos
                    agregar_bytes(nodo.direccion, datos, "OPERANDO")
                ast_resuelto.append(nodo)
                continue

            if not isinstance(nodo, NodoInstruccion):
                ast_resuelto.append(nodo)
                continue

            mnem, modo = nodo.mnemonico, nodo.modo
            dir_sig = nodo.direccion + nodo.tamano
            bytes_op = [int(nodo.opcode_hex[i:i + 2], 16) for i in range(0, len(nodo.opcode_hex), 2)]
            bytes_arg, err = [], None

            if modo != "INH":
                if mnem in MNEMONICOS_BITS:
                    v_dir, err = self._resolver_valor(nodo.operandos[0], "VARIABLE", nodo)
                    if not err:
                        err = self._validar_byte(v_dir, nodo.operandos[0], nodo)
                    if not err:
                        rol_m = "CONSTANTE" if nodo.operandos[1]["tipo"] == "INMEDIATO" else "VARIABLE"
                        v_masc, err = self._resolver_valor(nodo.operandos[1], rol_m, nodo)
                    if not err:
                        err = self._validar_byte(v_masc, nodo.operandos[1], nodo)
                    if not err:
                        bytes_arg = [v_dir & 0xFF, v_masc & 0xFF]
                        if MNEMONICOS_BITS[mnem] == 3:
                            v_dest, err = self._resolver_valor(nodo.operandos[2], "ETIQUETA", nodo)
                            if not err:
                                salto = v_dest - dir_sig
                                if not (-128 <= salto <= 127):
                                    err = self._error("008", nodo.operandos[2]["texto"], nodo)
                                else:
                                    bytes_arg.append(salto & 0xFF)
                else:
                    op = nodo.operandos[0]
                    rol = "CONSTANTE" if modo == "IMM" else ("ETIQUETA" if (modo == "REL" or mnem in ("JMP", "JSR")) else "VARIABLE")
                    val, err = self._resolver_valor(op, rol, nodo)
                    if not err:
                        if modo == "REL":
                            salto = val - dir_sig
                            if not (-128 <= salto <= 127):
                                err = self._error("008", op["texto"], nodo)
                            else:
                                bytes_arg = [salto & 0xFF]
                        elif modo == "EXT" or (modo == "IMM" and mnem in MNEMONICOS_IMM16):
                            if not (0 <= val <= 0xFFFF) or op.get("long_hex", 0) > 4:
                                err = self._error("007", op["texto"], nodo)
                            else:
                                bytes_arg = [(val >> 8) & 0xFF, val & 0xFF]
                        else:
                            err = self._validar_byte(val, op, nodo)
                            if not err:
                                bytes_arg = [val & 0xFF]

            if err:
                ast_resuelto.append(err)
            else:
                nodo.bytes_opcode = bytes_op
                nodo.bytes_operando = bytes_arg
                agregar_bytes(nodo.direccion, bytes_op, "OPCODE")
                agregar_bytes(nodo.direccion + len(bytes_op), bytes_arg, "OPERANDO")
                ast_resuelto.append(nodo)

        self.errores.sort(key=lambda e: (e.linea, e.columna))
        self.ast = ast_resuelto
        return ast_resuelto

    def guardar_s19_propuesto(self, ruta_s19):
        """Guarda el archivo *.S19 en el formato propuesto: <8000> XX0 ... XXF."""
        lineas = []
        for seg in self.segmentos:
            inicio, datos = seg["inicio"], seg["bytes"]
            for i in range(0, len(datos), 16):
                bloque = datos[i:i + 16]
                hex_str = " ".join(f"{b['valor']:02X}" for b in bloque)
                lineas.append(f"<{inicio + i:04X}> {hex_str}")
        with open(ruta_s19, "w", encoding="cp1252", newline="\r\n") as f:
            f.write("\n".join(lineas) + ("\n" if lineas else ""))

    def guardar_s19_motorola(self, ruta_motorola, mostrar_terminal=True):
        """Guarda el archivo .S19 oficial de Motorola (S1.../S9) e imprime colores en terminal."""
        registros = []
        for seg in self.segmentos:
            inicio, datos = seg["inicio"], seg["bytes"]
            for i in range(0, len(datos), 32):
                bloque = datos[i:i + 32]
                dir_lin = inicio + i
                long_s1 = len(bloque) + 3
                suma = long_s1 + ((dir_lin >> 8) & 0xFF) + (dir_lin & 0xFF) + sum(b["valor"] for b in bloque)
                chk = (~suma) & 0xFF
                cab, suf = f"S1{long_s1:02X}{dir_lin:04X}", f"{chk:02X}"

                plano = "".join(f"{b['valor']:02X}" for b in bloque)
                ansi = "".join(f"\033[31m{b['valor']:02X}\033[0m" if b["rol"] == "OPCODE" else f"\033[34m{b['valor']:02X}\033[0m" for b in bloque)
                html_d = "".join(f'<span class="op">{b["valor"]:02X}</span>' if b["rol"] == "OPCODE" else f'<span class="arg">{b["valor"]:02X}</span>' for b in bloque)
                registros.append({"plano": f"{cab}{plano}{suf}", "ansi": f"{cab}{ansi}{suf}", "html": f"{cab}{html_d}{suf}"})

        registros.append({"plano": "S9030000FC", "ansi": "S9030000FC", "html": "S9030000FC"})
        with open(ruta_motorola, "w", encoding="cp1252", newline="\r\n") as f:
            for r in registros:
                f.write(r["plano"] + "\n")

        if mostrar_terminal:
            print("\n=== ARCHIVO .S19 FORMATO OFICIAL DE MOTOROLA (CON COLORES) ===")
            print("El color \033[31mrojo\033[0m indica un código de instrucción. El color \033[34mazul\033[0m indica operandos.")
            for r in registros:
                print(r["ansi"])
        return registros
