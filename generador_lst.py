import re
import html
from collections import defaultdict
from analizador_sintactico import NodoInstruccion, NodoDirectiva, NodoError


class GeneradorLST:
    """
    Generador del archivo de listado (*.LST):
    - Formato propuesto: Número de línea : Dirección (Código Objeto) : Código Fuente
    - Reporta errores (001-010) en la línea exacta donde se encuentran.
    - Muestra diferencia de color entre códigos de instrucción (rojo) y operandos (azul).
    """

    def __init__(self, ast, lineas_fuente, errores):
        self.ast = ast
        self.lineas_fuente = lineas_fuente
        self.errores = errores or []
        self.patron_ansi = re.compile(r"\033\[[0-9;]*m")

    def _alinear(self, texto, ancho):
        visible = len(self.patron_ansi.sub("", texto))
        return texto + " " * max(0, ancho - visible)

    def guardar_lst(self, ruta_lst, mostrar_terminal=True):
        por_linea = defaultdict(list)
        for nodo in self.ast:
            if hasattr(nodo, "linea"):
                por_linea[nodo.linea].append(nodo)

        ANCHO_LIN, ANCHO_OBJ = 6, 22
        lineas_plano, lineas_html = [], []

        if mostrar_terminal:
            print("\n=== LISTADO DE COMPILACIÓN (.LST CON COLORES) ===")
            print("El color \033[31mrojo\033[0m indica código de instrucción. El color \033[34mazul\033[0m indica operandos.\n")

        for num_lin, texto_orig in enumerate(self.lineas_fuente, 1):
            fuente = texto_orig.rstrip("\r\n")
            nodos = por_linea.get(num_lin, [])
            direccion, bytes_op, bytes_arg, errs = None, [], [], []

            for n in nodos:
                if isinstance(n, NodoError):
                    errs.append(n)
                elif isinstance(n, NodoInstruccion):
                    direccion = n.direccion if direccion is None else direccion
                    bytes_op.extend(n.bytes_opcode)
                    bytes_arg.extend(n.bytes_operando)
                elif isinstance(n, NodoDirectiva) and n.directiva == "FCB":
                    direccion = n.direccion if direccion is None else direccion
                    bytes_arg.extend(n.bytes_datos)

            todos = bytes_op + bytes_arg
            if todos and direccion is not None:
                op_h = "".join(f"{b:02X}" for b in bytes_op)
                arg_h = "".join(f"{b:02X}" for b in bytes_arg)
                obj_plano = f"{direccion:04X} ({op_h}{arg_h})"
                obj_ansi = (
                    f"{direccion:04X} ("
                    + (f"\033[31m{op_h}\033[0m" if op_h else "")
                    + (f"\033[34m{arg_h}\033[0m" if arg_h else "")
                    + ")"
                )
                obj_html = (
                    f"{direccion:04X} ("
                    + (f'<span class="op">{op_h}</span>' if op_h else "")
                    + (f'<span class="arg">{arg_h}</span>' if arg_h else "")
                    + ")"
                )
            else:
                obj_plano = obj_ansi = obj_html = "Vacio"

            msg_p = msg_a = msg_h = ""
            if errs:
                txt_e = " | ".join(f"[ERROR {e.mensaje}]" for e in errs)
                msg_p = f"   {txt_e}"
                msg_a = f"   \033[31;1m{txt_e}\033[0m"
                msg_h = f'   <span class="err">{html.escape(txt_e)}</span>'

            pref = self._alinear(f"{num_lin:3d}:", ANCHO_LIN)
            renglon_p = f"{pref} {self._alinear(obj_plano, ANCHO_OBJ)}: {fuente}{msg_p}"
            renglon_a = f"{pref} {self._alinear(obj_ansi, ANCHO_OBJ)}: {fuente}{msg_a}"
            pad_h = " " * max(0, ANCHO_OBJ - len(obj_plano))
            renglon_h = f"{html.escape(pref)} {obj_html}{pad_h}: {html.escape(fuente)}{msg_h}"

            lineas_plano.append(renglon_p)
            lineas_html.append(renglon_h)
            if mostrar_terminal:
                print(renglon_a)

        if self.errores:
            lineas_plano.append("\n---------------------------------------------------------------------------")
            lineas_plano.append(f"ERRORES DETECTADOS ({len(self.errores)}):")
            for e in self.errores:
                lineas_plano.append(f"  Línea {e.linea:3d}: {e.mensaje}")

        with open(ruta_lst, "w", encoding="cp1252", newline="\r\n", errors="replace") as f:
            f.write("\n".join(lineas_plano) + "\n")
        return lineas_html

    def guardar_archivo_colores(self, ruta_html, lineas_lst_html, registros_s19):
        """Guarda un documento HTML visual con los colores requeridos en los puntos opcionales."""
        bloque_lst = "\n".join(lineas_lst_html)
        bloque_s19 = "\n".join(r["html"] for r in registros_s19)
        doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Listado y Código Objeto con Diferencia de Color - MC68HC11</title>
<style>
  body {{ font-family: "Times New Roman", serif; background: #fff; color: #000; margin: 24px 36px; }}
  h3 {{ font-family: Arial, sans-serif; color: #0b5394; margin-top: 24px; }}
  pre {{ font-family: "Consolas", monospace; font-size: 14px; line-height: 1.5; border: 1px solid #ccc; padding: 14px; }}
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
            f.write(doc)
