import os
import re
import html
from collections import defaultdict
from parser import InstructionNode, DirectiveNode, ErrorNode


class LSTGenerator:
    """
    Generador del archivo de listado (.LST) para el ensamblador MC68HC11.
    - Cumple con el formato propuesto: Número de línea : Dirección (Código Objeto) : Código Fuente
    - Muestra 'Vacio' en líneas que no generan código objeto (comentarios, ORG, EQU, etiquetas, END).
    - Incluye los mensajes oficiales de error (001 al 010) indicando la línea exacta donde ocurren.
    - Imprime en terminal y exporta vista HTML con diferencia de color entre códigos de
      instrucción (rojo) y operandos (azul) para los puntos extra.
    """

    def __init__(self, ast, machine_code, source_lines, labels=None, start_address=0x8000, errors=None, codegen=None):
        self.ast = ast
        self.machine_code = machine_code
        self.source_lines = source_lines
        self.labels = labels or {}
        self.start_address = start_address
        self.errors = errors or []
        self.codegen = codegen
        self.ansi_regex = re.compile(r"\033\[[0-9;]*m")
        self.html_lst_lines = []

    def visible_len(self, text):
        """Calcula la longitud visible de una cadena ignorando secuencias de color ANSI."""
        return len(self.ansi_regex.sub("", text))

    def pad_to(self, text, width):
        """Rellena con espacios a la derecha hasta alcanzar el ancho visible indicado."""
        return text + " " * max(0, width - self.visible_len(text))

    def generate_lst_content(self, mostrar_terminal=True):
        """
        Construye el contenido del archivo .LST línea por línea y, si mostrar_terminal=True,
        imprime en consola la versión con colores (Rojo = Opcode, Azul = Operando).
        """
        nodes_by_line = defaultdict(list)
        for node in self.ast:
            if hasattr(node, "line"):
                nodes_by_line[node.line].append(node)

        COL_LINE = 6
        COL_MEM = 22
        lst_lines = []
        self.html_lst_lines = []

        if mostrar_terminal:
            print("\n--- LISTADO DE COMPILACIÓN (.LST CON COLORES) ---")
            print("Leyenda: \033[31mROJO = Código de instrucción (Opcode)\033[0m | \033[34mAZUL = Operandos\033[0m\n")

        for line_num, raw_line in enumerate(self.source_lines, 1):
            src_text = raw_line.rstrip("\r\n")
            line_nodes = nodes_by_line.get(line_num, [])

            line_addr = None
            opcode_bytes = []
            operand_bytes = []
            line_errors = []

            for node in line_nodes:
                if isinstance(node, ErrorNode):
                    line_errors.append(node)
                    if line_addr is None and node.address is not None:
                        line_addr = node.address
                elif isinstance(node, InstructionNode):
                    if line_addr is None:
                        line_addr = node.address
                    opcode_bytes.extend(node.opcode_bytes)
                    operand_bytes.extend(node.operand_bytes)
                elif isinstance(node, DirectiveNode) and node.directive == "FCB":
                    if line_addr is None:
                        line_addr = node.address
                    operand_bytes.extend(node.data_bytes)

            all_bytes = opcode_bytes + operand_bytes

            # Construir columna de memoria/código objeto (Texto plano, Terminal ANSI y HTML)
            if all_bytes and line_addr is not None:
                plain_hex = " ".join(f"{b:02X}" for b in all_bytes)
                mem_plain = f"{line_addr:04X} ({plain_hex})"

                op_str = " ".join(f"{b:02X}" for b in opcode_bytes)
                arg_str = " ".join(f"{b:02X}" for b in operand_bytes)

                ansi_parts = []
                html_parts = []
                if op_str:
                    ansi_parts.append(f"\033[31m{op_str}\033[0m")
                    html_parts.append(f'<span class="op">{op_str}</span>')
                if arg_str:
                    ansi_parts.append(f"\033[34m{arg_str}\033[0m")
                    html_parts.append(f'<span class="arg">{arg_str}</span>')

                mem_ansi = f"{line_addr:04X} ({' '.join(ansi_parts)})"
                mem_html = f'{line_addr:04X} ({" ".join(html_parts)})'
            elif line_errors:
                err_addr = f"{line_addr:04X} " if line_addr is not None else ""
                mem_plain = f"{err_addr}ERROR"
                mem_ansi = f"\033[33m{err_addr}ERROR\033[0m"
                mem_html = f'<span class="err">{err_addr}ERROR</span>'
            else:
                mem_plain = "Vacio"
                mem_ansi = "Vacio"
                mem_html = "Vacio"

            # Mensaje de error en línea si existe
            err_suffix_plain = ""
            err_suffix_ansi = ""
            err_suffix_html = ""
            if line_errors:
                msgs = " | ".join(f"<< ERROR {e.error_message} >>" for e in line_errors)
                err_suffix_plain = f"   {msgs}"
                err_suffix_ansi = f"   \033[31;1m{msgs}\033[0m"
                err_suffix_html = f'   <span class="err">{html.escape(msgs)}</span>'

            line_prefix = self.pad_to(f"{line_num:3d} :", COL_LINE)
            plain_row = f"{line_prefix} {self.pad_to(mem_plain, COL_MEM)}: {src_text}{err_suffix_plain}"
            ansi_row = f"{line_prefix} {self.pad_to(mem_ansi, COL_MEM)}: {src_text}{err_suffix_ansi}"

            # Para HTML, calcular relleno respecto al texto plano de memoria
            mem_pad = " " * max(0, COL_MEM - len(mem_plain))
            html_row = (
                f"{html.escape(line_prefix)} {mem_html}{mem_pad}: "
                f"{html.escape(src_text)}{err_suffix_html}"
            )

            lst_lines.append(plain_row)
            self.html_lst_lines.append(html_row)

            if mostrar_terminal:
                print(ansi_row)

        # Si hubo un error 010 (NO SE ENCUENTRA END) asociado a una línea más allá de source_lines
        extra_errors = [e for e in self.errors if e.line > len(self.source_lines)]
        for e in extra_errors:
            msg = f"Línea {e.line:3d} : << ERROR {e.error_message} >>"
            lst_lines.append(msg)
            self.html_lst_lines.append(f'<span class="err">{html.escape(msg)}</span>')
            if mostrar_terminal:
                print(f"\033[31;1m{msg}\033[0m")

        # Agregar sección de resumen de errores y tabla de símbolos al final del archivo .LST
        if self.errors:
            lst_lines.append("")
            lst_lines.append("=" * 75)
            lst_lines.append(f"REPORTE DE ERRORES DETECTADOS ({len(self.errors)} error(es)):")
            lst_lines.append("=" * 75)
            for e in self.errors:
                lst_lines.append(f"  Línea {e.line:3d} -> {e.error_message}")
        else:
            lst_lines.append("")
            lst_lines.append("=" * 75)
            lst_lines.append("COMPILACIÓN SIN ERRORES (0 errores detectados)")
            lst_lines.append("=" * 75)

        return lst_lines

    def save_color_html(self, html_filename, title="Resultados de Compilación MC68HC11"):
        """
        Genera un archivo HTML con fondo blanco mostrando:
        1. El listado .LST con opcodes en rojo y operandos en azul (Diapositiva 12).
        2. El archivo .S19 oficial de Motorola con opcodes en rojo y operandos en azul (Diapositiva 13).
        Ideal para visualizar y tomar capturas de pantalla para el reporte.
        """
        s19_html_lines = []
        if self.codegen is not None:
            for rec in self.codegen.generate_motorola_s19_records(bytes_per_record=32):
                s19_html_lines.append(rec['html'])

        lst_block = "\n".join(self.html_lst_lines)
        s19_block = "\n".join(s19_html_lines)

        html_doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
  body {{
    font-family: "Times New Roman", Georgia, serif;
    background: #ffffff;
    color: #111111;
    margin: 24px 36px;
  }}
  h2 {{
    font-family: Arial, sans-serif;
    color: #0b5394;
    border-bottom: 2px solid #0b5394;
    padding-bottom: 4px;
    margin-top: 28px;
  }}
  .legend {{
    font-weight: bold;
    margin-bottom: 10px;
  }}
  pre {{
    font-family: "Consolas", "Courier New", monospace;
    font-size: 14px;
    line-height: 1.55;
    background: #ffffff;
    border: 1px solid #dddddd;
    padding: 16px;
    overflow-x: auto;
  }}
  .op {{
    color: #d60000;
    font-weight: bold;
  }}
  .arg {{
    color: #0033cc;
    font-weight: bold;
  }}
  .err {{
    color: #b30000;
    background: #ffe6e6;
    font-weight: bold;
    padding: 1px 4px;
  }}
</style>
</head>
<body>
  <h2>1. Listado (.LST) con Diferencia de Color (Punto Extra 1)</h2>
  <div class="legend">El color <span class="op">rojo</span> indica un código de instrucción (Opcode). El color <span class="arg">azul</span> indica operandos.</div>
  <pre>{lst_block}</pre>

  <h2>2. Código Objeto Formato Oficial de Motorola (.S19) con Diferencia de Color (Punto Extra 2)</h2>
  <div class="legend">El color <span class="op">rojo</span> indica un código de instrucción. Los demás colores (<span class="arg">azul</span>) indican operandos.</div>
  <pre>{s19_block}</pre>
</body>
</html>
"""
        with open(html_filename, "w", encoding="utf-8") as f:
            f.write(html_doc)

    def save_lst_file(self, filename, mostrar_terminal=True):
        """Guarda el archivo .LST en disco y exporta también la vista HTML con colores."""
        if not filename.lower().endswith(".lst"):
            filename = os.path.splitext(filename)[0] + ".lst"

        os.makedirs(os.path.dirname(filename), exist_ok=True)
        lst_content = self.generate_lst_content(mostrar_terminal=mostrar_terminal)

        with open(filename, "w", encoding="utf-8") as f:
            f.write("\n".join(lst_content) + "\n")

        html_path = os.path.splitext(filename)[0] + "_colores.html"
        self.save_color_html(html_path, title=os.path.basename(filename))

        if mostrar_terminal:
            print(f"\n✓ Archivo .LST guardado en            : {filename}")
            print(f"✓ Vista con colores (.HTML) guardada en: {html_path}")
