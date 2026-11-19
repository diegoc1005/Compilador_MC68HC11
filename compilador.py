import os
import sys
from analizador_lexico import AnalizadorLexico
from ensamblador_hc11 import EnsambladorHC11
from generador_salidas import GeneradorSalidas


DIR_BASE = os.path.dirname(os.path.abspath(__file__))
CARPETA_FUENTES = os.path.join(DIR_BASE, "programas_fuente")
CARPETA_SALIDAS = os.path.join(DIR_BASE, "archivos_generados")


def abrir_archivo_fuente(ruta):
    """
    Abre un archivo de texto codificado en ANSI (cp1252 / latin-1) o UTF-8
    con extensión *.asc o *.asm (Requisito VI).
    """
    with open(ruta, "rb") as f:
        datos = f.read()

    for codificacion in ("cp1252", "latin-1", "utf-8-sig"):
        try:
            texto = datos.decode(codificacion)
            return texto.splitlines()
        except UnicodeDecodeError:
            continue

    return datos.decode("latin-1", errors="replace").splitlines()


def procesar_archivo(nombre_o_ruta):
    """Ejecuta el proceso completo de compilación de un archivo .asc o .asm."""
    os.makedirs(CARPETA_FUENTES, exist_ok=True)
    os.makedirs(CARPETA_SALIDAS, exist_ok=True)

    if os.path.exists(nombre_o_ruta):
        ruta_entrada = nombre_o_ruta
    else:
        ruta_entrada = os.path.join(CARPETA_FUENTES, nombre_o_ruta)

    if not os.path.exists(ruta_entrada):
        print(f"Error: No se encontró el archivo '{ruta_entrada}'.")
        return False

    nombre_archivo = os.path.basename(ruta_entrada)
    nombre_base, extension = os.path.splitext(nombre_archivo)
    if extension.lower() not in (".asc", ".asm"):
        print(f"Error: Extensión '{extension}' no válida. Se requiere *.asc o *.asm.")
        return False

    print("=" * 75)
    print(f"COMPILADOR BÁSICO MC68HC11 - Archivo: {nombre_archivo}")
    print("=" * 75)

    lineas_fuente = abrir_archivo_fuente(ruta_entrada)
    codigo_completo = "\n".join(lineas_fuente)

    # 1. Análisis léxico
    lexico = AnalizadorLexico(codigo_completo)
    elementos = lexico.analizar()

    # 2. Compilación en 2 pasadas (modos de direccionamiento, directivas y errores 001-010)
    ensamblador = EnsambladorHC11(elementos)
    registros_ast = ensamblador.compilar()

    # 3. Generación de archivos de salida (.LST, .S19 propuesto y .S19 oficial Motorola con colores)
    generador = GeneradorSalidas(
        registros_ast=registros_ast,
        lineas_fuente=lineas_fuente,
        errores=ensamblador.errores,
        dir_inicial=ensamblador.direccion_inicial,
    )

    ruta_lst = os.path.join(CARPETA_SALIDAS, nombre_base + ".LST")
    ruta_s19 = os.path.join(CARPETA_SALIDAS, nombre_base + ".S19")
    ruta_s19_motorola = os.path.join(CARPETA_SALIDAS, nombre_base + "_MOTOROLA.S19")
    ruta_colores_html = os.path.join(CARPETA_SALIDAS, nombre_base + "_COLORES.html")

    lineas_lst_html = generador.guardar_lst(ruta_lst, mostrar_terminal=True)
    generador.guardar_s19_propuesto(ruta_s19)
    registros_s19 = generador.guardar_s19_motorola(ruta_s19_motorola, mostrar_terminal=True)
    generador.guardar_archivo_colores_html(ruta_colores_html, lineas_lst_html, registros_s19)

    print("\n--- ARCHIVOS GENERADOS ---")
    print(f"  * Listado (.LST)                : {ruta_lst}")
    print(f"  * Código objeto propuesto (.S19): {ruta_s19}")
    print(f"  * Código objeto Motorola (.S19) : {ruta_s19_motorola}")
    print(f"  * Archivo con colores (Opcional): {ruta_colores_html}")
    print(f"  * Bytes generados: {generador.total_bytes} | Errores detectados: {len(ensamblador.errores)}")
    return True


def main():
    os.makedirs(CARPETA_FUENTES, exist_ok=True)
    os.makedirs(CARPETA_SALIDAS, exist_ok=True)

    if len(sys.argv) == 2:
        procesar_archivo(sys.argv[1])
    else:
        archivos = sorted(
            f for f in os.listdir(CARPETA_FUENTES) if f.lower().endswith((".asc", ".asm"))
        )
        if not archivos:
            print(f"Coloque sus archivos *.asc o *.asm en la carpeta: {CARPETA_FUENTES}")
            return
        for archivo in archivos:
            procesar_archivo(archivo)
            print()


if __name__ == "__main__":
    main()
