import re
import time
import subprocess

def check_root_disk_space(ssh_client):
    """Verifica el espacio disponible en el disco raíz"""
    try:
        cmd = "df / | tail -1 | awk '{print $5}' | sed 's/%//'"
        output, error = ssh_client.run_command(cmd)
        if error or not output.strip():
            return 100
        usage = int(output.strip())
        return usage
    except:
        return 100

def safe_run_command(ssh_client, command, timeout=10):
    """Ejecuta comando de forma segura.

    - Intenta aplicar timeout si está disponible en el host remoto.
    - Si `timeout` no existe (exit 127), reintenta sin timeout.
    - Devuelve (stdout, stderr). Considera error si el código de salida != 0.
    """
    try:
        # Intentar con timeout (GNU coreutils)
        cmd_with_timeout = f"timeout {timeout} {command}"
        try:
            output, error, exit_status = ssh_client.run_command_ex(cmd_with_timeout)
            # Si timeout no existe en el remoto, suele devolver 127
            if exit_status == 127 or ("timeout" in error.lower() and "not found" in error.lower()):
                output, error, exit_status = ssh_client.run_command_ex(command)
        except AttributeError:
            # Compatibilidad si no existe run_command_ex en el cliente
            output, error = ssh_client.run_command(cmd_with_timeout)
            # No tenemos código de salida; devolver tal cual
            return output, error

        # Señalar error cuando el código de salida es no-cero
        if exit_status != 0 and not error.strip():
            error = f"exit_status={exit_status}"
        return output, error
    except Exception as e:
        return "", str(e)

def parse_fstab_entries(ssh_client):
    """Obtiene entradas de fstab usando comandos Linux directos"""
    try:
        # Primero, ver el contenido completo del fstab para debug
        debug_cmd = "cat /etc/fstab"
        debug_output, debug_error = safe_run_command(ssh_client, debug_cmd)
        print(f"Contenido completo de fstab:")
        print(debug_output)
        if debug_error:
            print(f"Error leyendo fstab: {debug_error}")
        
        # Comando simplificado para obtener montajes de red del fstab (incluye fuse.sshfs)
        cmd = """cat /etc/fstab | grep -v '^#' | grep -E '(nfs|nfs4|cifs|smbfs|sshfs|fuse.sshfs)' | awk '{print $1 "|" $2 "|" $3}'"""
        
        output, error = safe_run_command(ssh_client, cmd)
        print(f"Comando ejecutado: {cmd}")
        print(f"Output del comando: {output}")
        if error:
            print(f"Error en parse_fstab_entries: {error}")
            return []
        
        if not output.strip():
            print("No se encontraron montajes de red en fstab")
            return []
        
        entries = []
        for line in output.strip().split('\n'):
            if line and '|' in line:
                parts = line.split('|')
                if len(parts) >= 3:
                    entries.append({
                        'device': parts[0].strip(),      # Destino (columna 1)
                        'mountpoint': parts[1].strip(),   # Punto de montaje (columna 2)
                        'type': parts[2].strip()          # Tipo (columna 3)
                    })
        
        print(f"Encontrados {len(entries)} montajes de red")
        for entry in entries:
            print(f"  - {entry}")
        return entries
    except Exception as e:
        print(f"Excepción en parse_fstab_entries: {e}")
        return []

def get_current_mounts(ssh_client):
    """Obtiene montajes actuales de red usando df -h -T filtrando por tipo."""
    try:
        # Con -T obtenemos el tipo en la segunda columna
        cmd = (
            "df -h -T | awk 'NR>1 && ($2 ~ /nfs|nfs4|cifs|smbfs|fuse.sshfs/) {"
            "print $7 \"|\" $3 \"|\" $4 \"|\" $5 }'"
        )
        
        output, error = safe_run_command(ssh_client, cmd)
        if error or not output.strip():
            return {}
        
        mounts = {}
        for line in output.strip().split('\n'):
            if line and '|' in line:
                parts = line.split('|')
                if len(parts) >= 4:
                    mountpoint = parts[0].strip()
                    mounts[mountpoint] = {
                        'total': parts[1].strip(),
                        'used': parts[2].strip(),
                        'available': parts[3].strip()
                    }
        return mounts
    except Exception as e:
        return {}

def check_mount_status(ssh_client, mountpoint):
    """Verifica si un punto de montaje está activo de forma robusta."""
    try:
        # 1) Usar mountpoint si existe
        cmd = (
            f"(command -v mountpoint >/dev/null 2>&1 && mountpoint -q '{mountpoint}') "
            f"&& echo MOUNTED || echo NOT"
        )
        output, error = safe_run_command(ssh_client, cmd)
        if output.strip() == "MOUNTED" and not error:
            return True

        # 2) Fallback con findmnt
        cmd = f"findmnt -no TARGET --target '{mountpoint}' 2>/dev/null || true"
        output, error = safe_run_command(ssh_client, cmd)
        if output.strip() == mountpoint and not error:
            return True

        # 3) Último recurso: df
        cmd = f"df -h '{mountpoint}' 2>/dev/null | tail -1"
        output, error = safe_run_command(ssh_client, cmd)
        return output.strip() != "" and error == ""
    except Exception:
        return False

def get_hidden_space(ssh_client, mountpoint, is_mounted):
    """Calcula el espacio local oculto bajo el punto de montaje.

    - Si NO está montado: `du -sh <mountpoint>` directo.
    - Si está montado: intenta montar el FS padre en sólo-lectura en un tmp para inspeccionar
      el directorio original y medir su tamaño. Si no es posible (falta de privilegios), devuelve "-".
    """
    try:
        # Verificar existencia del directorio
        cmd_check = f"test -d '{mountpoint}' && echo EXISTS || echo NO"
        output, error = safe_run_command(ssh_client, cmd_check)
        if output.strip() != "EXISTS":
            return "0B"

        if not is_mounted:
            cmd = f"du -sh '{mountpoint}' 2>/dev/null | awk '{{print $1}}'"
            output, error = safe_run_command(ssh_client, cmd)
            if error or not output.strip():
                return "0B"
            size = output.strip()
            return "0B" if size in ["0", "4.0K", "8.0K"] else size

        # Está montado: buscar el dispositivo de la FS padre del directorio padre
        cmd_parent = (
            f"parent=$(dirname -- '{mountpoint}'); "
            f"findmnt -no SOURCE --target \"$parent\" 2>/dev/null || true"
        )
        parent_src, _ = safe_run_command(ssh_client, cmd_parent)
        parent_src = parent_src.strip()
        if not parent_src:
            # Fallback al dispositivo de /
            parent_src, _ = safe_run_command(ssh_client, "findmnt -no SOURCE --target / 2>/dev/null || true")
            parent_src = parent_src.strip()
            if not parent_src:
                return "-"

        # Crear punto temporal
        tmp_dir, err = safe_run_command(ssh_client, "mktemp -d /tmp/.mnt_parent.XXXXXX")
        tmp_dir = tmp_dir.strip()
        if (not tmp_dir) or err:
            return "-"

        try:
            # Montar en sólo-lectura (puede requerir privilegios)
            _o, _e = safe_run_command(ssh_client, f"mount -o ro '{parent_src}' '{tmp_dir}' 2>/dev/null || true")
            out_ver, _ = safe_run_command(ssh_client, f"mount | awk '{{print $3}}' | grep -x '{tmp_dir}' || true")
            if out_ver.strip() != tmp_dir:
                return "-"

            # Medir el directorio subyacente
            underlying = f"{tmp_dir}{mountpoint}"
            out_u, _ = safe_run_command(ssh_client, f"test -d '{underlying}' && echo EXISTS || echo NO")
            if out_u.strip() != "EXISTS":
                return "0B"
            size_out, size_err = safe_run_command(ssh_client, f"du -sh '{underlying}' 2>/dev/null | awk '{{print $1}}'")
            if size_err:
                return "-"
            size = size_out.strip() or "0B"
            return "0B" if size in ["0", "4.0K", "8.0K"] else size
        finally:
            safe_run_command(ssh_client, f"umount '{tmp_dir}' 2>/dev/null || true")
            safe_run_command(ssh_client, f"rmdir '{tmp_dir}' 2>/dev/null || true")
    except Exception:
        return "-"

def get_mount_space(ssh_client, mountpoint):
    """Obtiene espacio del montaje activo"""
    try:
        cmd = f"df -h {mountpoint} 2>/dev/null | tail -1 | awk '{{print $3}}'"
        output, error = safe_run_command(ssh_client, cmd)
        if error or not output.strip():
            return "-"
        return output.strip()
    except:
        return "-"

def test_network_latency(ssh_client, destination):
    """Test de latencia de red hacia el host de destino derivado del dispositivo del montaje.

    Soporta formatos comunes:
    - NFS: "server:/ruta"
    - CIFS/SMB: "//server/share"
    - SSHFS: "usuario@host:/ruta"
    """
    try:
        dest = (destination or "").strip()
        host = dest
        # CIFS/SMB //server/share
        if dest.startswith("//"):
            rest = dest[2:]
            host = rest.split("/", 1)[0] if rest else dest
        # SSHFS usuario@host:/ruta
        elif "@" in dest and (":" in dest or "/" in dest):
            after_at = dest.split("@", 1)[1]
            sep_idx = min([i for i in [after_at.find(":"), after_at.find("/")] if i != -1] or [-1])
            host = after_at if sep_idx == -1 else after_at[:sep_idx]
        # NFS server:/ruta
        elif ":" in dest:
            host = dest.split(":", 1)[0]

        host = host.strip()
        if not host:
            return "ERROR"

        # Test de ping con timeout (silencioso)
        start = time.time()
        cmd = f"ping -c 1 -W 3 {host} > /dev/null 2>&1"
        _out, error = safe_run_command(ssh_client, cmd, timeout=5)
        elapsed = time.time() - start

        if error:
            return "SIN CONEXIÓN"

        return f"{elapsed:.2f}s"
    except Exception:
        return "ERROR"

def determine_alert_status(is_mounted, hidden_space):
    """Determina el estado de alerta según la lógica especificada"""
    if not is_mounted:
        return "DESCONECTADO"
    
    # Si está montado, verificar espacio oculto
    if hidden_space in ["0B", "0", "-"]:
        return "OK"
    else:
        return "ALERTA"
