import tkinter as tk
from tkinter import filedialog, messagebox, Listbox, simpledialog
import subprocess
import threading
import queue
import os
import sys
import tempfile
import shutil
from datetime import datetime

try:
    import qrcode
    from PIL import Image, ImageTk
except ImportError:
    print("QR Code libraries not found.")
    qrcode = None
    Image = None
    ImageTk = None

# --- Configuration ---
def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)

ADB_PATH = resource_path(os.path.join("platform-tools", "adb.exe"))

class AdbGui:
    def __init__(self, root):
        self.root = root
        self.root.title("Gemini ADB GUI")
        self.root.geometry("750x600")

        self.active_device = None
        self.active_device_var = tk.StringVar(value="Dispositivo Activo: Ninguno")

        # --- Main Frames ---
        top_frame = tk.Frame(self.root)
        top_frame.pack(fill=tk.X, padx=10, pady=5)
        pairing_frame = tk.LabelFrame(top_frame, text="Conexión y Vinculación", padx=10, pady=10)
        pairing_frame.pack(side=tk.LEFT)
        list_frame = tk.Frame(top_frame, padx=10)
        list_frame.pack(side=tk.LEFT, fill=tk.X, expand=True)

        devices_frame = tk.Frame(self.root, padx=10)
        devices_frame.pack(fill=tk.X)

        transfer_frame = tk.LabelFrame(self.root, text="Transferencia de Archivos", padx=10, pady=10)
        transfer_frame.pack(fill=tk.X, padx=10, pady=5)

        commands_frame = tk.LabelFrame(self.root, text="Comandos del Dispositivo", padx=10, pady=10)
        commands_frame.pack(fill=tk.X, padx=10, pady=5)

        footer_frame = tk.Frame(self.root, padx=10, pady=5)
        footer_frame.pack(fill=tk.X, side=tk.BOTTOM)

        output_frame = tk.Frame(self.root, padx=10, pady=10)
        output_frame.pack(fill=tk.BOTH, expand=True)

        # --- Widgets ---
        # Pairing
        self.btn_pair_code = tk.Button(pairing_frame, text="Vincular con Código", command=self.pair_with_code)
        self.btn_pair_code.pack(side=tk.LEFT, padx=5)
        self.btn_pair_qr = tk.Button(pairing_frame, text="Vincular con QR", command=self.pair_with_qr)
        self.btn_pair_qr.pack(side=tk.LEFT, padx=5)
        separator = tk.Frame(pairing_frame, width=2, bg='grey', height=25, bd=1)
        separator.pack(side=tk.LEFT, padx=(10, 5), fill='y')
        self.btn_connect = tk.Button(pairing_frame, text="Conectar", command=self.connect_device)
        self.btn_connect.pack(side=tk.LEFT, padx=5)

        # Device List
        self.btn_list_devices = tk.Button(list_frame, text="Listar Dispositivos", command=self.list_devices)
        self.btn_list_devices.pack(fill=tk.X)
        tk.Label(devices_frame, text="Dispositivos Conectados:").pack(anchor=tk.W)
        self.device_listbox = Listbox(devices_frame, height=4)
        self.device_listbox.pack(fill=tk.X, expand=True, pady=(0, 2))
        self.device_listbox.bind("<<ListboxSelect>>", self.on_device_select)
        self.active_device_label = tk.Label(devices_frame, textvariable=self.active_device_var, font=("Segoe UI", 9, "italic"))
        self.active_device_label.pack(anchor=tk.W)

        # File Transfer
        self.btn_push = tk.Button(transfer_frame, text="Enviar Archivo (Push)", command=self.push_file).pack(side=tk.LEFT, padx=5)
        self.btn_pull = tk.Button(transfer_frame, text="Recibir Archivo (Pull)", command=self.pull_file).pack(side=tk.LEFT, padx=5)
        self.btn_explore = tk.Button(transfer_frame, text="Explorar Carpeta", command=self.explore_folder).pack(side=tk.LEFT, padx=5)
        self.btn_open_file = tk.Button(transfer_frame, text="Abrir/Instalar en Celular", command=self.open_file_on_device).pack(side=tk.LEFT, padx=5)

        # Commands
        self.btn_reboot = tk.Button(commands_frame, text="Reboot", command=lambda: self.run_adb_command_for_selected_device("reboot")).pack(side=tk.LEFT, padx=5)
        self.btn_reboot_bootloader = tk.Button(commands_frame, text="Reboot to Bootloader", command=lambda: self.run_adb_command_for_selected_device("reboot bootloader")).pack(side=tk.LEFT, padx=5)
        self.btn_reboot_recovery = tk.Button(commands_frame, text="Reboot to Recovery", command=lambda: self.run_adb_command_for_selected_device("reboot recovery")).pack(side=tk.LEFT, padx=5)
        self.btn_install_apk = tk.Button(commands_frame, text="Instalar APK (desde PC)", command=self.install_apk).pack(side=tk.LEFT, padx=5)
        self.btn_install_from_device = tk.Button(commands_frame, text="Instalar APK (desde Celular)", command=self.install_from_device).pack(side=tk.LEFT, padx=5)
        self.btn_uninstall_apk = tk.Button(commands_frame, text="Desinstalar App", command=self.uninstall_app).pack(side=tk.LEFT, padx=5)

        # Footer
        self.btn_advanced_tools = tk.Button(footer_frame, text="Herramientas Avanzadas", command=self.open_advanced_tools)
        self.btn_advanced_tools.pack(side=tk.RIGHT)

        # Output
        tk.Label(output_frame, text="Salida del Comando:").pack(anchor=tk.W)
        self.output_text = tk.Text(output_frame, bg="black", fg="lightgray", font=("Courier New", 9))
        self.output_text.pack(fill=tk.BOTH, expand=True)
        
        self.q = queue.Queue()
        self.root.after(100, self.process_queue)
        self.check_adb_path()

    def check_adb_path(self):
        if not os.path.exists(ADB_PATH):
            self.log_output(f"ERROR: No se encontró adb.exe en la ruta esperada:\n{ADB_PATH}")

    def log_output(self, message):
        self.output_text.insert(tk.END, str(message) + "\n")
        self.output_text.see(tk.END)

    def run_command_in_thread(self, command_list, on_done=None):
        thread = threading.Thread(target=self.execute_command, args=(command_list, on_done))
        thread.daemon = True
        thread.start()

    def execute_command(self, command_list, on_done):
        self.log_output(f"$ {' '.join(command_list)}")
        try:
            process = subprocess.Popen(command_list, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
            stdout, stderr = process.communicate()
            if stdout:
                self.q.put(lambda: self.log_output(stdout.strip()))
            if stderr:
                self.q.put(lambda: self.log_output(f"[stderr] {stderr.strip()}"))
            if on_done:
                self.q.put(lambda: on_done(stdout, stderr))
        except Exception as e:
            self.q.put(lambda: self.log_output(f"Se produjo un error: {e}"))

    def process_queue(self):
        try:
            while True:
                task = self.q.get_nowait()
                task()
        except queue.Empty:
            self.root.after(100, self.process_queue)

    def list_devices(self):
        self.device_listbox.delete(0, tk.END)
        self.run_command_in_thread([ADB_PATH, "devices"], self.update_device_list)

    def update_device_list(self, stdout, stderr):
        lines = stdout.strip().split('\n')
        devices = [line.split('\t')[0] for line in lines[1:] if line.strip()]
        if self.active_device and self.active_device not in devices:
            self.active_device = None
            self.active_device_var.set("Dispositivo Activo: Ninguno (desconectado)")
        if devices:
            for device in devices:
                self.device_listbox.insert(tk.END, device)
        else:
            self.device_listbox.insert(tk.END, "No se encontraron dispositivos.")
            self.active_device = None
            self.active_device_var.set("Dispositivo Activo: Ninguno")

    def on_device_select(self, event):
        selected_indices = event.widget.curselection()
        if selected_indices:
            selected_device = event.widget.get(selected_indices[0])
            if " " not in selected_device:
                self.active_device = selected_device
                self.active_device_var.set(f"Dispositivo Activo: {self.active_device}")

    def get_selected_device(self):
        if self.active_device:
            return self.active_device
        messagebox.showwarning("Sin Selección", "Por favor, selecciona un dispositivo de la lista.")
        return None

    def run_adb_command_for_selected_device(self, command):
        device = self.get_selected_device()
        if device:
            self.run_command_in_thread([ADB_PATH, "-s", device] + command.split())

    def connect_device(self):
        ip_port = simpledialog.askstring("Conectar Dispositivo", "Introduce la IP y Puerto del dispositivo:", parent=self.root)
        if ip_port:
            self.run_command_in_thread([ADB_PATH, "connect", ip_port], lambda s, e: self.list_devices())

    def pair_with_code(self):
        dialog = self.PairingDialog(self.root)
        if dialog.result:
            self.run_command_in_thread([ADB_PATH, "pair"] + list(dialog.result))

    def install_apk(self):
        device = self.get_selected_device()
        if device:
            apk_path = filedialog.askopenfilename(title="Seleccionar APK para instalar", filetypes=[("Android Package", "*.apk")])
            if apk_path:
                self.run_command_in_thread([ADB_PATH, "-s", device, "install", "-r", apk_path])

    def install_from_device(self):
        device = self.get_selected_device()
        if not device: return
        remote_path = simpledialog.askstring("Instalar desde Celular", "Ruta completa del APK en el dispositivo:", parent=self.root)
        if not remote_path or not remote_path.lower().endswith('.apk'):
            if remote_path: messagebox.showwarning("Archivo no válido", "La ruta debe terminar en .apk", parent=self.root)
            return
        temp_dir = tempfile.mkdtemp()
        local_apk_path = os.path.join(temp_dir, os.path.basename(remote_path))
        self.log_output(f"Copiando APK a carpeta temporal: {temp_dir}")
        self.run_command_in_thread([ADB_PATH, "-s", device, "pull", remote_path, local_apk_path], lambda s, e: self._on_pull_for_install_complete(s, e, local_apk_path, temp_dir))

    def _on_pull_for_install_complete(self, stdout, stderr, local_apk_path, temp_dir):
        if "file pulled" in stderr and os.path.exists(local_apk_path):
            self.log_output("Copia completada. Iniciando instalación...")
            device = self.get_selected_device()
            if device:
                self.run_command_in_thread([ADB_PATH, "-s", device, "install", "-r", local_apk_path], lambda s, e: self._cleanup_temp_dir(temp_dir))
        else:
            self.log_output(f"Error al copiar el APK desde el dispositivo. Abortando.")
            self._cleanup_temp_dir(temp_dir)

    def _cleanup_temp_dir(self, temp_dir):
        self.log_output(f"Limpiando carpeta temporal: {temp_dir}")
        try: shutil.rmtree(temp_dir)
        except Exception as e: self.log_output(f"Error al limpiar carpeta temporal: {e}")

    def uninstall_app(self):
        device = self.get_selected_device()
        if device:
            package_name = simpledialog.askstring("Desinstalar App", "Nombre del paquete a desinstalar:", parent=self.root)
            if package_name:
                self.run_command_in_thread([ADB_PATH, "-s", device, "uninstall", package_name])

    def push_file(self):
        device = self.get_selected_device()
        if not device: return
        local_path = filedialog.askopenfilename(title="Seleccionar archivo para enviar")
        if not local_path: return
        remote_path = simpledialog.askstring("Ruta de Destino", "Ruta de destino en el dispositivo:", initialvalue="/sdcard/Download/", parent=self.root)
        if remote_path:
            self.run_command_in_thread([ADB_PATH, "-s", device, "push", local_path, remote_path])

    def pull_file(self):
        device = self.get_selected_device()
        if not device: return
        remote_path = simpledialog.askstring("Archivo a Recibir", "Ruta completa del archivo en el dispositivo:", parent=self.root)
        if not remote_path: return
        local_path = filedialog.askdirectory(title="Seleccionar dónde guardar el archivo")
        if local_path:
            self.run_command_in_thread([ADB_PATH, "-s", device, "pull", remote_path, local_path])

    def explore_folder(self):
        device = self.get_selected_device()
        if not device: return
        remote_path = simpledialog.askstring("Explorar Carpeta", "Ruta de la carpeta a explorar:", initialvalue="/sdcard/", parent=self.root)
        if remote_path:
            self.run_command_in_thread([ADB_PATH, "-s", device, "shell", "ls", "-1", remote_path], lambda s, e: self._process_ls_output(s, e, remote_path))

    def _process_ls_output(self, stdout, stderr, remote_path):
        if "No such file or directory" in stderr: self.log_output(f"La carpeta '{remote_path}' no existe."); return
        if not stdout.strip(): self.log_output(f"La carpeta '{remote_path}' está vacía."); return
        base_path = remote_path.rstrip('/')
        full_paths = [f"{base_path}/{f.strip()}" for f in stdout.strip().split('\n') if f.strip()]
        self.log_output(f"Contenido de {remote_path}:\n" + "\n".join(full_paths))

    def open_file_on_device(self):
        device = self.get_selected_device()
        if not device: return
        remote_path = simpledialog.askstring("Abrir/Instalar Archivo en Celular", "Ruta completa del archivo:", parent=self.root)
        if not remote_path: return
        if remote_path.lower().endswith('.apk'):
            self.log_output(f"Intentando instalar APK: {remote_path}")
            self.run_command_in_thread([ADB_PATH, "-s", device, "shell", "pm", "install", "-r", remote_path])
            return
        _, ext = os.path.splitext(remote_path)
        mime_type = {'.txt':'text/plain', '.html':'text/html', '.jpg':'image/jpeg', '.png':'image/png', '.mp4':'video/mp4', '.pdf':'application/pdf'}.get(ext.lower())
        uri = f'file://{remote_path}'
        command = [ADB_PATH, "-s", device, "shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", uri]
        if mime_type: command.extend(["-t", mime_type])
        self.run_command_in_thread(command)

    def pair_with_qr(self):
        if qrcode is None: messagebox.showerror("Error de Dependencia", "Instala 'qrcode' y 'Pillow': pip install qrcode pillow"); return
        self.run_command_in_thread([ADB_PATH, "mdns", "check"], self.start_pairing)

    def start_pairing(self, stdout, stderr):
        if "mdns daemon unavailable" in stderr: self.log_output("Error: El servicio mDNS no está disponible."); return
        self.run_command_in_thread([ADB_PATH, "pair", "--qr"], self.display_qr_code)

    def display_qr_code(self, stdout, stderr):
        if "WPA:" not in stdout: self.log_output("No se pudo generar el código QR."); return
        qr_window = tk.Toplevel(self.root)
        qr_window.title("Escanea el Código QR")
        img = qrcode.make(stdout.strip())
        qr_img = ImageTk.PhotoImage(img)
        panel = tk.Label(qr_window, image=qr_img)
        panel.image = qr_img
        panel.pack(padx=20, pady=20)

    def open_advanced_tools(self):
        if not hasattr(self, '_advanced_window') or not self._advanced_window.winfo_exists():
            self._advanced_window = AdvancedToolsWindow(self)
        self._advanced_window.lift()

    class PairingDialog(tk.Toplevel):
        def __init__(self, parent):
            super().__init__(parent)
            self.title("Vincular con Código")
            self.result = None
            tk.Label(self, text="IP:Puerto:").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
            self.ip_entry = tk.Entry(self, width=30)
            self.ip_entry.grid(row=0, column=1, padx=5, pady=5)
            tk.Label(self, text="Código:").grid(row=1, column=0, padx=5, pady=5, sticky=tk.W)
            self.code_entry = tk.Entry(self, width=30)
            self.code_entry.grid(row=1, column=1, padx=5, pady=5)
            tk.Button(self, text="Vincular", command=self.ok).grid(row=2, column=0, columnspan=2, pady=10)
            self.transient(parent); self.grab_set(); self.wait_window(self)
        def ok(self):
            self.result = (self.ip_entry.get().strip(), self.code_entry.get().strip())
            if not all(self.result): self.result=None; messagebox.showwarning("Datos Incompletos", "Rellena todos los campos.", parent=self)
            else: self.destroy()

class AdvancedToolsWindow(tk.Toplevel):
    def __init__(self, main_app):
        super().__init__(main_app.root)
        self.main_app = main_app
        self.title("Herramientas Avanzadas de ADB")
        self.geometry("500x300")
        shell_frame = tk.LabelFrame(self, text="Ejecutar Comando Shell", padx=10, pady=10)
        shell_frame.pack(fill=tk.X, padx=10, pady=5)
        self.shell_entry = tk.Entry(shell_frame)
        self.shell_entry.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 5))
        tk.Button(shell_frame, text="Ejecutar", command=self.run_shell_command).pack(side=tk.LEFT)
        text_frame = tk.LabelFrame(self, text="Escribir Texto en Celular", padx=10, pady=10)
        text_frame.pack(fill=tk.X, padx=10, pady=5)
        self.text_entry = tk.Entry(text_frame)
        self.text_entry.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 5))
        tk.Button(text_frame, text="Escribir", command=self.type_text).pack(side=tk.LEFT)
        other_tools_frame = tk.LabelFrame(self, text="Otras Herramientas", padx=10, pady=10)
        other_tools_frame.pack(fill=tk.X, padx=10, pady=5)
        tk.Button(other_tools_frame, text="Tomar Captura de Pantalla", command=self.take_screenshot).pack(side=tk.LEFT, padx=5)

    def run_shell_command(self):
        device = self.main_app.get_selected_device()
        command_str = self.shell_entry.get()
        if device and command_str:
            self.main_app.run_command_in_thread([ADB_PATH, "-s", device, "shell"] + command_str.split())

    def type_text(self):
        device = self.main_app.get_selected_device()
        text = self.text_entry.get()
        if device and text:
            self.main_app.run_command_in_thread([ADB_PATH, "-s", device, "shell", "input", "text", f"'{text.replace("'", "''''")}'"])

    def take_screenshot(self):
        device = self.main_app.get_selected_device()
        if not device: return
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        remote_path = f"/sdcard/screenshot_{timestamp}.png"
        temp_dir = tempfile.mkdtemp()
        local_path = os.path.join(temp_dir, os.path.basename(remote_path))
        self.main_app.log_output(f"Tomando captura: {remote_path}")
        self.main_app.run_command_in_thread([ADB_PATH, "-s", device, "shell", "screencap", remote_path], lambda s, e: self._on_screenshot_taken(s, e, remote_path, local_path, temp_dir))

    def _on_screenshot_taken(self, stdout, stderr, remote_path, local_path, temp_dir):
        if stderr: self.main_app.log_output(f"Error al tomar captura: {stderr}"); self.main_app._cleanup_temp_dir(temp_dir); return
        self.main_app.log_output(f"Copiando a la PC...")
        device = self.main_app.get_selected_device()
        self.main_app.run_command_in_thread([ADB_PATH, "-s", device, "pull", remote_path, local_path], lambda s, e: self._on_screenshot_pulled(s, e, remote_path, local_path, temp_dir))

    def _on_screenshot_pulled(self, stdout, stderr, remote_path, local_path, temp_dir):
        if "file pulled" not in stderr: self.main_app.log_output(f"Error al copiar captura: {stderr}"); self.main_app._cleanup_temp_dir(temp_dir); return
        self.main_app.log_output(f"Captura copiada a {local_path}. Abriendo...")
        try: os.startfile(local_path)
        except Exception as e: self.main_app.log_output(f"No se pudo abrir la captura: {e}")
        device = self.main_app.get_selected_device()
        self.main_app.run_command_in_thread([ADB_PATH, "-s", device, "shell", "rm", remote_path], lambda s, e: self.main_app.log_output(f"Captura eliminada del dispositivo."))

if __name__ == "__main__":
    try:
        import qrcode
        from PIL import Image, ImageTk
    except ImportError:
        if messagebox.askyesno("Dependencias Faltantes", "Se necesitan las bibliotecas 'qrcode' y 'Pillow' para la vinculación QR. ¿Deseas instalarlas ahora?"):
            try: subprocess.check_call(["py", "-m", "pip", "install", "qrcode", "pillow"])
            except Exception as e: messagebox.showerror("Error de Instalación", f"No se pudieron instalar las dependencias: {e}")
        else: print("Instalación de dependencias QR omitida.")
    main_root = tk.Tk()
    app = AdbGui(main_root)
    main_root.mainloop()