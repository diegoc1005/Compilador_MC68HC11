import os
import json
from lexer import Token, TokenType


# Catálogo oficial de errores especificado por el profesor
ERROR_CATALOG = {
    "001": "001 CONSTANTE INEXISTENTE",
    "002": "002 VARIABLE INEXISTENTE",
    "003": "003 ETIQUETA INEXISTENTE",
    "004": "004 MNEMÓNICO INEXISTENTE",
    "005": "005 INSTRUCCIÓN CARECE DE OPERANDO(S)",
    "006": "006 INSTRUCCIÓN NO LLEVA OPERANDO(S)",
    "007": "007 MAGNITUD DE OPERANDO ERRONEA",
    "008": "008 SALTO RELATIVO MUY LEJANO",
    "009": "009 INSTRUCCIÓN CARECE DE ALMENOS UN ESPACIO RELATIVO AL MARGEN",
    "010": "010 NO SE ENCUENTRA END",
}

# Instrucciones de salto relativo (Modo REL)
REL_BRANCH_MNEMONICS = {
    'BRA', 'BNE', 'BEQ', 'BCC', 'BCS', 'BGE', 'BGT', 'BHI', 'BHS',
    'BLE', 'BLO', 'BLS', 'BLT', 'BMI', 'BPL', 'BVC', 'BVS', 'BRN', 'BSR'
}

# Instrucciones de salto absoluto/subrutina que usan etiquetas
JUMP_MNEMONICS = REL_BRANCH_MNEMONICS | {'JMP', 'JSR'}

# Instrucciones con operando inmediato de 16 bits (2 bytes)
IMM_16_MNEMONICS = {'LDS', 'LDD', 'LDX', 'LDY', 'CPX', 'CPY', 'CPD', 'ADDD', 'SUBD'}

# Instrucciones especiales de manipulación y prueba de bits (múltiples operandos)
BIT_2OP_MNEMONICS = {'BCLR', 'BSET'}
BIT_3OP_MNEMONICS = {'BRCLR', 'BRSET'}


class InstructionNode:
    """Nodo del AST que representa una instrucción válida o parcialmente ensamblada."""

    def __init__(self, mnemonic, addressing_mode, operands, opcode, line, column, size=1, address=0):
        self.mnemonic = mnemonic
        self.addressing_mode = addressing_mode
        self.operands = operands
        self.opcode = opcode
        self.line = line
        self.column = column
        self.size = size
        self.address = address
        self.opcode_bytes = []
        self.operand_bytes = []

    def __repr__(self):
        ops = ', '.join([str(op) for op in self.operands])
        return f"Instruction({self.mnemonic} [{ops}], mode={self.addressing_mode}, opcode={self.opcode}, addr=${self.address:04X})"


class DirectiveNode:
    """Nodo del AST que representa una directiva de ensamblador (ORG, EQU, FCB, END)."""

    def __init__(self, directive, operands, line, column, address=None):
        self.directive = directive
        self.operands = operands
        self.line = line
        self.column = column
        self.address = address
        self.data_bytes = []

    def __repr__(self):
        return f"Directive({self.directive} {self.operands}, line={self.line})"


class LabelNode:
    """Nodo del AST que representa la definición de una etiqueta."""

    def __init__(self, name, line, column, address=0):
        self.name = name
        self.line = line
        self.column = column
        self.address = address

    def __repr__(self):
        return f"Label({self.name} = ${self.address:04X}, line={self.line})"


class ErrorNode:
    """Nodo del AST que almacena un error detectado con su código oficial (001-010)."""

    def __init__(self, error_code, detail, line, column, address=None):
        self.error_code = error_code
        self.error_title = ERROR_CATALOG.get(error_code, f"{error_code} ERROR")
        self.error_message = f"{self.error_title} ({detail})" if detail else self.error_title
        self.detail = detail
        self.line = line
        self.column = column
        self.address = address
        self.mnemonic = "ERROR"
        self.addressing_mode = "ERR"
        self.operands = []
        self.opcode = None
        self.size = 0

    def __repr__(self):
        return f"Error({self.error_message}, line={self.line})"


class Parser:
    """
    Analizador sintáctico y semántico de 2 pasadas para el ensamblador MC68HC11.
    - Pasada 1: Registra etiquetas, constantes/variables (EQU), directivas (ORG, FCB, END),
      calcula direcciones de memoria y detecta errores sintácticos (004, 005, 006, 007, 009, 010).
    - Pasada 2: Resuelve referencias simbólicas (constantes, variables, etiquetas) y
      calcula desplazamientos de saltos relativos, detectando errores (001, 002, 003, 007, 008).
    """

    def __init__(self, tokens, instruction_file=None, verbose=True):
        self.tokens = tokens
        self.verbose = verbose
        self.current_token_index = 0
        self.current_token = tokens[0] if tokens else None
        self.labels = {}         # {nombre_etiqueta: direccion_int}
        self.symbols = {}        # {nombre_simbolo_EQU: valor_int}
        self.errors = []         # Lista de ErrorNode ordenados por aparición
        self.current_address = 0x8000
        self.start_address = None
        self.found_end = False

        if instruction_file is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            instruction_file = os.path.join(base_dir, "instructions.json")

        with open(instruction_file, 'r', encoding='utf-8') as f:
            self.instruction_db = json.load(f)

        if self.verbose:
            print(f"✓ Base de datos cargada: {len(self.instruction_db)} instrucciones")

    def advance(self):
        """Avanza al siguiente token de la lista."""
        self.current_token_index += 1
        if self.current_token_index < len(self.tokens):
            self.current_token = self.tokens[self.current_token_index]
        else:
            self.current_token = None

    def peek_token(self, offset=1):
        """Observa un token hacia adelante sin consumirlo."""
        idx = self.current_token_index + offset
        if 0 <= idx < len(self.tokens):
            return self.tokens[idx]
        return None

    def skip_to_end_of_line(self):
        """Avanza hasta encontrar el salto de línea o fin de archivo."""
        while self.current_token and self.current_token.type not in (TokenType.NEWLINE, TokenType.EOF):
            self.advance()
        if self.current_token and self.current_token.type == TokenType.NEWLINE:
            self.advance()

    def skip_empty_tokens(self):
        """Omite saltos de línea y comentarios sueltos."""
        while self.current_token and self.current_token.type in (TokenType.NEWLINE, TokenType.COMMENT):
            self.advance()

    def record_error(self, code, detail, line, col):
        """Crea y registra un ErrorNode en la lista de errores."""
        err = ErrorNode(code, detail, line, col, address=self.current_address)
        self.errors.append(err)
        if self.verbose:
            print(f"  ❌ Línea {line}: {err.error_message}")
        return err

    def parse_numeric_token(self, token):
        """Convierte un token HEX o NUMBER a entero y devuelve (valor, num_hex_digits)."""
        if token.type == TokenType.HEX:
            return int(token.value, 16), len(token.value)
        elif token.type == TokenType.NUMBER:
            return int(token.value, 10), 0
        return None, 0

    def parse_single_item(self):
        """
        Lee un elemento individual de operando en la línea actual:
        - #valor o #SIMBOLO -> {'type': 'IMMEDIATE', ...}
        - $HEX o DECIMAL    -> {'type': 'NUMERIC', ...}
        - SIMBOLO           -> {'type': 'SYMBOL', ...}
        - X o Y             -> {'type': 'REGISTER', 'value': 'X'|'Y'}
        """
        if not self.current_token or self.current_token.type in (TokenType.NEWLINE, TokenType.COMMENT, TokenType.EOF):
            return None

        t = self.current_token

        # Operando inmediato (#)
        if t.type == TokenType.HASH:
            self.advance()
            if not self.current_token or self.current_token.type in (TokenType.NEWLINE, TokenType.COMMENT, TokenType.EOF):
                return {'type': 'INVALID', 'raw': '#'}
            val_tok = self.current_token
            self.advance()
            if val_tok.type in (TokenType.HEX, TokenType.NUMBER):
                num_val, hex_len = self.parse_numeric_token(val_tok)
                return {
                    'type': 'IMMEDIATE',
                    'is_symbol': False,
                    'value': num_val,
                    'hex_len': hex_len,
                    'raw': f"#{val_tok.value}"
                }
            elif val_tok.type in (TokenType.MNEMONIC, TokenType.REGISTER):
                return {
                    'type': 'IMMEDIATE',
                    'is_symbol': True,
                    'symbol': val_tok.value,
                    'value': None,
                    'hex_len': 0,
                    'raw': f"#{val_tok.value}"
                }
            else:
                return {'type': 'INVALID', 'raw': f"#{val_tok.value}"}

        # Número hexadecimal o decimal sin '#'
        if t.type in (TokenType.HEX, TokenType.NUMBER):
            self.advance()
            num_val, hex_len = self.parse_numeric_token(t)
            return {
                'type': 'NUMERIC',
                'is_symbol': False,
                'value': num_val,
                'hex_len': hex_len,
                'raw': f"${t.value}" if t.type == TokenType.HEX else t.value
            }

        # Registro índice (X o Y)
        if t.type == TokenType.REGISTER:
            self.advance()
            return {'type': 'REGISTER', 'value': t.value, 'raw': t.value}

        # Identificador (etiqueta, constante o variable)
        if t.type == TokenType.MNEMONIC:
            self.advance()
            return {
                'type': 'SYMBOL',
                'is_symbol': True,
                'symbol': t.value,
                'value': None,
                'raw': t.value
            }

        # Token desconocido
        self.advance()
        return {'type': 'INVALID', 'raw': t.value}

    def collect_line_operands(self):
        """
        Recolecta todos los operandos de la instrucción en la línea actual,
        combinando pares (operando, REGISTER) en un único operando INDEXED.
        También soporta operandos separados por coma o por espacio (como en BRCLR/BRSET).
        """
        raw_items = []
        while self.current_token and self.current_token.type not in (TokenType.NEWLINE, TokenType.COMMENT, TokenType.EOF):
            if self.current_token.type == TokenType.COMMA:
                self.advance()
                continue
            item = self.parse_single_item()
            if item:
                raw_items.append(item)

        # Combinar cualquier elemento seguido de {'type': 'REGISTER'} en un operando INDEXED
        operands = []
        i = 0
        while i < len(raw_items):
            curr = raw_items[i]
            if (
                i + 1 < len(raw_items)
                and raw_items[i + 1]['type'] == 'REGISTER'
                and curr['type'] in ('NUMERIC', 'SYMBOL')
            ):
                reg = raw_items[i + 1]['value']
                indexed_op = {
                    'type': 'INDEXED',
                    'register': reg,
                    'is_symbol': curr.get('is_symbol', False),
                    'symbol': curr.get('symbol'),
                    'value': curr.get('value'),
                    'hex_len': curr.get('hex_len', 0),
                    'raw': f"{curr['raw']},{reg}"
                }
                operands.append(indexed_op)
                i += 2
            else:
                operands.append(curr)
                i += 1

        return operands

    def parse_equ_directive(self, symbol_name, line, col):
        """Procesa una directiva EQU: SIMBOLO EQU VALOR."""
        # Consumir 'EQU' o '='
        self.advance()
        if not self.current_token or self.current_token.type in (TokenType.NEWLINE, TokenType.COMMENT, TokenType.EOF):
            err = self.record_error("005", f"Directiva EQU para '{symbol_name}' sin valor", line, col)
            self.skip_to_end_of_line()
            return err

        val_tok = self.current_token
        if val_tok.type in (TokenType.HEX, TokenType.NUMBER):
            num_val, _ = self.parse_numeric_token(val_tok)
            self.symbols[symbol_name] = num_val
            if self.verbose:
                print(f"  Directiva EQU: {symbol_name} = ${num_val:04X}")
            self.advance()
            self.skip_to_end_of_line()
            return DirectiveNode('EQU', [{'symbol': symbol_name, 'value': num_val}], line, col)
        else:
            err = self.record_error("007", f"Valor inválido en EQU: {val_tok.value}", line, col)
            self.skip_to_end_of_line()
            return err

    def parse_directive(self):
        """Procesa las directivas ORG, EQU, FCB y END."""
        directive = self.current_token.value
        line = self.current_token.line
        col = self.current_token.column
        self.advance()

        if directive == 'ORG':
            if not self.current_token or self.current_token.type in (TokenType.NEWLINE, TokenType.COMMENT, TokenType.EOF):
                err = self.record_error("005", "ORG carece de dirección", line, col)
                self.skip_to_end_of_line()
                return err

            if self.current_token.type in (TokenType.HEX, TokenType.NUMBER):
                addr, _ = self.parse_numeric_token(self.current_token)
                if addr < 0 or addr > 0xFFFF:
                    err = self.record_error("007", f"Dirección ORG fuera de rango: ${addr:X}", line, col)
                    self.skip_to_end_of_line()
                    return err
                self.current_address = addr
                if self.start_address is None:
                    self.start_address = addr
                if self.verbose:
                    print(f"  Directiva ORG: dirección establecida a ${addr:04X}")
                self.advance()
                self.skip_to_end_of_line()
                return DirectiveNode('ORG', [{'type': 'ADDRESS', 'value': addr}], line, col, address=addr)
            else:
                err = self.record_error("007", f"Dirección ORG inválida: {self.current_token.value}", line, col)
                self.skip_to_end_of_line()
                return err

        elif directive == 'EQU':
            # Formato alternativo: EQU SIMBOLO VALOR
            if self.current_token and self.current_token.type == TokenType.MNEMONIC:
                symbol_name = self.current_token.value
                return self.parse_equ_directive(symbol_name, line, col)
            err = self.record_error("005", "Directiva EQU incompleta", line, col)
            self.skip_to_end_of_line()
            return err

        elif directive == 'FCB':
            ops = self.collect_line_operands()
            self.skip_to_end_of_line()
            if not ops:
                return self.record_error("005", "Directiva FCB carece de operando(s)", line, col)

            node = DirectiveNode('FCB', ops, line, col, address=self.current_address)
            fcb_bytes = []
            for op in ops:
                if op['type'] == 'NUMERIC':
                    val = op['value']
                elif op['type'] == 'SYMBOL' and op['symbol'] in self.symbols:
                    val = self.symbols[op['symbol']]
                else:
                    return self.record_error("001", f"Constante inexistente en FCB: {op.get('raw', '')}", line, col)

                if val < 0 or val > 0xFF:
                    return self.record_error("007", f"Valor en FCB excede 1 byte: ${val:X}", line, col)
                fcb_bytes.append(val & 0xFF)

            node.data_bytes = fcb_bytes
            if self.start_address is None:
                self.start_address = self.current_address
            self.current_address += len(fcb_bytes)
            return node

        elif directive == 'END':
            self.found_end = True
            if self.verbose:
                print("  Directiva END: fin del programa")
            self.skip_to_end_of_line()
            return DirectiveNode('END', [], line, col, address=self.current_address)

        err = self.record_error("004", f"Directiva desconocida: {directive}", line, col)
        self.skip_to_end_of_line()
        return err

    def parse_instruction(self):
        """
        Analiza una instrucción en la Pasada 1:
        verifica existencia del mnemónico, cantidad de operandos, modo de direccionamiento
        preliminar y calcula cuántos bytes ocupa en memoria.
        """
        mnemonic = self.current_token.value
        line = self.current_token.line
        col = self.current_token.column
        inst_addr = self.current_address

        if self.verbose:
            print(f"  Analizando: {mnemonic} en línea {line} (col {col})")

        # Error 004: Mnemónico inexistente
        if mnemonic not in self.instruction_db:
            self.advance()
            self.skip_to_end_of_line()
            return self.record_error("004", mnemonic, line, col)

        # Error 009: Instrucción pegada al margen izquierdo (columna 1)
        if col == 1:
            self.advance()
            self.skip_to_end_of_line()
            return self.record_error("009", mnemonic, line, col)

        self.advance()
        operands = self.collect_line_operands()
        self.skip_to_end_of_line()

        valid_modes = self.instruction_db[mnemonic]

        # Caso 1: La instrucción es exclusivamente Inherente (INH)
        if list(valid_modes.keys()) == ['INH']:
            if operands:
                # Error 006: Instrucción NO lleva operando(s)
                return self.record_error("006", f"{mnemonic} no lleva operandos", line, col)
            opcode = valid_modes['INH']
            size = len(opcode) // 2
            if self.start_address is None:
                self.start_address = inst_addr
            self.current_address += size
            return InstructionNode(mnemonic, 'INH', [], opcode, line, col, size=size, address=inst_addr)

        # Caso 2: La instrucción requiere operando(s) pero no se escribió ninguno
        if not operands:
            if 'INH' in valid_modes:
                opcode = valid_modes['INH']
                size = len(opcode) // 2
                if self.start_address is None:
                    self.start_address = inst_addr
                self.current_address += size
                return InstructionNode(mnemonic, 'INH', [], opcode, line, col, size=size, address=inst_addr)
            # Error 005: Instrucción carece de operando(s)
            return self.record_error("005", mnemonic, line, col)

        # Validar si algún operando tuvo sintaxis léxica inválida
        for op in operands:
            if op['type'] == 'INVALID':
                return self.record_error("007", f"Operando inválido '{op.get('raw', '')}'", line, col)

        # Caso 3: Instrucciones especiales de manipulación de bits (BCLR, BSET -> 2 operandos)
        if mnemonic in BIT_2OP_MNEMONICS:
            if len(operands) < 2:
                return self.record_error("005", f"{mnemonic} requiere 2 operandos", line, col)
            if len(operands) > 2:
                return self.record_error("006", f"{mnemonic} solo lleva 2 operandos", line, col)

            first = operands[0]
            if first['type'] == 'INDEXED':
                mode = f"IND,{first['register']}"
            elif first['type'] in ('NUMERIC', 'SYMBOL'):
                mode = 'DIR'
            else:
                return self.record_error("007", f"Modo inválido en {mnemonic}", line, col)

            opcode = valid_modes[mode]
            size = (len(opcode) // 2) + 2  # opcode + dir/offset (1B) + máscara (1B)
            if self.start_address is None:
                self.start_address = inst_addr
            self.current_address += size
            return InstructionNode(mnemonic, mode, operands, opcode, line, col, size=size, address=inst_addr)

        # Caso 4: Instrucciones de prueba de bits y salto (BRCLR, BRSET -> 3 operandos)
        if mnemonic in BIT_3OP_MNEMONICS:
            if len(operands) < 3:
                return self.record_error("005", f"{mnemonic} requiere 3 operandos", line, col)
            if len(operands) > 3:
                return self.record_error("006", f"{mnemonic} solo lleva 3 operandos", line, col)

            first = operands[0]
            if first['type'] == 'INDEXED':
                mode = f"IND,{first['register']}"
            elif first['type'] in ('NUMERIC', 'SYMBOL'):
                mode = 'DIR'
            else:
                return self.record_error("007", f"Modo inválido en {mnemonic}", line, col)

            opcode = valid_modes[mode]
            size = (len(opcode) // 2) + 3  # opcode + dir/offset (1B) + máscara (1B) + rel (1B)
            if self.start_address is None:
                self.start_address = inst_addr
            self.current_address += size
            return InstructionNode(mnemonic, mode, operands, opcode, line, col, size=size, address=inst_addr)

        # Caso 5: Instrucciones estándar de 1 operando
        if len(operands) > 1:
            return self.record_error("006", f"Demasiados operandos para {mnemonic}", line, col)

        op = operands[0]

        # Determinar modo de direccionamiento
        if mnemonic in REL_BRANCH_MNEMONICS:
            # Las instrucciones relativas siempre usan modo REL
            if op['type'] == 'IMMEDIATE' or op['type'] == 'INDEXED':
                return self.record_error("007", f"Operando inválido para salto relativo {mnemonic}", line, col)
            mode = 'REL'

        elif op['type'] == 'IMMEDIATE':
            mode = 'IMM'

        elif op['type'] == 'INDEXED':
            mode = f"IND,{op['register']}"

        elif op['type'] == 'NUMERIC':
            val = op['value']
            if val < 0 or val > 0xFFFF:
                return self.record_error("007", f"Valor fuera de rango de 16 bits: {op['raw']}", line, col)
            if val <= 0xFF and 'DIR' in valid_modes:
                mode = 'DIR'
            elif 'EXT' in valid_modes:
                mode = 'EXT'
            elif val <= 0xFF and 'REL' in valid_modes:
                mode = 'REL'
            else:
                mode = 'DIR'

        elif op['type'] == 'SYMBOL':
            sym_name = op['symbol']
            if mnemonic in ('JMP', 'JSR'):
                mode = 'EXT'
            elif sym_name in self.symbols:
                sym_val = self.symbols[sym_name]
                if 0 <= sym_val <= 0xFF and 'DIR' in valid_modes:
                    mode = 'DIR'
                else:
                    mode = 'EXT'
            else:
                # Si aún no está resuelto o es etiqueta/variable, usar DIR si solo soporta DIR, o EXT
                mode = 'EXT' if 'EXT' in valid_modes else ('DIR' if 'DIR' in valid_modes else 'REL')
        else:
            return self.record_error("007", f"Operando no reconocido en {mnemonic}", line, col)

        # Verificar que el modo determinado exista para este mnemónico
        if mode not in valid_modes:
            if mode == 'IMM':
                return self.record_error("007", f"{mnemonic} no soporta direccionamiento inmediato", line, col)
            return self.record_error("006", f"Modo {mode} no soportado por {mnemonic}", line, col)

        opcode = valid_modes[mode]
        opcode_len = len(opcode) // 2

        # Determinar tamaño del operando en bytes y validar magnitud (Error 007)
        if mode == 'IMM':
            imm_bytes = 2 if mnemonic in IMM_16_MNEMONICS else 1
            if not op['is_symbol']:
                max_val = 0xFFFF if imm_bytes == 2 else 0xFF
                if op['value'] < 0 or op['value'] > max_val or (imm_bytes == 1 and op.get('hex_len', 0) > 2):
                    return self.record_error("007", f"Magnitud errónea en {mnemonic} {op['raw']}", line, col)
            operand_len = imm_bytes

        elif mode in ('DIR', 'REL') or mode.startswith('IND,'):
            if not op.get('is_symbol', False) and op.get('value') is not None:
                if op['value'] < 0 or op['value'] > 0xFF or op.get('hex_len', 0) > 2:
                    return self.record_error("007", f"Magnitud errónea para {mode}: {op['raw']}", line, col)
            operand_len = 1

        elif mode == 'EXT':
            if not op.get('is_symbol', False) and op.get('value') is not None:
                if op['value'] < 0 or op['value'] > 0xFFFF or op.get('hex_len', 0) > 4:
                    return self.record_error("007", f"Magnitud errónea para EXT: {op['raw']}", line, col)
            operand_len = 2
        else:
            operand_len = 0

        total_size = opcode_len + operand_len
        if self.start_address is None:
            self.start_address = inst_addr
        self.current_address += total_size

        return InstructionNode(
            mnemonic, mode, operands, opcode, line, col, size=total_size, address=inst_addr
        )

    def resolve_second_pass(self, ast):
        """
        Pasada 2:
        Recorre todos los nodos del AST para resolver símbolos (constantes, variables, etiquetas),
        verificar magnitudes de símbolos EQU y calcular desplazamientos de saltos relativos.
        Si detecta un error semántico (001, 002, 003, 007, 008), reemplaza el nodo por un ErrorNode.
        """
        resolved_ast = []

        for node in ast:
            if not isinstance(node, InstructionNode):
                resolved_ast.append(node)
                continue

            mnemonic = node.mnemonic
            mode = node.addressing_mode
            line = node.line
            col = node.column
            inst_addr = node.address
            next_addr = inst_addr + node.size

            opcode_bytes = [int(node.opcode[i:i + 2], 16) for i in range(0, len(node.opcode), 2)]
            operand_bytes = []
            error_node = None

            # 1. Instrucciones Inherentes (INH)
            if mode == 'INH':
                node.opcode_bytes = opcode_bytes
                node.operand_bytes = []
                resolved_ast.append(node)
                continue

            # 2. Instrucciones BCLR / BSET (2 operandos: dir/offset, máscara)
            if mnemonic in BIT_2OP_MNEMONICS:
                op_addr, op_mask = node.operands[0], node.operands[1]

                # Resolver primer operando (dirección directa o desplazamiento indexado)
                if op_addr.get('is_symbol'):
                    sym = op_addr['symbol']
                    if sym not in self.symbols:
                        error_node = self.record_error("002", sym, line, col)
                    else:
                        addr_val = self.symbols[sym]
                else:
                    addr_val = op_addr['value']

                if not error_node:
                    if addr_val < 0 or addr_val > 0xFF or op_addr.get('hex_len', 0) > 2:
                        error_node = self.record_error("007", op_addr['raw'], line, col)

                # Resolver segundo operando (máscara de 8 bits)
                if not error_node:
                    if op_mask.get('is_symbol'):
                        sym = op_mask['symbol']
                        if sym not in self.symbols:
                            err_code = "001" if op_mask['type'] == 'IMMEDIATE' else "002"
                            error_node = self.record_error(err_code, sym, line, col)
                        else:
                            mask_val = self.symbols[sym]
                    else:
                        mask_val = op_mask['value']

                if not error_node:
                    if mask_val < 0 or mask_val > 0xFF or op_mask.get('hex_len', 0) > 2:
                        error_node = self.record_error("007", op_mask['raw'], line, col)
                    else:
                        operand_bytes = [addr_val & 0xFF, mask_val & 0xFF]

            # 3. Instrucciones BRCLR / BRSET (3 operandos: dir/offset, máscara, etiqueta_salto)
            elif mnemonic in BIT_3OP_MNEMONICS:
                op_addr, op_mask, op_target = node.operands[0], node.operands[1], node.operands[2]

                # Primer operando (dirección/offset 1 byte)
                if op_addr.get('is_symbol'):
                    sym = op_addr['symbol']
                    if sym not in self.symbols:
                        error_node = self.record_error("002", sym, line, col)
                    else:
                        addr_val = self.symbols[sym]
                else:
                    addr_val = op_addr['value']

                if not error_node and (addr_val < 0 or addr_val > 0xFF or op_addr.get('hex_len', 0) > 2):
                    error_node = self.record_error("007", op_addr['raw'], line, col)

                # Segundo operando (máscara 1 byte)
                if not error_node:
                    if op_mask.get('is_symbol'):
                        sym = op_mask['symbol']
                        if sym not in self.symbols:
                            err_code = "001" if op_mask['type'] == 'IMMEDIATE' else "002"
                            error_node = self.record_error(err_code, sym, line, col)
                        else:
                            mask_val = self.symbols[sym]
                    else:
                        mask_val = op_mask['value']

                if not error_node and (mask_val < 0 or mask_val > 0xFF or op_mask.get('hex_len', 0) > 2):
                    error_node = self.record_error("007", op_mask['raw'], line, col)

                # Tercer operando (etiqueta de salto relativo)
                if not error_node:
                    if op_target.get('is_symbol'):
                        lbl = op_target['symbol']
                        if lbl in self.labels:
                            target_addr = self.labels[lbl]
                        elif lbl in self.symbols:
                            target_addr = self.symbols[lbl]
                        else:
                            error_node = self.record_error("003", lbl, line, col)
                    else:
                        target_addr = op_target['value']

                if not error_node:
                    offset = target_addr - next_addr
                    if offset < -128 or offset > 127:
                        error_node = self.record_error("008", f"Salto de {offset} bytes hacia {op_target['raw']}", line, col)
                    else:
                        operand_bytes = [addr_val & 0xFF, mask_val & 0xFF, offset & 0xFF]

            # 4. Instrucciones estándar de 1 operando
            else:
                op = node.operands[0]

                # Resolver valor numérico o símbolo
                if op.get('is_symbol'):
                    sym = op['symbol']
                    if mode == 'IMM':
                        # Error 001: Constante inexistente (#CONSTANTE)
                        if sym not in self.symbols:
                            error_node = self.record_error("001", sym, line, col)
                        else:
                            val = self.symbols[sym]
                    elif mode == 'REL' or mnemonic in ('JMP', 'JSR'):
                        # Error 003: Etiqueta inexistente (BEQ ETIQUETA / JMP ETIQUETA)
                        if sym in self.labels:
                            val = self.labels[sym]
                        elif sym in self.symbols:
                            val = self.symbols[sym]
                        else:
                            error_node = self.record_error("003", sym, line, col)
                    else:
                        # Error 002: Variable inexistente (LDAA VARIABLE)
                        if sym in self.symbols:
                            val = self.symbols[sym]
                        elif sym in self.labels:
                            val = self.labels[sym]
                        else:
                            error_node = self.record_error("002", sym, line, col)
                else:
                    val = op['value']

                # Validar rangos y construir bytes del operando según el modo
                if not error_node:
                    if mode == 'IMM':
                        if mnemonic in IMM_16_MNEMONICS:
                            if val < 0 or val > 0xFFFF:
                                error_node = self.record_error("007", op['raw'], line, col)
                            else:
                                operand_bytes = [(val >> 8) & 0xFF, val & 0xFF]
                        else:
                            if val < 0 or val > 0xFF:
                                error_node = self.record_error("007", op['raw'], line, col)
                            else:
                                operand_bytes = [val & 0xFF]

                    elif mode == 'DIR' or mode.startswith('IND,'):
                        if val < 0 or val > 0xFF:
                            error_node = self.record_error("007", op['raw'], line, col)
                        else:
                            operand_bytes = [val & 0xFF]

                    elif mode == 'EXT':
                        if val < 0 or val > 0xFFFF:
                            error_node = self.record_error("007", op['raw'], line, col)
                        else:
                            operand_bytes = [(val >> 8) & 0xFF, val & 0xFF]

                    elif mode == 'REL':
                        # Si el operando se dio como etiqueta/dirección, calcular desplazamiento relativo
                        offset = val - next_addr
                        if offset < -128 or offset > 127:
                            error_node = self.record_error(
                                "008", f"Desplazamiento {offset} fuera de [-128, +127]", line, col
                            )
                        else:
                            operand_bytes = [offset & 0xFF]

            if error_node:
                error_node.address = inst_addr
                error_node.size = node.size
                resolved_ast.append(error_node)
            else:
                node.opcode_bytes = opcode_bytes
                node.operand_bytes = operand_bytes
                resolved_ast.append(node)

        return resolved_ast

    def parse_line(self):
        """Procesa una línea completa del código fuente durante la Pasada 1."""
        nodes = []
        self.skip_empty_tokens()
        if not self.current_token or self.current_token.type == TokenType.EOF:
            return nodes

        tok = self.current_token
        next_tok = self.peek_token(1)

        # Caso A: Declaración de constante/variable con EQU (ej. V1 EQU $1032)
        if (
            tok.type in (TokenType.MNEMONIC, TokenType.LABEL_DEF)
            and next_tok is not None
            and (
                (next_tok.type == TokenType.DIRECTIVE and next_tok.value == 'EQU')
                or next_tok.type == TokenType.EQUALS
            )
        ):
            symbol_name = tok.value
            line, col = tok.line, tok.column
            self.advance()  # Consumir nombre del símbolo
            nodes.append(self.parse_equ_directive(symbol_name, line, col))
            return nodes

        # Caso B: Definición explícita de etiqueta con ':' (ej. INICIO:)
        if tok.type == TokenType.LABEL_DEF:
            label_name = tok.value
            lbl_node = LabelNode(label_name, tok.line, tok.column, address=self.current_address)
            self.labels[label_name] = self.current_address
            nodes.append(lbl_node)
            if self.verbose:
                print(f"  Etiqueta registrada: {label_name} -> ${self.current_address:04X}")
            self.advance()

            # Si después de 'ETIQUETA:' en la misma línea hay una instrucción o directiva, procesarla
            if not self.current_token or self.current_token.type in (TokenType.NEWLINE, TokenType.COMMENT, TokenType.EOF):
                self.skip_to_end_of_line()
                return nodes
            tok = self.current_token

        # Caso C: Identificador en la columna 1 sin ':' (Etiqueta estándar Motorola o Error 009)
        elif tok.type == TokenType.MNEMONIC and tok.column == 1:
            if tok.value in self.instruction_db:
                # Es un mnemónico real escrito en la columna 1 -> Error 009
                nodes.append(self.parse_instruction())
                return nodes
            else:
                # Es una etiqueta definida en el margen izquierdo (ej. INICIO, CICLO, SALTO1)
                label_name = tok.value
                lbl_node = LabelNode(label_name, tok.line, tok.column, address=self.current_address)
                self.labels[label_name] = self.current_address
                nodes.append(lbl_node)
                if self.verbose:
                    print(f"  Etiqueta en margen: {label_name} -> ${self.current_address:04X}")
                self.advance()

                if not self.current_token or self.current_token.type in (TokenType.NEWLINE, TokenType.COMMENT, TokenType.EOF):
                    self.skip_to_end_of_line()
                    return nodes
                tok = self.current_token

        # Caso D: Directiva de ensamblador (ORG, EQU, FCB, END)
        if tok.type == TokenType.DIRECTIVE:
            if tok.column == 1:
                err = self.record_error("009", tok.value, tok.line, tok.column)
                self.skip_to_end_of_line()
                nodes.append(err)
                return nodes
            nodes.append(self.parse_directive())
            return nodes

        # Caso E: Instrucción del MC68HC11 (o mnemónico desconocido)
        if tok.type in (TokenType.MNEMONIC, TokenType.REGISTER):
            nodes.append(self.parse_instruction())
            return nodes

        # Caso F: Token inesperado al inicio de instrucción
        err = self.record_error("004", tok.value, tok.line, tok.column)
        self.skip_to_end_of_line()
        nodes.append(err)
        return nodes

    def parse(self):
        """Ejecuta las 2 pasadas del ensamblador y devuelve el AST final."""
        ast_pass1 = []
        if self.verbose:
            print("=== INICIANDO PASADA 1 (ANÁLISIS SINTÁCTICO Y TABLA DE SÍMBOLOS) ===")

        last_line = 1
        while self.current_token and self.current_token.type != TokenType.EOF:
            last_line = self.current_token.line
            nodes = self.parse_line()
            ast_pass1.extend(nodes)
            if self.found_end:
                break

        # Verificar Error 010: NO SE ENCUENTRA END
        if not self.found_end:
            eof_line = self.current_token.line if self.current_token else last_line
            err_end = self.record_error("010", "Falta directiva END al final del archivo", eof_line, 1)
            ast_pass1.append(err_end)

        if self.verbose:
            print("=== INICIANDO PASADA 2 (RESOLUCIÓN DE SÍMBOLOS Y SALTOS RELATIVOS) ===")

        ast_final = self.resolve_second_pass(ast_pass1)
        self.errors.sort(key=lambda e: (e.line, e.column))

        if self.verbose:
            print("=== ANÁLISIS COMPLETADO ===")
            print(f"  ✓ Nodos en AST       : {len(ast_final)}")
            print(f"  ✓ Etiquetas definidas: { {k: f'${v:04X}' for k, v in self.labels.items()} }")
            print(f"  ✓ Símbolos EQU       : { {k: f'${v:04X}' for k, v in self.symbols.items()} }")
            print(f"  ✓ Errores detectados : {len(self.errors)}")

        return ast_final
