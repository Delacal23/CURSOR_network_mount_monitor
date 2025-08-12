## Monitor de Montajes de Red en Linux (GUI)

Aplicación de escritorio en Python + PyQt5 para diagnosticar montajes de red en servidores Linux vía SSH. Permite:

- Conectarse a un servidor Linux con IP/usuario/contraseña (o usando una libreta de direcciones persistente).
- Enumerar montajes de red definidos en `/etc/fstab` (NFS, CIFS/SMB, SSHFS, etc.).
- Ver, para cada punto de montaje, su estado, espacio “oculto” local, espacio ocupado en el montaje y alerta.
- Detectar posibles ficheros “ocultos” que queden en el directorio local cuando la red está montada por encima.


### Características clave

- Interfaz gráfica (PyQt5) ligera y responsiva; procesamiento secuencial por montaje sin bloquear la UI.
- Libreta de direcciones con persistencia (JSON en el home del usuario) y cifrado sencillo de contraseñas.
- Detección robusta de montajes activos usando `mountpoint`, `findmnt` y `df` como respaldo.
- Cálculo de “espacio oculto” incluso cuando el punto está montado, intentando leer el contenido subyacente.
- Exportación CSV/JSON y filtros avanzados (texto libre, por estado y por alerta).


## Requisitos de software

- Python 3.11+ (el proyecto incluye un instalador para Windows en `Requirements_offline/python-3.11.0-amd64.exe`).
- Dependencias Python:
  - PyQt5
  - paramiko

El archivo `requirements.txt` ya lista dichas dependencias. La app intentará instalar automáticamente las dependencias desde la carpeta `Requirements_offline` si faltaran.


## Instalación

### Opción A: Offline (recomendada si no hay Internet)
1. Asegúrate de tener Python 3.11 instalado (puedes usar el instalador en `Requirements_offline/`).
2. Ejecuta la aplicación con `python main.py`. El script:
   - Verifica dependencias.
   - Si faltan, intenta instalarlas desde `Requirements_offline/` usando los `.whl` ya provistos.

### Opción B: Online
1. Instala Python 3.11.
2. Instala dependencias desde PyPI:
   ```bash
   pip install -r requirements.txt
   ```
3. Ejecuta la aplicación:
   ```bash
   python main.py
   ```


## Ejecución y uso

1. Inicia la aplicación con `python main.py`.
2. En la parte superior:
   - Introduce Host, Usuario y Contraseña, o selecciona una entrada de la Libreta.
   - La contraseña es editable; si la dejas en blanco y has seleccionado una entrada, se usará la guardada internamente.
   - Puedes Guardar/Eliminar entradas en la Libreta. Se guardan en `~/.network_mount_monitor_address_book.json`.
3. Pulsa “Diagnosticar”.
4. La tabla mostrará una fila por cada montaje de red encontrado en `/etc/fstab`.


### Columnas de la tabla

- Punto de Montaje: directorio local donde se monta la red.
- Tipo: tipo de FS (nfs, nfs4, cifs, smbfs, fuse.sshfs, etc.).
- Destino de Red: origen (por ejemplo `server:/ruta` en NFS, `//server/share` en CIFS, `user@host:/ruta` en SSHFS).
- Estado: “Montado” o “No montado”.
- Espacio Oculto (Local): tamaño del contenido local en el directorio del punto, no visible cuando la red está montada por encima.
- Espacio Ocupado (Montaje): uso del punto de montaje reportado por `df` (columna “Used”).
- Alerta:
  - DESCONECTADO: no montado.
  - OK: montado sin espacio oculto.
  - ALERTA: montado con espacio oculto detectado.


### Exportación y filtros

- Filtros:
  - Texto: filtra por coincidencia en cualquier columna.
  - Alerta: Todas, OK, ALERTA, DESCONECTADO, ERROR.
  - Estado: Todos, Montado, No montado, ERROR.
- Exportación:
  - CSV: exporta las filas visibles con cabeceras.
  - JSON: exporta un array de objetos con las columnas visibles.


## Flujo de diagnóstico

1. Conexión SSH al host con Paramiko.
2. Obtención de montajes de red leyendo `/etc/fstab` (ignorando líneas comentadas) y filtrando tipos de red: `nfs`, `nfs4`, `cifs`, `smbfs`, `sshfs`, `fuse.sshfs`.
3. Para cada entrada:
   - Comprobación de estado de montaje con esta prioridad:
     1) `mountpoint -q <dir>` si existe.
     2) `findmnt -no TARGET --target <dir>`.
     3) `df -h <dir>` como último recurso.
   - Cálculo de “Espacio Oculto (Local)”:
     - Si NO está montado: `du -sh <punto>` directamente (contenido local real).
     - Si está montado: se intenta montar el filesystem “padre” en solo-lectura en un directorio temporal y se mide `du -sh <tmp><punto>` para ver el contenido subyacente original. Si no se tienen permisos para montar en RO, devuelve “-”.
   - Cálculo de “Espacio Ocupado (Montaje)”: `df -h <punto> | awk '{print $3}'` para la columna “Used”.
   - Determinación de alerta:
     - DESCONECTADO: si no está montado.
     - OK: si está montado y el espacio oculto es 0.
     - ALERTA: si está montado y hay espacio oculto (> 0).


## Detalles técnicos importantes

- SSH y comandos remotos: se usan llamadas remotas y, cuando es posible, `timeout` para evitar bloqueos. Si el binario `timeout` no existe en el host, el sistema reintenta sin él.
- Detección robusta de montajes:
  - `mountpoint` es el método preferido si está disponible.
  - `findmnt` ofrece una alternativa fiable.
  - `df` se usa solo como respaldo.
- Espacio “oculto” cuando el punto está montado:
  - Se identifica el dispositivo padre con `findmnt -no SOURCE --target <padre>` (o `/` como respaldo).
  - Se crea un directorio temporal con `mktemp -d` y se intenta montar el padre en modo `ro` (solo-lectura).
  - Si el montaje temporal tiene éxito, se mide `du -sh <tmp><punto>`.
  - Finalmente, se desmonta y elimina el temporal.
  - Nota: este paso puede requerir privilegios (sudo). Si falla, se muestra “-”.


## Seguridad y libreta de direcciones

 - Archivo: `address_book.json`.
 - Ruta exacta: se guarda en la raíz del proyecto, al mismo nivel que `main.py`.
 - Portabilidad: puedes copiar el archivo a otro equipo para migrar la libreta, pero las contraseñas están cifradas con una clave derivada del usuario y del nombre de la máquina. En otro equipo/usuario, las contraseñas no podrán descifrarse automáticamente, por lo que deberás reintroducirlas; el resto de datos (nombre/host/usuario) sí se conservarán.
- Cifrado sencillo: las contraseñas se guardan con un XOR sobre una clave derivada del usuario y del nombre de la máquina, y se codifican en base64 (`xor:<datos>`). Es un método ligero que evita lectura casual del archivo, pero no sustituye mecanismos seguros del sistema.
- Retrocompatibilidad: si alguna entrada antigua tuviera contraseña en claro, al actualizar se guardará cifrada.
- Privacidad en UI: al seleccionar una entrada de la libreta, no se muestra la contraseña en el campo, pero si lo dejas vacío se usará internamente la guardada; puedes sobrescribirla manualmente si lo prefieres.


## Solución de problemas

- “No se encontraron montajes de red”: verifica que `/etc/fstab` tenga entradas de NFS/CIFS/SSHFS sin comentar.
- “Error de conexión”: revisa IP/usuario/contraseña, reachability y que el puerto 22 esté accesible.
- “Espacio Oculto (Local)” muestra “-”: el host remoto probablemente no permite montar en RO el dispositivo padre sin privilegios. Ejecuta la app con un usuario con permisos o confórmate con “-” como indicador.
- Lentitud en algunas comprobaciones: en host sin `timeout`, los comandos pueden tardar más si el recurso de red no responde.


## Estructura del proyecto

```
CURSOSR_network_mount_monitor/
  core/
    diagnostics.py       # Lógica de diagnóstico por montaje
    ssh_client.py        # Cliente SSH (Paramiko) y ejecución de comandos
  gui/
    main_window.py       # Ventana principal (PyQt5) y libreta de direcciones
  utils/
    helpers.py           # Funciones auxiliares (fstab, df, du, latencia, etc.)
  requirements.txt       # Dependencias
  Requirements_offline/  # Ruedas (.whl) para instalación offline
  README.md              # Este documento
  main.py                # Punto de entrada; verifica/instala dependencias y lanza la GUI
```


## Compatibilidad y notas

- Diseñado para diagnosticar servidores Linux remotos. La máquina donde se ejecuta la app puede ser Windows o Linux.
- Los comandos remotos presuponen herramientas estándar: `mountpoint`, `findmnt`, `df`, `du`, `awk`, `grep`, `mktemp`, `mount`, `umount`. Si faltan, el sistema usa alternativas cuando es posible, o mostrará “-”.
- Tipos de FS soportados en fstab: `nfs`, `nfs4`, `cifs`, `smbfs`, `sshfs`, `fuse.sshfs`.


## Roadmap (ideas futuras)

- Uso del “keyring” del sistema para almacenar secretos de forma más segura.
- Mejoras en exportación (selección de columnas, auto-guardado) y filtros (presets).
- Detección de latencia y disponibilidad opcional por host (desactivado actualmente).



