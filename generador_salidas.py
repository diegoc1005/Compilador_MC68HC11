import os
import re
import html
from collections import defaultdict
from ensamblador_hc11 import RegistroInstruccion, RegistroDirectiva, RegistroError


class GeneradorSalidas:
    """
    Generador de archivos de salida del compilador MC68HC11:
    - Archivo *.LST con el formato propuesto (Requisito VII) y detección de errores (Requisito VIII).
    - Archivo *.S19 con el formato propuesto <DIRECCION> XX0 ... XXF (Requisito IX).
    - Puntos opcionales (Requisito X):
      * Diferencia de color entre códigos de instrucción (rojo) y operandos (azul) en el listado.
      * Formato oficial S19 de Motorola (S1... / S9030000FC) con diferencia de color.
    """

    def __init__(self, registros_ast, lineas_fuente, errores, dir_inicial=0x8000):
        self.registros = registros_ast
        self.lineas_fuente = lineas_fuente
        self.errores = errores or []
        self.dir_inicial = dir_inicial if dir_inicial is not None else 0x8000
        self.segmentos_memoria = []
        self.total_bytes = 0
        self.patron_ansi = re.compile(r"\033\[[0-9;]*m")
        self._construir_mapa_memoria()

    def _longitud_visible(self, cadena):
        return len(self.patron_ansi.sub("", cadena))

    def _alinear(self, cadena, ancho):
        return cadena + " " * max(0, ancho - self._longitud_visible(cadena))

    def _construir_mapa_memoria(self):
        """Agrupa los bytes generados en segmentos contiguos etiquetando OPCODE y OPERANDO."""
        self.segmentos_memoria = []
        self.total_bytes = 0
        dir_actual = self.dir_inicial
        seg_actual = None

        def asegurar_segmento(direccion):
            nonlocal seg_actual
            if seg_actual is None or (seg_actual["inicio"] + len(seg_actual["bytes"]) != direccion):
                seg_actual = {"inicio": direccion, "bytes": []}
                self.segmentos_memoria.append(seg_actual)

        for reg in self.registros:
            if isinstance(reg, RegistroDirectiva):
                if reg.directiva == "ORG" and reg.direccion is not None:
                    dir_actual = reg.direccion
                    seg_actual = None
                elif reg.directiva == "FCB" and reg.bytes_datos:
                    dir_fcb = reg.direccion if reg.direccion is not None else dir_actual
                    asegurar_segmento(dir_fcb)
                    for b in reg.bytes_datos:
                        seg_actual["bytes"].append({"valor": b & 0xFF, "rol": "OPERANDO"})
                        self.total_bytes += 1
                    dir_actual = dir_fcb + len(reg.bytes_datos)

            elif isinstance(reg, RegistroInstruccion):
                dir_inst = reg.direccion if reg.direccion is not None else dir_actual
                asegurar_segmento(dir_inst)
                for b in reg.bytes_opcode:
                    seg_actual["bytes"].append({"valor": b & 0xFF, "rol": "OPCODE"})
                    self.total_bytes += 1
                for b in reg.bytes_operando:
                    seg_actual["bytes"].append({"valor": b & 0xFF, "rol": "OPERANDO"})
                    self.total_bytes += 1
                dir_actual = dir_inst + len(reg.bytes_opcode) + len(reg.bytes_operando)

    def guardar_s19_propuesto(self, ruta_s19):
        """
        Genera el archivo *.S19 con el formato propuesto en el Requisito IX:
        <8000> 02 56 33 76 4B CC 26 38 59 AA 26 09 12 49 5D FF
        """
        renglones = []
        for seg in self.segmentos_memoria:
            inicio = seg["inicio"]
            lista = seg["bytes"]
            for i in range(0, len(lista), 16):
                bloque = lista[i:i + 16]
                dir_renglon = inicio + i
                hex_str = " ".join(f"{item['valor']:02X}" for item in bloque)
                renglones.append(f"<{dir_renglon:04X}> {hex_str}")

        with open(ruta_s19, "w", encoding="utf-8") as f:
            f.write("\n".join(renglones) + ("\n" if renglones else ""))

    def construir_registros_motorola(self, bytes_por_linea=32):
        """
        Construye las líneas del formato oficial S19 de Motorola (S1... / S9030000FC)
        en texto plano (para THRSim11), con colores ANSI (para terminal) y en HTML.
        """
        registros_s19 = []
        for seg in self.segmentos_memoria:
            inicio = seg["inicio"]
            lista = seg["bytes"]
            for i in range(0, len(lista), bytes_por_linea):
                bloque = lista[i:i + bytes_por_linea]
                direccion = inicio + i
                longitud = len(bloque) + 3
                dir_alta = (direccion >> 8) & 0xFF
                dir_baja = direccion & 0xFF

                suma = longitud + dir_alta + dir_baja + sum(b["valor"] for b in bloque)
                checksum = (~suma) & 0xFF

                datos_plano = "".join(f"{b['valor']:02X}" for b in bloque)
                datos_ansi = "".join(
                    f"\033[31m{b['valor']:02X}\033[0m" if b["rol"] == "OPCODE"
                    else f"\033[34m{b['valor']:02X}\033[0m"
                    for b in bloque
                )
                datos_html = "".join(
                    f'<span class="op">{b["valor"]:02X}</span>' if b["rol"] == "OPCODE"
                    else f'<span class="arg">{b["valor"]:02X}</span>'
                    for b in bloque
                )

                cabecera = f"S1{longitud:02X}{direccion:04X}"
                sufijo = f"{checksum:02X}"
                registros_s19.append({
                    "plano": f"{cabecera}{datos_plano}{sufijo}",
                    "ansi": f"{cabecera}{datos_ansi}{sufijo}",
                    "html": f"{cabecera}{datos_html}{sufijo}",
                })

        registros_s19.append({
            "plano": "S9030000FC",
            "ansi": "S9030000FC",
            "html": "S9030000FC",
        })
        return registros_s19

    def guardar_s19_motorola(self, ruta_motorola, mostrar_terminal=True):
        """Guarda el archivo .S19 oficial de Motorola y lo muestra con colores en terminal."""
        registros = self.construir_registros_motorola(bytes_por_linea=32)
        with open(ruta_motorola, "w", encoding="utf-8") as f:
            for r in registros:
                f.write(r["plano"] + "\n")

        if mostrar_terminal:
            print("\n=== ARCHIVO .S19 FORMATO OFICIAL DE MOTOROLA (CON COLORES) ===")
            print("El color \033[31mrojo\033[0m indica un código de instrucción. El color \033[34mazul\033[0m indica operandos.")
            for r in registros:
                print(r["ansi"])

        return registros

    def guardar_lst(self, ruta_lst, mostrar_terminal=True):
        """
        Genera el archivo *.LST con el formato propuesto en el Requisito VII,
        incluyendo los errores detectados (Requisito VIII) y mostrando en terminal
        la diferencia de colores entre opcodes (rojo) y operandos (azul).
        """
        por_linea = defaultdict(list)
        for reg in self.registros:
            if hasattr(reg, "linea"):
                por_linea[reg.linea].append(reg)

        ANCHO_NUM = 6
        ANCHO_OBJ = 22
        lineas_plano = []
        lineas_html = []

        if mostrar_terminal:
            print("\n=== LISTADO DE COMPILACIÓN (.LST CON COLORES) ===")
            print("El color \033[31mrojo\033[0m indica código de instrucción. El color \033[34mazul\033[0m indica operandos.\n")

        for idx, texto_original in enumerate(self.lineas_fuente, 1):
            fuente = texto_original.rstrip("\r\n")
            nodos = por_linea.get(idx, [])

            direccion = None
            bytes_op = []
            bytes_arg = []
            errores_renglon = []

            for n in nodos:
                if isinstance(n, RegistroError):
                    errores_renglon.append(n)
                    if direccion is None and n.direccion is not None:
                        direccion = n.direccion
                elif isinstance(n, RegistroInstruccion):
                    if direccion is None:
                        direccion = n.direccion
                    bytes_op.extend(n.bytes_opcode)
                    bytes_arg.extend(n.bytes_operando)
                elif isinstance(n, RegistroDirectiva) and n.directiva == "FCB":
                    if direccion is None:
                        direccion = n.direccion
                    bytes_arg.extend(n.bytes_datos)

            todos_bytes = bytes_op + bytes_arg

            if todos_bytes and direccion is not None:
                hex_plano = "".join(f"{b:02X}" for b in todos_bytes)
                obj_plano = f"{direccion:04X} ({hex_plano})"

                op_hex = "".join(f"{b:02X}" for b in bytes_op)
                arg_hex = "".join(f"{b:02X}" for b in bytes_arg)

                ansi_op = f"\033[31m{op_hex}\033[0m" if op_hex else ""
                ansi_arg = f"\033[34m{arg_hex}\033[0m" if arg_hex else ""
                obj_ansi = f"{direccion:04X} ({ansi_op}{ansi_arg})"

                html_op = f'<span class="op">{op_hex}</span>' if op_hex else ""
                html_arg = f'<span class="arg">{arg_hex}</span>' if arg_hex else ""
                obj_html = f"{direccion:04X} ({html_op}{html_arg})"
            else:
                obj_plano = "Vacio"
                obj_ansi = "Vacio"
                obj_html = "Vacio"

            msg_plano = ""
            msg_ansi = ""
            msg_html = ""
            if errores_renglon:
                texto_err = " | ".join(f"[ERROR {e.mensaje}]" for e in errores_renglon)
                msg_plano = f"   {texto_err}"
                msg_ansi = f"   \033[31;1m{texto_err}\033[0m"
                msg_html = f'   <span class="err">{html.escape(texto_err)}</span>'

            col_num = self._alinear(f"{idx:3d}:", ANCHO_NUM)
            renglon_plano = f"{col_num} {self._alinear(obj_plano, ANCHO_OBJ)}: {fuente}{msg_plano}"
            renglon_ansi = f"{col_num} {self._alinear(obj_ansi, ANCHO_OBJ)}: {fuente}{msg_ansi}"

            relleno_html = " " * max(0, ANCHO_OBJ - len(obj_plano))
            renglon_html = (
                f"{html.escape(col_num)} {obj_html}{relleno_html}: "
                f"{html.escape(fuente)}{msg_html}"
            )

            lineas_plano.append(renglon_plano)
            lineas_html.append(renglon_html)

            if mostrar_terminal:
                print(renglon_ansi)

        if self.errores:
            lineas_plano.append("")
            lineas_plano.append("---------------------------------------------------------------------------")
            lineas_plano.append(f"ERRORES DETECTADOS ({len(self.errores)}):")
            for e in self.errores:
                lineas_plano.append(f"  Línea {e.linea:3d}: {e.mensaje}")

        with open(ruta_lst, "w", encoding="utf-8") as f:
            f.write("\n".join(lineas_plano) + "\n")

        return lineas_html

    def guardar_archivo_colores_html(self, ruta_html, lineas_lst_html, registros_s19):
        """
        Genera el archivo con el listado (.LST) y el código objeto oficial de Motorola (.S19)
        mostrando la diferencia de color entre códigos de instrucción (rojo) y operandos (azul),
        tal como se solicita en las Diapositivas 12 y 13 (Puntos Opcionales).
        """
        bloque_lst = "\n".join(lineas_lst_html)
        bloque_s19 = "\n".join(r["html"] for r in registros_s19)

        contenido = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Listado y Código Objeto con Diferencia de Color - MC68HC11</title>
<style>
  body {{ font-family: "Times New Roman", serif; background: #fff; color: #000; margin: 24px 36px; }}
  h3 {{ font-family: Arial, sans-serif; color: #0b5394; margin-top: 24px; }}
  pre {{ font-family: "Consolas", "Courier New", monospace; font-size: 14px; line-height: 1.5; border: 1px solid #ccc; padding: 14px; }}
  .op {{ color: #d60000; font-weight: bold; }}
  .arg {{ color: #0033cc; font-weight: bold; }}
  .err {{ color: #b30000; background: #ffe6e6; font-weight: bold; padding: 1px 4px; }}
</style>
</head>
<body>
  <h3>Listado (.LST) con diferencia de color entre códigos de instrucción y operandos</h3>
  <p><b>El color <span class="op">rojo</span> indica un código de instrucción. El color <span class="arg">azul</span> indica operandos.</b></p>
  <pre>{bloque_lst}</pre>

  <h3>Código objeto (.S19) con el formato oficial de Motorola y diferencia de color</h3>
  <p><b>El color <span class="op">rojo</span> indica un código de instrucción. Los demás colores (<span class="arg">azul</span>) indican operandos.</b></p>
  <pre>{bloque_s19}</pre>
</body>
</html>
"""
        with open(ruta_html, "w", encoding="utf-8") as f:
            f.write(contenido)
