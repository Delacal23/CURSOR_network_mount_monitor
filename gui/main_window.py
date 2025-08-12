from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QLineEdit, QHBoxLayout, QSpinBox, QHeaderView, QComboBox, QProgressBar, QGroupBox, QFileDialog)
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtCore import QTimer
from core.ssh_client import SSHClient
from core.diagnostics import Diagnostics
import time
import sys
import json
from pathlib import Path
import os
import getpass
import platform
import hashlib
from base64 import b64encode, b64decode

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Diagnóstico de Montajes de Red Linux")
        self.setGeometry(100, 100, 1400, 700)
        self.init_ui()
        self.ssh_client = None
        self.diagnostics = None
        self.mounts_to_process = []
        self.current_mount_index = 0
        self.all_results = []

    def init_ui(self):
        central_widget = QWidget()
        layout = QVBoxLayout()
        
        # Campos de conexión
        conn_layout = QHBoxLayout()
        self.host_input = QLineEdit()
        self.host_input.setPlaceholderText("Host")
        self.user_input = QLineEdit()
        self.user_input.setPlaceholderText("Usuario")
        self.pass_input = QLineEdit()
        self.pass_input.setPlaceholderText("Contraseña")
        self.pass_input.setEchoMode(QLineEdit.Password)

        # Libreta de direcciones (opcional)
        self.address_book = QComboBox()
        self.address_book.setEditable(False)
        self.address_book.addItem("Sin libreta (introducir manualmente)", userData=None)
        # Persistencia JSON en la raíz del proyecto (junto a main.py)
        app_root = Path(__file__).resolve().parents[1]
        self.address_book_path = str(app_root / "address_book.json")
        # Lista de diccionarios persistentes: {name, host, user, password_enc}
        self.saved_hosts = []
        self.load_address_book()
        self.address_book.currentIndexChanged.connect(self.on_address_book_changed)

        # Campos y botones para gestionar la libreta
        self.entry_name_input = QLineEdit()
        self.entry_name_input.setPlaceholderText("Nombre entrada")
        self.save_entry_button = QPushButton("Guardar en libreta")
        self.delete_entry_button = QPushButton("Eliminar")
        self.save_entry_button.clicked.connect(self.on_save_entry)
        self.delete_entry_button.clicked.connect(self.on_delete_entry)
        
        conn_layout.addWidget(QLabel("Host:"))
        conn_layout.addWidget(self.host_input)
        conn_layout.addWidget(QLabel("Usuario:"))
        conn_layout.addWidget(self.user_input)
        conn_layout.addWidget(QLabel("Contraseña:"))
        conn_layout.addWidget(self.pass_input)
        conn_layout.addWidget(QLabel("Libreta:"))
        conn_layout.addWidget(self.address_book)
        conn_layout.addWidget(QLabel("Nombre:"))
        conn_layout.addWidget(self.entry_name_input)
        conn_layout.addWidget(self.save_entry_button)
        conn_layout.addWidget(self.delete_entry_button)
        layout.addLayout(conn_layout)
        
        # Botón y barra de progreso
        progress_layout = QHBoxLayout()
        self.info_label = QLabel("Introduce los datos de conexión y pulsa Diagnosticar.")
        self.diagnose_button = QPushButton("Diagnosticar")
        self.diagnose_button.clicked.connect(self.start_diagnosis)
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_label = QLabel("")
        self.progress_label.setVisible(False)
        
        progress_layout.addWidget(self.info_label)
        progress_layout.addWidget(self.diagnose_button)
        progress_layout.addWidget(self.progress_bar)
        progress_layout.addWidget(self.progress_label)
        layout.addLayout(progress_layout)

        # Controles de filtro y exportación
        controls_layout = QHBoxLayout()
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("Filtrar texto (todas las columnas)")
        self.filter_input.textChanged.connect(self.apply_filters_and_render)

        self.alert_filter = QComboBox()
        self.alert_filter.addItems(["Todas las alertas", "OK", "ALERTA", "DESCONECTADO", "ERROR"])
        self.alert_filter.currentIndexChanged.connect(self.apply_filters_and_render)

        self.state_filter = QComboBox()
        self.state_filter.addItems(["Todos los estados", "Montado", "No montado", "ERROR"])
        self.state_filter.currentIndexChanged.connect(self.apply_filters_and_render)

        self.export_csv_button = QPushButton("Exportar CSV")
        self.export_json_button = QPushButton("Exportar JSON")
        self.export_csv_button.clicked.connect(self.export_csv)
        self.export_json_button.clicked.connect(self.export_json)

        controls_layout.addWidget(QLabel("Filtro:"))
        controls_layout.addWidget(self.filter_input)
        controls_layout.addWidget(QLabel("Alerta:"))
        controls_layout.addWidget(self.alert_filter)
        controls_layout.addWidget(QLabel("Estado:"))
        controls_layout.addWidget(self.state_filter)
        controls_layout.addStretch(1)
        controls_layout.addWidget(self.export_csv_button)
        controls_layout.addWidget(self.export_json_button)
        layout.addLayout(controls_layout)
        
        # Tabla con 7 columnas (sin Latencia)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "Punto de Montaje", "Tipo", "Destino de Red", "Estado",
            "Espacio Oculto (Local)", "Espacio Ocupado (Montaje)",
            "Alerta"
        ])
        
        font = QFont()
        font.setPointSize(11)
        self.table.setFont(font)
        self.table.horizontalHeader().setFont(font)
        
        # Ajuste de columnas
        header = self.table.horizontalHeader()
        for i in range(self.table.columnCount() - 1):
            header.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(self.table.columnCount() - 1, QHeaderView.Stretch)
        
        # Permitir ordenar y filtrar
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().sectionClicked.connect(self.sort_table)
        
        layout.addWidget(self.table)
        central_widget.setLayout(layout)
        self.setCentralWidget(central_widget)
        
        # Timer para procesamiento asíncrono
        self.process_timer = QTimer()
        self.process_timer.timeout.connect(self.process_next_mount)

    def start_diagnosis(self):
        host = self.host_input.text().strip()
        user = self.user_input.text().strip()
        password = self.pass_input.text().strip()
        # Si el usuario eligió una entrada de libreta y no escribió la contraseña, usar el secreto interno
        if not password and self.address_book.currentIndex() > 0:
            # Buscar el secreto según el nombre
            data = self.address_book.itemData(self.address_book.currentIndex())
            sel_name = data.get("name") if data else None
            if sel_name:
                for entry in self.saved_hosts:
                    if entry.get("name") == sel_name:
                        enc = entry.get("password_enc", "")
                        password = self.decrypt_password(enc)
                        break
        
        if not host or not user or not password:
            self.info_label.setText("Por favor, completa todos los campos de conexión.")
            return
        
        self.info_label.setText("Conectando...")
        self.diagnose_button.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_label.setVisible(True)
        QApplication.processEvents()
        
        try:
            # Conectar SSH
            self.ssh_client = SSHClient(host, user, password)
            self.ssh_client.connect()
            self.diagnostics = Diagnostics(self.ssh_client)
            
            # Debug: Verificar que la conexión funciona
            test_output, test_error = self.ssh_client.run_command("echo 'Conexión SSH OK'")
            print(f"Test SSH: {test_output.strip()}")
            
            # Obtener lista de montajes a procesar
            from utils.helpers import parse_fstab_entries
            self.mounts_to_process = parse_fstab_entries(self.ssh_client)
            
            print(f"Montajes encontrados: {len(self.mounts_to_process)}")
            
            if not self.mounts_to_process:
                self.info_label.setText("No se encontraron montajes de red.")
                self.reset_ui()
                return
            
            # Inicializar progreso
            self.current_mount_index = 0
            self.all_results = []
            self.table.setRowCount(0)
            self.progress_bar.setMaximum(len(self.mounts_to_process))
            self.progress_bar.setValue(0)
            self.progress_label.setText(f"0/{len(self.mounts_to_process)}")
            
            # Iniciar procesamiento
            self.process_timer.start(100)  # Procesar cada 100ms
            
        except Exception as e:
            print(f"Error en start_diagnosis: {e}")
            self.info_label.setText(f"Error de conexión: {str(e)}")
            self.reset_ui()

    def on_address_book_changed(self, index):
        data = self.address_book.itemData(index)
        if not data:
            return
        # Rellenar host/usuario; NO exponer la contraseña
        self.host_input.setText(data.get("host", ""))
        self.user_input.setText(data.get("user", ""))
        self.pass_input.setText("")

    def add_address_book_entry(self, name, host, user, password):
        enc = self.encrypt_password(password)
        entry = {"name": name, "host": host, "user": user, "password_enc": enc}
        self.saved_hosts.append(entry)
        # userData con password en claro solo para autocompletar campos
        self.address_book.addItem(name, userData={"name": name, "host": host, "user": user, "password": password})

    def refresh_address_book_combobox(self):
        current_data = self.address_book.itemData(self.address_book.currentIndex())
        self.address_book.blockSignals(True)
        self.address_book.clear()
        self.address_book.addItem("Sin libreta (introducir manualmente)", userData=None)
        for entry in self.saved_hosts:
            name = entry.get("name", "")
            host = entry.get("host", "")
            user = entry.get("user", "")
            self.address_book.addItem(name, userData={"name": name, "host": host, "user": user})
        # Reseleccionar si posible
        if current_data:
            name = current_data.get("name")
            for i in range(self.address_book.count()):
                data = self.address_book.itemData(i)
                if data and data.get("name") == name:
                    self.address_book.setCurrentIndex(i)
                    break
        self.address_book.blockSignals(False)

    def load_address_book(self):
        try:
            path = Path(self.address_book_path)
            if path.exists():
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        sanitized = []
                        for e in data:
                            if not isinstance(e, dict):
                                continue
                            name = str(e.get("name", "")).strip()
                            host = str(e.get("host", "")).strip()
                            user = str(e.get("user", "")).strip()
                            if "password_enc" in e:
                                password_enc = str(e.get("password_enc", ""))
                            else:
                                # Backward-compat: migrar campo plano a cifrado en memoria
                                legacy_plain = str(e.get("password", ""))
                                password_enc = self.encrypt_password(legacy_plain) if legacy_plain else ""
                            sanitized.append({
                                "name": name,
                                "host": host,
                                "user": user,
                                "password_enc": password_enc,
                            })
                        self.saved_hosts = sanitized
                        # Poblar combobox
                        self.refresh_address_book_combobox()
        except Exception:
            # Ignorar errores de carga para no bloquear la UI
            self.saved_hosts = []

    def save_address_book(self):
        try:
            with open(self.address_book_path, "w", encoding="utf-8") as f:
                json.dump(self.saved_hosts, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def on_save_entry(self):
        name = self.entry_name_input.text().strip()
        host = self.host_input.text().strip()
        user = self.user_input.text().strip()
        password = self.pass_input.text()
        if not name or not host or not user or not password:
            self.info_label.setText("Completa Nombre/Host/Usuario/Contraseña para guardar.")
            return
        # Si existe, actualizar; si no, añadir
        updated = False
        for entry in self.saved_hosts:
            if entry.get("name") == name:
                entry.update({"host": host, "user": user, "password_enc": self.encrypt_password(password)})
                updated = True
                break
        if not updated:
            self.saved_hosts.append({"name": name, "host": host, "user": user, "password_enc": self.encrypt_password(password)})
        self.save_address_book()
        self.refresh_address_book_combobox()
        # Seleccionar la entrada recién guardada
        for i in range(self.address_book.count()):
            data = self.address_book.itemData(i)
            if data and data.get("name") == name:
                self.address_book.setCurrentIndex(i)
                break
        self.info_label.setText("Entrada guardada en la libreta.")

    def on_delete_entry(self):
        index = self.address_book.currentIndex()
        data = self.address_book.itemData(index)
        if not data:
            return
        name = data.get("name")
        self.saved_hosts = [e for e in self.saved_hosts if e.get("name") != name]
        self.save_address_book()
        self.refresh_address_book_combobox()
        self.address_book.setCurrentIndex(0)
        self.info_label.setText("Entrada eliminada de la libreta.")

    # ===== Cifrado simple (XOR con clave derivada del usuario/máquina) =====
    def _derive_key(self) -> bytes:
        user = getpass.getuser()
        node = platform.node() or os.getenv("COMPUTERNAME", "")
        secret = "NMMon-key-v1"
        raw = f"{user}|{node}|{secret}".encode("utf-8")
        return hashlib.sha256(raw).digest()

    def encrypt_password(self, plain: str) -> str:
        if not plain:
            return ""
        key = self._derive_key()
        data = plain.encode("utf-8")
        xored = bytes(b ^ key[i % len(key)] for i, b in enumerate(data))
        return "xor:" + b64encode(xored).decode("ascii")

    def decrypt_password(self, enc: str) -> str:
        if not enc:
            return ""
        if enc.startswith("xor:"):
            enc_b64 = enc[4:]
            try:
                raw = b64decode(enc_b64.encode("ascii"))
                key = self._derive_key()
                data = bytes(b ^ key[i % len(key)] for i, b in enumerate(raw))
                return data.decode("utf-8", errors="ignore")
            except Exception:
                return ""
        # Por compatibilidad si estuviera en claro
        return enc

    def process_next_mount(self):
        if self.current_mount_index >= len(self.mounts_to_process):
            # Terminado
            self.process_timer.stop()
            self.info_label.setText(f"Diagnóstico completado. {len(self.all_results)} montajes analizados.")
            self.reset_ui()
            return
        
        try:
            # Procesar montaje actual
            entry = self.mounts_to_process[self.current_mount_index]
            result = self.diagnostics.diagnose_single_mount(entry)
            
            # Añadir a resultados
            self.all_results.append(result)
            
            # Actualizar tabla según filtros
            self.apply_filters_and_render()
            
            # Actualizar progreso
            self.current_mount_index += 1
            self.progress_bar.setValue(self.current_mount_index)
            self.progress_label.setText(f"{self.current_mount_index}/{len(self.mounts_to_process)}")
            
        except Exception as e:
            # Error en este montaje, continuar con el siguiente
            try:
                entry = self.mounts_to_process[self.current_mount_index]
                error_result = [
                    entry.get('mountpoint', 'ERROR'),
                    entry.get('type', 'ERROR'),
                    entry.get('device', 'ERROR'),
                    'ERROR',
                    '-',
                    '-',
                    'ERROR'
                ]
            except:
                error_result = ['ERROR', 'ERROR', 'ERROR', 'ERROR', '-', '-', 'ERROR', 'ERROR']
            
            self.all_results.append(error_result)
            self.apply_filters_and_render()
            self.current_mount_index += 1
            self.progress_bar.setValue(self.current_mount_index)
            self.progress_label.setText(f"{self.current_mount_index}/{len(self.mounts_to_process)}")

    def add_mount_to_table(self, result_row):
        if not result_row or len(result_row) != 7:
            return
        
        # Evitar que la tabla se reordene mientras rellenamos la fila
        sorting_was_enabled = self.table.isSortingEnabled()
        if sorting_was_enabled:
            self.table.setSortingEnabled(False)

        row_pos = self.table.rowCount()
        self.table.insertRow(row_pos)
        
        # Extraer datos y sanitizar
        def _safe(value):
            try:
                text = str(value).strip()
                return text if text else "-"
            except Exception:
                return "-"

        mountpoint = _safe(result_row[0])
        tipo = _safe(result_row[1])
        destino = _safe(result_row[2])
        estado = _safe(result_row[3])
        espacio_oculto = _safe(result_row[4])
        espacio_montaje = _safe(result_row[5])
        alerta = _safe(result_row[6])
        # sin latencia
        
        # Crear items de tabla
        items = [
            QTableWidgetItem(mountpoint),
            QTableWidgetItem(tipo),
            QTableWidgetItem(destino),
            QTableWidgetItem(estado),
            QTableWidgetItem(espacio_oculto),
            QTableWidgetItem(espacio_montaje),
            QTableWidgetItem(alerta)
        ]
        
        # Aplicar formato según alerta
        if alerta == "ALERTA":
            display = "⚠️ ALERTA"
            color = QColor(255, 220, 220)
        elif alerta == "OK":
            display = "✅ OK"
            color = QColor(220, 255, 220)
        elif alerta == "DESCONECTADO":
            display = "❌ DESCONECTADO"
            color = QColor(220, 220, 220)
        else:
            display = alerta
            color = QColor(255, 255, 255)
        
        items[6].setText(display)
        items[6].setBackground(color)
        
        # Aplicar colores de fondo para filas con alerta
        if alerta == "ALERTA":
            for item in items:
                item.setBackground(QColor(255, 240, 200))
        
        # Añadir items a la tabla
        for col, item in enumerate(items):
            self.table.setItem(row_pos, col, item)

        # Rehabilitar ordenación si estaba activa
        if sorting_was_enabled:
            self.table.setSortingEnabled(True)

        # Refrescar UI para asegurar render inmediato de la fila
        QApplication.processEvents()

    def sort_table(self, logical_index):
        """Ordenar tabla por columna"""
        self.table.sortItems(logical_index)

    def reset_ui(self):
        self.diagnose_button.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.progress_label.setVisible(False)
        if self.ssh_client:
            try:
                self.ssh_client.close()
            except:
                pass
        self.ssh_client = None
        self.diagnostics = None

    # ---------- Filtros y exportación ----------
    def matches_filters(self, row):
        """row: lista de 7 strings"""
        try:
            text_filter = self.filter_input.text().strip().lower()
            alert_sel = self.alert_filter.currentText()
            state_sel = self.state_filter.currentText()

            # Filtro por texto
            if text_filter:
                joined = " ".join((str(v or "") for v in row)).lower()
                if text_filter not in joined:
                    return False

            # Filtro por alerta (col 6)
            alerta = str(row[6]).strip().upper()
            if alert_sel != "Todas las alertas":
                if alert_sel.upper() != alerta:
                    return False

            # Filtro por estado (col 3)
            estado = str(row[3]).strip()
            if state_sel == "Montado" and estado != "Montado":
                return False
            if state_sel == "No montado" and estado != "No montado":
                return False
            if state_sel == "ERROR" and estado != "ERROR":
                return False

            return True
        except Exception:
            return True

    def apply_filters_and_render(self):
        filtered = [r for r in self.all_results if isinstance(r, (list, tuple)) and len(r) == 7 and self.matches_filters(r)]
        self.render_table_from_results(filtered)

    def render_table_from_results(self, results_rows):
        sorting_was_enabled = self.table.isSortingEnabled()
        if sorting_was_enabled:
            self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        for row in results_rows:
            self.add_mount_to_table(row)
        if sorting_was_enabled:
            self.table.setSortingEnabled(True)
        QApplication.processEvents()

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar CSV", "diagnostico.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            headers = [self.table.horizontalHeaderItem(i).text() for i in range(self.table.columnCount())]
            lines = []
            # Cabecera
            lines.append(",".join([self._csv_escape(h) for h in headers]))
            # Filas visibles actuales
            for r in range(self.table.rowCount()):
                cols = []
                for c in range(self.table.columnCount()):
                    item = self.table.item(r, c)
                    cols.append(self._csv_escape(item.text() if item else ""))
                lines.append(",".join(cols))
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            self.info_label.setText(f"Exportado CSV: {path}")
        except Exception as e:
            self.info_label.setText(f"Error exportando CSV: {e}")

    def _csv_escape(self, text):
        t = str(text or "")
        if any(ch in t for ch in [',', '"', '\n', '\r']):
            t = '"' + t.replace('"', '""') + '"'
        return t

    def export_json(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar JSON", "diagnostico.json", "JSON (*.json)")
        if not path:
            return
        try:
            headers = [self.table.horizontalHeaderItem(i).text() for i in range(self.table.columnCount())]
            data = []
            for r in range(self.table.rowCount()):
                obj = {}
                for c in range(self.table.columnCount()):
                    item = self.table.item(r, c)
                    obj[headers[c]] = item.text() if item else ""
                data.append(obj)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self.info_label.setText(f"Exportado JSON: {path}")
        except Exception as e:
            self.info_label.setText(f"Error exportando JSON: {e}")

def run_app():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())