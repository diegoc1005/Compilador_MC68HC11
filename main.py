import sys
import os
from lexer import Lexer
from parser import Parser
from hc11_codegen import CodeGenerator
from lst_generator import LSTGenerator


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INPUT_DIR = os.path.join(BASE_DIR, "input")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")


def leer_archivo_ansi(ruta_entrada):
    """
    Lee un archivo fuente .asc o .asm soportando codificación ANSI (cp1252 / latin-1) y UTF-8,
    conservando intactas todas las líneas originales para no alterar la numeración.
    """
    with open(ruta_entrada, "rb") as f:
        raw_bytes = f.read()

    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            contenido = raw_bytes.decode(encoding)
            lineas = contenido.splitlines()
            return lineas, encoding
        except UnicodeDecodeError:
            continue

    contenido = raw_bytes.decode("latin-1", errors="replace")
    return contenido.splitlines(), "latin-1"


def compilar_archivo(nombre_o_ruta):
    """Compila un archivo .asc o .asm y genera los archivos .LST, .S19 y vista a colores en output/."""
    print("============================================================")
    print("           COMPILADOR ENSAMBLADOR MOTOROLA MC68HC11         ")
    print("============================================================")

    os.makedirs(INPUT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    if os.path.exists(nombre_o_ruta):
        ruta_entrada = nombre_o_ruta
        nombre_archivo = os.path.basename(nombre_o_ruta)
    else:
        ruta_entrada = os.path.join(INPUT_DIR, nombre_o_ruta)
        nombre_archivo = os.path.basename(nombre_o_ruta)

    if not os.path.exists(ruta_entrada):
        print(f"❌ Error: El archivo '{ruta_entrada}' no existe.")
        return False

    extension = os.path.splitext(nombre_archivo)[1].lower()
    if extension not in (".asc", ".asm"):
        print(f"❌ Error: Extensión '{extension}' no soportada (use .asc o .asm).")
        return False

    try:
        source_lines, encoding = leer_archivo_ansi(ruta_entrada)
        source_code = "\n".join(source_lines)
        print(f"✓ Archivo leído: {ruta_entrada} ({len(source_lines)} líneas, codificación {encoding})")

        # 1. Análisis Léxico
        print("\n1. ANÁLISIS LÉXICO (TOKENIZACIÓN)...")
        lexer = Lexer(source_code, verbose=False)
        tokens = lexer.tokenize()
        print(f"   ✓ {len(tokens)} tokens generados")

        # 2. Análisis Sintáctico y Semántico (2 Pasadas)
        print("\n2. ANÁLISIS SINTÁCTICO Y SEMÁNTICO (2 PASADAS)...")
        parser = Parser(tokens, verbose=True)
        ast = parser.parse()

        # 3. Generación de Código Objeto (.S19)
        print("\n3. GENERACIÓN DE CÓDIGO OBJETO (.S19)...")
        codegen = CodeGenerator(ast, labels=parser.labels, symbols=parser.symbols, verbose=True)
        machine_code = codegen.generate()

        nombre_base = os.path.splitext(nombre_archivo)[0]
        ruta_salida_s19 = os.path.join(OUTPUT_DIR, nombre_base + ".s19")
        codegen.save_s19_file(ruta_salida_s19, save_motorola=True, mostrar_terminal=True)

        # 4. Generación de Listado (.LST) y Vista con Colores
        print("\n4. GENERACIÓN DE LISTADO (.LST)...")
        ruta_salida_lst = os.path.join(OUTPUT_DIR, nombre_base + ".lst")
        lst_gen = LSTGenerator(
            ast=ast,
            machine_code=machine_code,
            source_lines=source_lines,
            labels=parser.labels,
            start_address=codegen.start_address or 0x8000,
            errors=parser.errors,
            codegen=codegen,
        )
        lst_gen.save_lst_file(ruta_salida_lst, mostrar_terminal=True)

        print("\n=== RESUMEN DE COMPILACIÓN ===")
        print(f"✓ Archivo fuente           : {ruta_entrada}")
        print(f"✓ Listado (.LST)           : {ruta_salida_lst}")
        print(f"✓ Código objeto (.S19)     : {ruta_salida_s19}")
        print(f"✓ S19 Oficial Motorola     : {os.path.join(OUTPUT_DIR, nombre_base + '_motorola.s19')}")
        print(f"✓ Vista Colores (Extra)    : {os.path.join(OUTPUT_DIR, nombre_base + '_colores.html')}")
        print(f"✓ Total bytes generados    : {len(machine_code)}")
        print(f"✓ Total errores detectados : {len(parser.errors)}")
        return True

    except Exception as e:
        print(f"❌ Error inesperado durante la compilación: {e}")
        import traceback
        traceback.print_exc()
        return False


def compilar_todos_los_archivos():
    """Compila todos los archivos .asc y .asm ubicados en la carpeta input/."""
    os.makedirs(INPUT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    archivos = sorted(
        a for a in os.listdir(INPUT_DIR) if a.lower().endswith((".asc", ".asm"))
    )
    if not archivos:
        print(f"❌ No se encontraron archivos .asc o .asm en '{INPUT_DIR}'")
        return False

    print(f"✓ Se encontraron {len(archivos)} archivo(s) en 'input/': {', '.join(archivos)}")
    exitos = 0
    for archivo in archivos:
        print("\n" + "=" * 75)
        if compilar_archivo(archivo):
            exitos += 1

    print("\n" + "=" * 75)
    print(f"PROCESO FINALIZADO: {exitos}/{len(archivos)} archivo(s) procesados correctamente.")
    return exitos > 0


def main():
    if len(sys.argv) == 1:
        compilar_todos_los_archivos()
    elif len(sys.argv) == 2:
        compilar_archivo(sys.argv[1])
    else:
        print("USO:")
        print("  python main.py                    -> Compila todos los archivos en input/")
        print("  python main.py nombre_archivo.asc -> Compila un archivo específico")


if __name__ == "__main__":
    main()
