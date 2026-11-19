class ElementoLexico:
    """Representa una unidad léxica extraída del código fuente en ensamblador."""
    def __init__(self, categoria, texto, linea, columna):
        self.categoria = categoria
        self.texto = texto
        self.linea = linea
        self.columna = columna

    def __repr__(self):
        return f"ElementoLexico({self.categoria}, '{self.texto}', lin={self.linea}, col={self.columna})"


class CategoriaLexica:
    """Categorías léxicas requeridas por el ensamblador del MC68HC11."""
    IDENTIFICADOR = "IDENTIFICADOR"
    REGISTRO_IND = "REGISTRO_IND"
    DECIMAL = "DECIMAL"
    HEXADECIMAL = "HEXADECIMAL"
    DIRECTIVA = "DIRECTIVA"
    ETIQUETA = "ETIQUETA"
    COMA = "COMA"
    GATO = "GATO"
    COMENTARIO = "COMENTARIO"
    FIN_LINEA = "FIN_LINEA"
    FIN_ARCHIVO = "FIN_ARCHIVO"
    INVALIDO = "INVALIDO"


class AnalizadorLexico:
    """Analizador léxico para archivos .asc y .asm del MC68HC11."""
    DIRECTIVAS = {"ORG", "EQU", "FCB", "END"}
    REGISTROS = {"X", "Y"}

    def __init__(self, codigo_fuente):
        self.codigo = codigo_fuente
        self.indice = 0
        self.linea = 1
        self.columna = 1
        self.actual = self.codigo[0] if self.codigo else None

    def avanzar(self):
        if self.actual == "\n":
            self.linea += 1
            self.columna = 1
        else:
            self.columna += 1
        self.indice += 1
        self.actual = self.codigo[self.indice] if self.indice < len(self.codigo) else None

    def siguiente_elemento(self):
        while self.actual and self.actual in " \t\r":
            self.avanzar()

        if self.actual is None:
            return ElementoLexico(CategoriaLexica.FIN_ARCHIVO, "", self.linea, self.columna)

        lin, col = self.linea, self.columna

        if self.actual == "\n":
            self.avanzar()
            return ElementoLexico(CategoriaLexica.FIN_LINEA, "\n", lin, col)

        # Comentarios con '*' o ';'
        if self.actual in ("*", ";"):
            texto = ""
            while self.actual and self.actual not in "\r\n":
                texto += self.actual
                self.avanzar()
            return ElementoLexico(CategoriaLexica.COMENTARIO, texto.strip(), lin, col)

        # Hexadecimal ($XX)
        if self.actual == "$":
            self.avanzar()
            digitos = ""
            while self.actual and (self.actual.isdigit() or self.actual.upper() in "ABCDEF"):
                digitos += self.actual.upper()
                self.avanzar()
            if not digitos or (self.actual and self.actual.isalnum()):
                while self.actual and self.actual.isalnum():
                    digitos += self.actual
                    self.avanzar()
                return ElementoLexico(CategoriaLexica.INVALIDO, "$" + digitos, lin, col)
            return ElementoLexico(CategoriaLexica.HEXADECIMAL, digitos, lin, col)

        # Carácter ASCII ('c)
        if self.actual == "'":
            self.avanzar()
            if self.actual is None or self.actual in "\r\n":
                return ElementoLexico(CategoriaLexica.INVALIDO, "'", lin, col)
            ch = self.actual
            self.avanzar()
            if self.actual == "'":
                self.avanzar()
            return ElementoLexico(CategoriaLexica.HEXADECIMAL, f"{ord(ch):02X}", lin, col)

        # Número decimal
        if self.actual.isdigit():
            digitos = ""
            while self.actual and self.actual.isdigit():
                digitos += self.actual
                self.avanzar()
            if self.actual and self.actual.isalpha():
                while self.actual and (self.actual.isalnum() or self.actual == "_"):
                    digitos += self.actual
                    self.avanzar()
                return ElementoLexico(CategoriaLexica.INVALIDO, digitos, lin, col)
            return ElementoLexico(CategoriaLexica.DECIMAL, digitos, lin, col)

        if self.actual == "#":
            self.avanzar()
            return ElementoLexico(CategoriaLexica.GATO, "#", lin, col)

        if self.actual == ",":
            self.avanzar()
            return ElementoLexico(CategoriaLexica.COMA, ",", lin, col)

        # Identificadores (mnemónicos, directivas, etiquetas o variables)
        if self.actual.isalpha() or self.actual == "_":
            palabra = ""
            while self.actual and (self.actual.isalnum() or self.actual in "_."):
                palabra += self.actual
                self.avanzar()
            mayus = palabra.upper()
            if self.actual == ":":
                self.avanzar()
                return ElementoLexico(CategoriaLexica.ETIQUETA, mayus, lin, col)
            if mayus in self.DIRECTIVAS:
                return ElementoLexico(CategoriaLexica.DIRECTIVA, mayus, lin, col)
            if mayus in self.REGISTROS:
                return ElementoLexico(CategoriaLexica.REGISTRO_IND, mayus, lin, col)
            return ElementoLexico(CategoriaLexica.IDENTIFICADOR, mayus, lin, col)

        ch = self.actual
        self.avanzar()
        return ElementoLexico(CategoriaLexica.INVALIDO, ch, lin, col)

    def analizar(self):
        elementos = []
        while True:
            elem = self.siguiente_elemento()
            elementos.append(elem)
            if elem.categoria == CategoriaLexica.FIN_ARCHIVO:
                break
        return elementos
