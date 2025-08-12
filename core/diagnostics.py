import time
from utils.helpers import (
    parse_fstab_entries, get_current_mounts, check_mount_status,
    get_hidden_space, get_mount_space,
    determine_alert_status
)

class Diagnostics:
    def __init__(self, ssh_client):
        self.ssh_client = ssh_client

    def diagnose_single_mount(self, entry):
        """Diagnóstico de un solo punto de montaje con lógica clara"""
        mountpoint = entry['mountpoint']
        tipo = entry['type']
        destino = entry['device']
        
        # 1. Verificar estado de montaje
        is_mounted = check_mount_status(self.ssh_client, mountpoint)
        estado = "Montado" if is_mounted else "No montado"
        
        # 2. Obtener espacio oculto en local
        espacio_oculto = get_hidden_space(self.ssh_client, mountpoint, is_mounted)
        
        # 3. Obtener espacio del montaje (solo si está montado)
        if is_mounted:
            espacio_montaje = get_mount_space(self.ssh_client, mountpoint)
        else:
            espacio_montaje = "-"
        
        # 4. Determinar alerta según lógica especificada
        alerta = determine_alert_status(is_mounted, espacio_oculto)
        
        # Retornar array con 7 elementos exactos (sin latencia)
        return [
            mountpoint,           # 0: Punto de Montaje
            tipo,                 # 1: Tipo
            destino,              # 2: Destino
            estado,               # 3: Estado
            espacio_oculto,       # 4: Espacio Oculto en Local
            espacio_montaje,      # 5: Espacio en el Montaje
            alerta                # 6: Alerta
        ]

    def diagnose_all_mounts(self):
        """Diagnóstico completo de todos los montajes de red"""
        try:
            # Obtener entradas del fstab usando comandos Linux directos
            entries = parse_fstab_entries(self.ssh_client)
            
            if not entries:
                return []
            
            results = []
            for entry in entries:
                try:
                    result = self.diagnose_single_mount(entry)
                    results.append(result)
                except Exception as e:
                    # En caso de error en un montaje específico, continuar
                    error_result = [
                        entry.get('mountpoint', 'ERROR'),
                        entry.get('type', 'ERROR'),
                        entry.get('device', 'ERROR'),
                        'ERROR',
                        '-',
                        '-',
                        'ERROR'
                    ]
                    results.append(error_result)
            
            return results
            
        except Exception as e:
            return []