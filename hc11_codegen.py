from parser import InstructionNode, DirectiveNode, ErrorNode


class CodeGenerator:
    """
    Generador de código objeto para el MC68HC11.
    Produce:
    1. Archivo .S19 en el formato propuesto por el profesor (<DIRECCION> XX0 ... XXF).
    2. Archivo _motorola.S19 en el formato oficial S-Record de Motorola (S1... / S9030000FC)
       compatible con el simulador THRSim11.
    3. Salida con diferenciación de color entre códigos de instrucción (rojo) y operandos (azul).
    """

    def __init__(self, ast, labels=None, symbols=None, verbose=True):
        self.ast = ast
        self.labels = labels or {}
        self.symbols = symbols or {}
        self.verbose = verbose
        self.machine_code = []       # Lista plana de bytes (int)
        self.tagged_bytes = []       # Lista de dicts: {'address': int, 'byte': int, 'role': 'OPCODE'|'OPERAND'}
        self.segments = []           # Lista de segmentos contiguos: [{'start': addr, 'items': [...]}]
        self.default_address = 0x8000
        self.start_address = None
        self.current_address = self.default_address

    def generate(self):
        """Recorre el AST ya resuelto y construye los segmentos de bytes de código máquina."""
        if self.verbose:
            print("=== GENERANDO CÓDIGO MÁQUINA ===")

        self.current_address = self.default_address
        self.machine_code = []
        self.tagged_bytes = []
        self.segments = []
        current_segment = None

        def ensure_segment(addr):
            nonlocal current_segment
            if current_segment is None or (current_segment['start'] + len(current_segment['items']) != addr):
                current_segment = {'start': addr, 'items': []}
                self.segments.append(current_segment)

        for node in self.ast:
            if isinstance(node, DirectiveNode):
                if node.directive == 'ORG' and node.address is not None:
                    self.current_address = node.address
                    if self.start_address is None:
                        self.start_address = node.address
                    current_segment = None
                    if self.verbose:
                        print(f"  ORG establece dirección: ${self.current_address:04X}")

                elif node.directive == 'FCB' and node.data_bytes:
                    addr = node.address if node.address is not None else self.current_address
                    if self.start_address is None:
                        self.start_address = addr
                    ensure_segment(addr)
                    for b in node.data_bytes:
                        item = {'address': addr, 'byte': b & 0xFF, 'role': 'OPERAND'}
                        current_segment['items'].append(item)
                        self.tagged_bytes.append(item)
                        self.machine_code.append(b & 0xFF)
                        addr += 1
                    self.current_address = addr

            elif isinstance(node, InstructionNode):
                addr = node.address if node.address is not None else self.current_address
                if self.start_address is None:
                    self.start_address = addr
                ensure_segment(addr)

                all_bytes = node.opcode_bytes + node.operand_bytes
                if self.verbose:
                    hex_str = ' '.join(f"{b:02X}" for b in all_bytes)
                    print(f"  {node.mnemonic:<6} ({node.addressing_mode:<5}): [{hex_str}] en ${addr:04X}")

                for b in node.opcode_bytes:
                    item = {'address': addr, 'byte': b & 0xFF, 'role': 'OPCODE'}
                    current_segment['items'].append(item)
                    self.tagged_bytes.append(item)
                    self.machine_code.append(b & 0xFF)
                    addr += 1

                for b in node.operand_bytes:
                    item = {'address': addr, 'byte': b & 0xFF, 'role': 'OPERAND'}
                    current_segment['items'].append(item)
                    self.tagged_bytes.append(item)
                    self.machine_code.append(b & 0xFF)
                    addr += 1

                self.current_address = addr

        if self.start_address is None:
            self.start_address = self.default_address

        if self.verbose:
            print(f"✓ Código generado  : {len(self.machine_code)} bytes")
            print(f"✓ Dirección inicial: ${self.start_address:04X}")

        return self.machine_code

    def generate_proposed_s19_lines(self, bytes_per_line=16):
        """
        Genera las líneas del archivo .S19 en el formato propuesto por el profesor (Diapositiva 10):
        <8000> 02 56 33 76 4B CC 26 38 59 AA 26 09 12 49 5D FF
        """
        lines = []
        if not self.segments:
            return lines

        for seg in self.segments:
            items = seg['items']
            base_addr = seg['start']
            for i in range(0, len(items), bytes_per_line):
                chunk = items[i:i + bytes_per_line]
                line_addr = base_addr + i
                bytes_str = ' '.join(f"{item['byte']:02X}" for item in chunk)
                lines.append(f"<{line_addr:04X}> {bytes_str}")
        return lines

    def generate_motorola_s19_records(self, bytes_per_record=32):
        """
        Genera los registros oficiales S19 de Motorola (Diapositiva 13 y Anexo IV):
        Sn aa bbbb cccc...cc dd
        - Cabecera: S1 (datos con dirección de 16 bits) o S9 (fin de fichero)
        - Longitud (aa): 2 (dirección) + N (datos) + 1 (checksum) = N + 3
        - Dirección (bbbb): 2 bytes (big-endian)
        - Datos: hasta 32 bytes (cada uno conserva su etiqueta OPCODE u OPERAND para colorear)
        - Checksum (dd): complemento a 1 de la suma (longitud + dir_alta + dir_baja + datos) & 0xFF
        """
        records = []
        for seg in self.segments:
            items = seg['items']
            base_addr = seg['start']
            for i in range(0, len(items), bytes_per_record):
                chunk = items[i:i + bytes_per_record]
                addr = base_addr + i
                length = len(chunk) + 3
                addr_hi = (addr >> 8) & 0xFF
                addr_lo = addr & 0xFF

                total_sum = length + addr_hi + addr_lo + sum(item['byte'] for item in chunk)
                checksum = (~total_sum) & 0xFF

                plain_data = ''.join(f"{item['byte']:02X}" for item in chunk)
                plain_line = f"S1{length:02X}{addr:04X}{plain_data}{checksum:02X}"

                # Versión con colores ANSI para terminal (Rojo=Opcode, Azul=Operando)
                ansi_data = ''.join(
                    f"\033[31m{item['byte']:02X}\033[0m" if item['role'] == 'OPCODE'
                    else f"\033[34m{item['byte']:02X}\033[0m"
                    for item in chunk
                )
                ansi_line = f"S1{length:02X}{addr:04X}{ansi_data}{checksum:02X}"

                # Versión HTML con colores exactos de la Diapositiva 13
                html_data = ''.join(
                    f'<span class="op">{item["byte"]:02X}</span>' if item['role'] == 'OPCODE'
                    else f'<span class="arg">{item["byte"]:02X}</span>'
                    for item in chunk
                )
                html_line = f'S1{length:02X}{addr:04X}{html_data}{checksum:02X}'

                records.append({
                    'plain': plain_line,
                    'ansi': ansi_line,
                    'html': html_line
                })

        # Registro de cierre oficial S9030000FC
        records.append({
            'plain': 'S9030000FC',
            'ansi': 'S9030000FC',
            'html': 'S9030000FC'
        })
        return records

    def save_s19_file(self, filename, save_motorola=True, mostrar_terminal=True):
        """
        Guarda el archivo .S19 en el formato propuesto (<ADDR> XX XX...)
        y también genera el archivo en el formato oficial de Motorola (_motorola.s19)
        mostrando en terminal la diferenciación de colores (Punto Extra).
        """
        proposed_lines = self.generate_proposed_s19_lines(bytes_per_line=16)
        with open(filename, 'w', encoding='utf-8') as f:
            for line in proposed_lines:
                f.write(line + '\n')

        if self.verbose:
            print(f"✓ Archivo .S19 (formato propuesto) guardado en: {filename}")

        if save_motorola:
            import os
            base, ext = os.path.splitext(filename)
            motorola_path = f"{base}_motorola{ext}"
            records = self.generate_motorola_s19_records(bytes_per_record=32)

            with open(motorola_path, 'w', encoding='utf-8') as f:
                for rec in records:
                    f.write(rec['plain'] + '\n')

            if self.verbose:
                print(f"✓ Archivo .S19 (formato oficial Motorola / THRSim11) guardado en: {motorola_path}")

            if mostrar_terminal:
                print("\n--- CÓDIGO OBJETO FORMATO OFICIAL MOTOROLA (.S19 CON COLORES) ---")
                print("El color \033[31mrojo\033[0m indica un código de instrucción. El color \033[34mazul\033[0m indica operandos.")
                for rec in records:
                    print(rec['ansi'])
