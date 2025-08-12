import sys
import subprocess
import pkg_resources

REQUIREMENTS_FILE = 'requirements.txt'
OFFLINE_DIR = 'Requirements_offline'


def check_and_install_requirements():
    # Leer requirements.txt
    with open(REQUIREMENTS_FILE) as f:
        required = [line.strip().split('==')[0] for line in f if line.strip() and not line.startswith('#')]
    # Comprobar si están instalados
    installed = {pkg.key for pkg in pkg_resources.working_set}
    missing = [pkg for pkg in required if pkg.lower() not in installed]
    if missing:
        try:
            from PyQt5.QtWidgets import QApplication, QMessageBox
            app = QApplication(sys.argv)
            msg = QMessageBox()
            msg.setIcon(QMessageBox.Information)
            msg.setWindowTitle('Dependencias')
            msg.setText('Instalando dependencias faltantes...')
            msg.setStandardButtons(QMessageBox.NoButton)
            msg.show()
            app.processEvents()
            subprocess.check_call([
                sys.executable, '-m', 'pip', 'install', '--no-index', f'--find-links={OFFLINE_DIR}', '-r', REQUIREMENTS_FILE
            ])
            msg.close()
        except ImportError:
            print('Instalando dependencias faltantes (sin interfaz gráfica)...')
            subprocess.check_call([
                sys.executable, '-m', 'pip', 'install', '--no-index', f'--find-links={OFFLINE_DIR}', '-r', REQUIREMENTS_FILE
            ])

check_and_install_requirements()
from gui.main_window import run_app

if __name__ == "__main__":
    run_app()