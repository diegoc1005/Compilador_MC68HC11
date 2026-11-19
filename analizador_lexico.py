class ElementoLexico:
    """Representa una unidad léxica extraída del código fuente en ensamblador."""

    def __init__(self, categoria, texto, num_linea, num_columna):
        self.categoria = categoria
        self.texto = texto
        self.linea = num_linea
        self.columna = num_columna

    def __repr__(self):
        return f"ElementoLexico({self.categoria}, '{self.texto}', linea={self.linea}, col={self.columna})"


class CategoriaLexica:
    """Categorías léxicas requeridas por el ensamblador del MC68HC11."""
    IDENTIFICADOR = "IDENTIFICADOR"  # Mnemónico, etiqueta, constante o variable
    REGISTRO_IND = "REGISTRO_IND"    # Registros de indexación X o Y
    DECIMAL = "DECIMAL"              # Constante numérica en base 10
    HEXADECIMAL = "HEXADECIMAL"      # Constante en base 16 ($XX) o carácter ASCII ('c)
    DIRECTIVA = "DIRECTIVA"          # Directivas: ORG, EQU, FCB, END
    ETIQUETA = "ETIQUETA"            # Etiqueta con ':' explícito
    COMA = "COMA"                    # Separador ','
    GATO = "GATO"                    # Indicador de modo inmediato '#'
    COMENTARIO = "COMENTARIO"        # Comentario con '*' o ';'
    FIN_LINEA = "FIN_LINEA"          # Salto de renglón
    FIN_ARCHIVO = "FIN_ARCHIVO"      # Fin del código fuente
    INVALIDO = "INVALIDO"            # Secuencia o carácter no válido


class AnalizadorLexico:
    """
    Analizador léxico para archivos .asc y .asm del MC68HC11.
    - Reconoce mnemónicos y directivas tanto en mayúsculas como en minúsculas.
    - Ignora comentarios documentados con '*' o ';'.
    - Registra la columna exacta de inicio para verificar el margen izquierdo (Error 009).
    """

    DIRECTIVAS_VALIDAS = {"ORG", "EQU", "FCB", "END"}
    REGISTROS_INDEXADOS = {"X", "Y"}

    def __init__(self, codigo_fuente):
        self.codigo = codigo_fuente
        self.indice = 0
        self.linea = 1
        self.columna = 1
        self.caracter = self.codigo[0] if self.codigo else None

    def avanzar(self):
        """Avanza al siguiente carácter actualizando contadores de línea y columna."""
        if self.caracter == "\n":
            self.linea += 1
            self.columna = 1
        else:
            self.columna += 1

        self.indice += 1
        if self.indice >= len(self.codigo):
            self.caracter = None
        else:
            self.caracter = self.codigo[self.indice]

    def omitir_espacios(self):
        """Salta espacios y tabulaciones dentro del mismo renglón."""
        while self.caracter and self.caracter in " \t\r":
            self.avanzar()

    def leer_comentario(self):
        """Descarta todo el texto del comentario hasta el final de la línea."""
        lin, col = self.linea, self.columna
        texto = ""
        while self.caracter and self.caracter not in "\r\n":
            texto += self.caracter
            self.avanzar()
        return ElementoLexico(CategoriaLexica.COMENTARIO, texto.strip(), lin, col)

    def leer_decimal(self):
        """Extrae un número en base decimal."""
        lin, col = self.linea, self.columna
        digitos = ""
        while self.caracter and self.caracter.isdigit():
            digitos += self.caracter
            self.avanzar()

        if self.caracter and self.caracter.isalpha():
            while self.caracter and (self.caracter.isalnum() or self.caracter == "_"):
                digitos += self.caracter
                self.avanzar()
            return ElementoLexico(CategoriaLexica.INVALIDO, digitos, lin, col)

        return ElementoLexico(CategoriaLexica.DECIMAL, digitos, lin, col)

    def leer_hexadecimal(self):
        """Extrae un número hexadecimal precedido por '$'."""
        lin, col = self.linea, self.columna
        self.avanzar()  # Saltar '$'
        digitos = ""
        while self.caracter and (
            self.caracter.isdigit() or self.caracter.upper() in "ABCDEF"
        ):
            digitos += self.caracter.upper()
            self.avanzar()

        if not digitos or (self.caracter and self.caracter.isalnum()):
            while self.caracter and self.caracter.isalnum():
                digitos += self.caracter
                self.avanzar()
            return ElementoLexico(CategoriaLexica.INVALIDO, "$" + digitos, lin, col)

        return ElementoLexico(CategoriaLexica.HEXADECIMAL, digitos, lin, col)

    def leer_caracter_ascii(self):
        """Convierte un carácter ASCII (ej. #'? o #'k) en su valor hexadecimal de 1 byte."""
        lin, col = self.linea, self.columna
        self.avanzar()  # Saltar comilla simple "'"
        if self.caracter is None or self.caracter in "\r\n":
            return ElementoLexico(CategoriaLexica.INVALIDO, "'", lin, col)
        ch = self.caracter
        self.avanzar()
        if self.caracter == "'":
            self.avanzar()
        return ElementoLexico(CategoriaLexica.HEXADECIMAL, f"{ord(ch):02X}", lin, col)

    def leer_palabra(self):
        """Extrae una palabra (mnemónico, directiva, etiqueta o símbolo)."""
        col_inicio = self.columna
        palabra = ""
        while self.caracter and (self.caracter.isalnum() or self.caracter in "_."):
            palabra += self.caracter
            self.avanzar()
        return palabra, col_inicio

    def siguiente_elemento(self):
        """Obtiene el siguiente elemento léxico del archivo fuente."""
        if self.caracter is None:
            return ElementoLexico(CategoriaLexica.FIN_ARCHIVO, "", self.linea, self.columna)

        if self.caracter in " \t\r":
            self.omitir_espacios()
            return self.siguiente_elemento()

        if self.caracter == "\n":
            elem = ElementoLexico(CategoriaLexica.FIN_LINEA, "\n", self.linea, self.columna)
            self.avanzar()
            return elem

        if self.caracter in ("*", ";"):
            return self.leer_comentario()

        if self.caracter == "$":
            return self.leer_hexadecimal()

        if self.caracter == "'":
            return self.leer_caracter_ascii()

        if self.caracter.isdigit():
            return self.leer_decimal()

        if self.caracter == "#":
            col = self.columna
            self.avanzar()
            return ElementoLexico(CategoriaLexica.GATO, "#", self.linea, col)

        if self.caracter == ",":
            col = self.columna
            self.avanzar()
            return ElementoLexico(CategoriaLexica.COMA, ",", self.linea, col)

        if self.caracter.isalpha() or self.caracter == "_":
            lin = self.linea
            palabra, col = self.leer_palabra()
            mayus = palabra.upper()

            if self.caracter == ":":
                self.avanzar()
                return ElementoLexico(CategoriaLexica.ETIQUETA, mayus, lin, col)

            if mayus in self.DIRECTIVAS_VALIDAS:
                return ElementoLexico(CategoriaLexica.DIRECTIVA, mayus, lin, col)

            if mayus in self.REGISTROS_INDEXADOS:
                return ElementoLexico(CategoriaLexica.REGISTRO_IND, mayus, lin, col)

            return ElementoLexico(CategoriaLexica.IDENTIFICADOR, mayus, lin, col)

        invalido = self.caracter
        lin, col = self.linea, self.columna
        self.avanzar()
        return ElementoLexico(CategoriaLexica.INVALIDO, invalido, lin, col)

    def analizar(self):
        """Devuelve la lista completa de elementos léxicos del programa fuente."""
        elementos = []
        while True:
            elem = self.siguiente_elemento()
            elementos.append(elem)
            if elem.categoria == CategoriaLexica.FIN_ARCHIVO:
                break
        return elementos
