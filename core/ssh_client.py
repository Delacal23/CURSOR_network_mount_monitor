import paramiko

class SSHClient:
    def __init__(self, hostname, username, password, port=22):
        self.hostname = hostname
        self.username = username
        self.password = password
        self.port = port
        self.client = None

    def connect(self):
        self.client = paramiko.SSHClient()
        self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        self.client.connect(
            hostname=self.hostname,
            username=self.username,
            password=self.password,
            port=self.port
        )

    def run_command(self, command):
        if not self.client:
            raise Exception("SSH client not connected")
        stdin, stdout, stderr = self.client.exec_command(command)
        return stdout.read().decode(), stderr.read().decode()

    def run_command_ex(self, command):
        """Ejecuta un comando y retorna (stdout, stderr, exit_status)."""
        if not self.client:
            raise Exception("SSH client not connected")
        stdin, stdout, stderr = self.client.exec_command(command)
        stdout_str = stdout.read().decode()
        stderr_str = stderr.read().decode()
        # Asegurar que el comando haya finalizado y obtener el código de salida
        exit_status = stdout.channel.recv_exit_status()
        return stdout_str, stderr_str, exit_status

    def close(self):
        if self.client:
            self.client.close()
            self.client = None