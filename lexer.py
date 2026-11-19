class Token:
    """Representa una unidad léxica (token) con su tipo, valor, línea y columna."""

    def __init__(self, token_type, value, line, column):
        self.type = token_type
        self.value = value
        self.line = line
        self.column = column

    def __str__(self):
        return f"Token({self.type}, '{self.value}', line={self.line}, col={self.column})"

    def __repr__(self):
        return self.__str__()


class TokenType:
    """Catálogo de tipos de tokens reconocidos por el analizador léxico."""
    MNEMONIC = "MNEMONIC"      # Identificador general (mnemónico, etiqueta o símbolo)
    REGISTER = "REGISTER"      # Registros de indexación (X, Y)
    NUMBER = "NUMBER"          # Número decimal
    HEX = "HEX"                # Número hexadecimal ($XX o carácter ASCII 'c)
    DIRECTIVE = "DIRECTIVE"    # Directivas: ORG, EQU, FCB, END
    LABEL_DEF = "LABEL_DEF"    # Definición explícita de etiqueta con ':'
    COMMA = "COMMA"            # Separador de operandos ','
    HASH = "HASH"              # Indicador de modo inmediato '#'
    COMMENT = "COMMENT"        # Comentario iniciado con '*' o ';'
    NEWLINE = "NEWLINE"        # Salto de línea
    EOF = "EOF"                # Fin de archivo
    UNKNOWN = "UNKNOWN"        # Carácter o secuencia no válida
    EQUALS = "EQUALS"          # Signo '='


class Lexer:
    """
    Analizador léxico para el ensamblador del microcontrolador Motorola MC68HC11.
    Soporta mnemónicos en mayúsculas y minúsculas, comentarios con '*' o ';',
    constantes hexadecimales ($), decimales, binarias (%) y caracteres ASCII ('c).
    """

    DIRECTIVES = {'ORG', 'EQU', 'FCB', 'END'}
    INDEX_REGISTERS = {'X', 'Y'}

    def __init__(self, source_code, verbose=True):
        self.source_code = source_code
        self.verbose = verbose
        self.position = 0
        self.line = 1
        self.column = 1
        self.current_char = self.source_code[0] if self.source_code else None

    def advance(self):
        """Avanza un carácter en el código fuente actualizando línea y columna."""
        if self.current_char == '\n':
            self.line += 1
            self.column = 1
        else:
            self.column += 1

        self.position += 1
        if self.position >= len(self.source_code):
            self.current_char = None
        else:
            self.current_char = self.source_code[self.position]

    def peek(self):
        """Observa el siguiente carácter sin avanzar el puntero."""
        peek_pos = self.position + 1
        if peek_pos >= len(self.source_code):
            return None
        return self.source_code[peek_pos]

    def skip_whitespace(self):
        """Omite espacios en blanco y tabuladores dentro de una línea."""
        while self.current_char and self.current_char in ' \t\r':
            self.advance()

    def read_comment(self):
        """Lee un comentario iniciado por '*' o ';' hasta el final de la línea."""
        start_line = self.line
        start_column = self.column
        comment_text = ''
        while self.current_char and self.current_char not in '\r\n':
            comment_text += self.current_char
            self.advance()
        return Token(TokenType.COMMENT, comment_text.strip(), start_line, start_column)

    def read_number(self):
        """Lee un número decimal."""
        start_line = self.line
        start_column = self.column
        result = ''
        while self.current_char and self.current_char.isdigit():
            result += self.current_char
            self.advance()

        # Si inmediatamente después hay letras pegadas (ej. 123ABC), es un token inválido
        if self.current_char and self.current_char.isalpha():
            while self.current_char and (self.current_char.isalnum() or self.current_char == '_'):
                result += self.current_char
                self.advance()
            return Token(TokenType.UNKNOWN, result, start_line, start_column)

        return Token(TokenType.NUMBER, result, start_line, start_column)

    def read_hex(self):
        """Lee un número hexadecimal precedido por '$' (ej. $8000, $03FF)."""
        start_line = self.line
        start_column = self.column
        self.advance()  # Consumir '$'
        result = ''

        while self.current_char and (
            self.current_char.isdigit() or self.current_char.upper() in 'ABCDEF'
        ):
            result += self.current_char.upper()
            self.advance()

        # Si hay letras no hexadecimales pegadas o está vacío
        if not result or (self.current_char and self.current_char.isalnum()):
            while self.current_char and self.current_char.isalnum():
                result += self.current_char
                self.advance()
            return Token(TokenType.UNKNOWN, '$' + result, start_line, start_column)

        return Token(TokenType.HEX, result, start_line, start_column)

    def read_binary(self):
        """Lee un número binario precedido por '%' y lo convierte a hexadecimal."""
        start_line = self.line
        start_column = self.column
        self.advance()  # Consumir '%'
        bits = ''
        while self.current_char and self.current_char in '01':
            bits += self.current_char
            self.advance()
        if not bits or (self.current_char and self.current_char.isalnum()):
            while self.current_char and self.current_char.isalnum():
                bits += self.current_char
                self.advance()
            return Token(TokenType.UNKNOWN, '%' + bits, start_line, start_column)
        val = int(bits, 2)
        hex_str = f"{val:02X}" if val <= 0xFF else f"{val:04X}"
        return Token(TokenType.HEX, hex_str, start_line, start_column)

    def read_char_literal(self):
        """Lee un carácter ASCII precedido por comilla simple (ej. #'? o #'k)."""
        start_line = self.line
        start_column = self.column
        self.advance()  # Consumir "'"
        if self.current_char is None or self.current_char in '\r\n':
            return Token(TokenType.UNKNOWN, "'", start_line, start_column)
        ch = self.current_char
        self.advance()
        # Si cierra con otra comilla simple opcional ('A'), consumirla
        if self.current_char == "'":
            self.advance()
        hex_val = f"{ord(ch):02X}"
        return Token(TokenType.HEX, hex_val, start_line, start_column)

    def read_identifier(self):
        """Lee un identificador (mnemónico, directiva, etiqueta, variable o constante)."""
        start_column = self.column
        result = ''
        if self.current_char and (self.current_char.isalpha() or self.current_char == '_'):
            result += self.current_char
            self.advance()
        while self.current_char and (self.current_char.isalnum() or self.current_char in '_.'):
            result += self.current_char
            self.advance()
        return result, start_column

    def get_next_token(self):
        """Extrae y clasifica el siguiente token del código fuente."""
        if self.current_char is None:
            return Token(TokenType.EOF, '', self.line, self.column)

        if self.current_char in ' \t\r':
            self.skip_whitespace()
            return self.get_next_token()

        if self.current_char == '\n':
            token = Token(TokenType.NEWLINE, '\n', self.line, self.column)
            self.advance()
            return token

        # Comentarios estilo Motorola (*) o estándar (;)
        if self.current_char in (';', '*'):
            return self.read_comment()

        # Hexadecimal ($)
        if self.current_char == '$':
            return self.read_hex()

        # Binario (%)
        if self.current_char == '%':
            return self.read_binary()

        # Carácter ASCII ('c)
        if self.current_char == "'":
            return self.read_char_literal()

        # Número decimal
        if self.current_char.isdigit():
            return self.read_number()

        # Símbolo '#' (modo inmediato)
        if self.current_char == '#':
            start_col = self.column
            self.advance()
            return Token(TokenType.HASH, '#', self.line, start_col)

        # Coma ','
        if self.current_char == ',':
            start_col = self.column
            self.advance()
            return Token(TokenType.COMMA, ',', self.line, start_col)

        # Signo '='
        if self.current_char == '=':
            start_col = self.column
            self.advance()
            return Token(TokenType.EQUALS, '=', self.line, start_col)

        # Identificadores (mayúsculas y minúsculas normalizadas con .upper())
        if self.current_char.isalpha() or self.current_char == '_':
            line = self.line
            identifier, start_col = self.read_identifier()
            upper_id = identifier.upper()

            # Si termina explícitamente con ':', es definición de etiqueta
            if self.current_char == ':':
                self.advance()
                return Token(TokenType.LABEL_DEF, upper_id, line, start_col)

            # Verificar si es directiva (ORG, EQU, FCB, END)
            if upper_id in self.DIRECTIVES:
                return Token(TokenType.DIRECTIVE, upper_id, line, start_col)

            # Verificar si es registro índice (X, Y)
            if upper_id in self.INDEX_REGISTERS:
                return Token(TokenType.REGISTER, upper_id, line, start_col)

            # En cualquier otro caso, se clasifica como MNEMONIC (el Parser distingue
            # por contexto y columna si es etiqueta en col 1, mnemónico o referencia a símbolo)
            return Token(TokenType.MNEMONIC, upper_id, line, start_col)

        # Carácter desconocido
        unknown_char = self.current_char
        start_col = self.column
        line = self.line
        self.advance()
        return Token(TokenType.UNKNOWN, unknown_char, line, start_col)

    def tokenize(self):
        """Tokeniza todo el archivo fuente y devuelve la lista de tokens."""
        tokens = []
        while True:
            token = self.get_next_token()
            tokens.append(token)
            if self.verbose:
                print(f"Tokenizado: {token}")
            if token.type == TokenType.EOF:
                break
        return tokens
