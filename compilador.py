import os
import sys
from analizador_lexico import AnalizadorLexico
from analizador_sintactico import AnalizadorSintactico
from generador_s19 import GeneradorS19
from generador_lst import GeneradorLST

DIR_BASE = os.path.dirname(os.path.abspath(__file__))
CARPETA_FUENTES = os.path.join(DIR_BASE, "programas_fuente")
CARPETA_SALIDAS = os.path.join(DIR_BASE, "archivos_generados")


def abrir_archivo_ansi(ruta):
    """Abre un archivo *.asc o *.asm codificado en ANSI (cp1252 / latin-1) o UTF-8."""
    with open(ruta, "rb") as f:
        datos = f.read()
    for cod in ("cp1252", "latin-1", "utf-8-sig"):
        try:
            return datos.decode(cod).splitlines()
        except UnicodeDecodeError:
            continue
    return datos.decode("latin-1", errors="replace").splitlines()


def procesar_archivo(nombre_o_ruta):
    """Ejecuta las fases de análisis léxico, sintáctico (2 pasadas) y generación de .LST y .S19."""
    os.makedirs(CARPETA_FUENTES, exist_ok=True)
    os.makedirs(CARPETA_SALIDAS, exist_ok=True)

    ruta = nombre_o_ruta if os.path.exists(nombre_o_ruta) else os.path.join(CARPETA_FUENTES, nombre_o_ruta)
    if not os.path.exists(ruta):
        print(f"Error: No existe el archivo '{ruta}'.")
        return False

    nombre_archivo = os.path.basename(ruta)
    base, ext = os.path.splitext(nombre_archivo)
    if ext.lower() not in (".asc", ".asm"):
        print(f"Error: Extensión '{ext}' no válida (use *.asc o *.asm).")
        return False

    print("=" * 75)
    print(f"COMPILADOR BÁSICO MC68HC11 - Archivo: {nombre_archivo}")
    print("=" * 75)

    lineas = abrir_archivo_ansi(ruta)
    elementos = AnalizadorLexico("\n".join(lineas)).analizar()

    # Pasada 1: Análisis sintáctico y tabla de símbolos
    sintactico = AnalizadorSintactico(elementos)
    ast = sintactico.analizar()

    # Pasada 2: Traducción a código máquina y generación de archivos .S19
    gen_s19 = GeneradorS19(ast, sintactico.etiquetas, sintactico.simbolos_equ, sintactico.errores, sintactico.dir_inicial)
    ast_resuelto = gen_s19.traducir_ast()

    ruta_lst = os.path.join(CARPETA_SALIDAS, base + ".LST")
    ruta_s19 = os.path.join(CARPETA_SALIDAS, base + ".S19")
    ruta_s19_mot = os.path.join(CARPETA_SALIDAS, base + "_MOTOROLA.S19")
    ruta_html = os.path.join(CARPETA_SALIDAS, base + "_COLORES.html")

    # Generación de listado .LST y archivos .S19
    gen_lst = GeneradorLST(ast_resuelto, lineas, gen_s19.errores)
    lst_html = gen_lst.guardar_lst(ruta_lst, mostrar_terminal=True)
    gen_s19.guardar_s19_propuesto(ruta_s19)
    s19_mot = gen_s19.guardar_s19_motorola(ruta_s19_mot, mostrar_terminal=True)
    gen_lst.guardar_archivo_colores(ruta_html, lst_html, s19_mot)

    print("\n--- ARCHIVOS GENERADOS ---")
    print(f"  * Listado (.LST)                : {ruta_lst}")
    print(f"  * Código objeto propuesto (.S19): {ruta_s19}")
    print(f"  * Código objeto Motorola (.S19) : {ruta_s19_mot}")
    print(f"  * Archivo con colores (Opcional): {ruta_html}")
    print(f"  * Bytes generados: {gen_s19.total_bytes} | Errores detectados: {len(gen_s19.errores)}")
    return True


def main():
    os.makedirs(CARPETA_FUENTES, exist_ok=True)
    os.makedirs(CARPETA_SALIDAS, exist_ok=True)
    if len(sys.argv) == 2:
        procesar_archivo(sys.argv[1])
    else:
        archivos = sorted(f for f in os.listdir(CARPETA_FUENTES) if f.lower().endswith((".asc", ".asm")))
        for a in archivos:
            procesar_archivo(a)
            print()


if __name__ == "__main__":
    main()
