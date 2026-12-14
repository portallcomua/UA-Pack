import os
import sys
import subprocess
import winreg
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_NAME = "UA-Pack"

def get_resource_path(relative_path):
    """Отримує шлях до вшитих файлів (7z.exe) всередині PyInstaller EXE."""
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)

def get_exe_path():
    """Шлях до запущеного .exe (для реєстру Windows)."""
    if getattr(sys, 'frozen', False):
        return sys.executable
    return os.path.abspath(__file__)

def find_rar_exe():
    """Шукає консольний Rar.exe поруч із програмою або в папці WinRAR."""
    local_rar = os.path.join(os.path.dirname(get_exe_path()), "Rar.exe")
    if os.path.exists(local_rar):
        return local_rar
    standard_paths = [
        r"C:\Program Files\WinRAR\Rar.exe",
        r"C:\Program Files (x86)\WinRAR\Rar.exe"
    ]
    for p in standard_paths:
        if os.path.exists(p):
            return p
    return None

# --- Робота з реєстром (Меню ПКМ без прав адміністратора) ---
REG_PATHS = [
    r"Software\Classes\*\shell\UAPack_Compress",
    r"Software\Classes\*\shell\UAPack_Extract",
    r"Software\Classes\Directory\shell\UAPack_Compress"
]

def is_context_menu_enabled():
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATHS[0], 0, winreg.KEY_READ)
        winreg.CloseKey(key)
        return True
    except FileNotFoundError:
        return False

def toggle_context_menu(enable):
    exe = get_exe_path()
    if enable:
        commands = [
            (r"Software\Classes\*\shell\UAPack_Compress", "UA-Pack: Запакувати...", f'"{exe}" --pack "%1"'),
            (r"Software\Classes\*\shell\UAPack_Extract", "UA-Pack: Розпакувати сюди", f'"{exe}" --unpack "%1"'),
            (r"Software\Classes\Directory\shell\UAPack_Compress", "UA-Pack: Запакувати папку...", f'"{exe}" --pack "%1"')
        ]
        for path, title, cmd in commands:
            key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, path)
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, title)
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, exe)
            cmd_key = winreg.CreateKey(key, "command")
            winreg.SetValueEx(cmd_key, "", 0, winreg.REG_SZ, cmd)
            winreg.CloseKey(cmd_key)
            winreg.CloseKey(key)
    else:
        for path in REG_PATHS:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path + r"\command")
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
            except FileNotFoundError:
                pass

# --- Логіка архівації ---
class UAPackApp:
    def __init__(self, root, initial_mode=None, initial_target=None):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("420x270")
        self.root.resizable(False, False)
        
        self.target_paths = [initial_target] if initial_target else []
        self.format_var = tk.StringVar(value="zip")
        self.ctx_var = tk.BooleanVar(value=is_context_menu_enabled())
        self.status_var = tk.StringVar(value="Готовий до роботи")

        self.build_ui()

        # Якщо запущено з ПКМ на розпакування — виконуємо одразу
        if initial_mode == "--unpack" and self.target_paths:
            self.root.after(200, self.start_unpack)

    def build_ui(self):
        pad = {'padx': 15, 'pady': 6}
        
        # Вибір файлів
        frame_top = ttk.Frame(self.root)
        frame_top.pack(fill="x", **pad)
        
        self.path_entry = ttk.Entry(frame_top)
        self.path_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        if self.target_paths:
            self.path_entry.insert(0, "; ".join(self.target_paths))

        ttk.Button(frame_top, text="Файли...", width=9, command=self.select_files).pack(side="left", padx=(0, 4))
        ttk.Button(frame_top, text="Папка...", width=9, command=self.select_folder).pack(side="left")

        # Радіокнопки формату
        frame_fmt = ttk.LabelFrame(self.root, text="Формат для пакування")
        frame_fmt.pack(fill="x", **pad)
        
        for fmt, label in [("zip", "ZIP (універсальний)"), ("7z", "7Z (макс. стиснення)"), ("rar", "RAR (потрібен Rar.exe)")]:
            ttk.Radiobutton(frame_fmt, text=label, variable=self.format_var, value=fmt).pack(side="left", padx=10, pady=6)

        # Головні кнопки
        frame_btns = ttk.Frame(self.root)
        frame_btns.pack(fill="x", padx=15, pady=12)
        
        self.btn_pack = tk.Button(frame_btns, text="📦 ЗАПАКУВАТИ", font=("Segoe UI", 10, "bold"), bg="#2b7de9", fg="white", relief="flat", height=2, command=self.start_pack)
        self.btn_pack.pack(side="left", fill="x", expand=True, padx=(0, 8))
        
        self.btn_unpack = tk.Button(frame_btns, text="📂 РОЗПАКУВАТИ", font=("Segoe UI", 10, "bold"), bg="#28a745", fg="white", relief="flat", height=2, command=self.start_unpack)
        self.btn_unpack.pack(side="left", fill="x", expand=True, padx=(8, 0))

        # Інтеграція в ПКМ
        frame_bottom = ttk.Frame(self.root)
        frame_bottom.pack(fill="x", padx=15, pady=(4, 0))
        
        ttk.Checkbutton(
            frame_bottom, 
            text="Додати пункти в меню правої кнопки миші (ПКМ)", 
            variable=self.ctx_var, 
            command=self.on_toggle_ctx
        ).pack(anchor="w")

        # Статус-бар
        status_lbl = ttk.Label(self.root, textvariable=self.status_var, foreground="gray")
        status_lbl.pack(side="bottom", fill="x", padx=15, pady=8)

    def select_files(self):
        files = filedialog.askopenfilenames(title="Виберіть файли")
        if files:
            self.target_paths = list(files)
            self.path_entry.delete(0, tk.END)
            self.path_entry.insert(0, "; ".join(self.target_paths))

    def select_folder(self):
        folder = filedialog.askdirectory(title="Виберіть папку")
        if folder:
            self.target_paths = [folder]
            self.path_entry.delete(0, tk.END)
            self.path_entry.insert(0, folder)

    def on_toggle_ctx(self):
        try:
            toggle_context_menu(self.ctx_var.get())
            state = "додано в" if self.ctx_var.get() else "видалено з"
            self.status_var.set(f"Пункти успішно {state} меню ПКМ")
        except Exception as e:
            messagebox.showerror("Помилка реєстру", str(e))

    def set_busy(self, busy):
        state = "disabled" if busy else "normal"
        self.btn_pack.config(state=state)
        self.btn_unpack.config(state=state)

    def start_pack(self):
        if not self.target_paths:
            messagebox.showwarning(APP_NAME, "Спочатку виберіть файли або папку!")
            return
        threading.Thread(target=self._run_pack, daemon=True).start()

    def _run_pack(self):
        self.set_busy(True)
        self.status_var.set("Пакування триває...")
        fmt = self.format_var.get()
        first_item = os.path.abspath(self.target_paths[0])
        base_dir = os.path.dirname(first_item)
        base_name = os.path.splitext(os.path.basename(first_item))[0] if len(self.target_paths) == 1 else "Archive"
        out_file = os.path.join(base_dir, f"{base_name}.{fmt}")

        # Якщо такий файл вже існує — додаємо індекс
        counter = 1
        while os.path.exists(out_file):
            out_file = os.path.join(base_dir, f"{base_name}_{counter}.{fmt}")
            counter += 1

        try:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            if fmt in ("zip", "7z"):
                seven_z = get_resource_path("7z.exe")
                cmd = [seven_z, "a", f"-t{fmt}", out_file] + self.target_paths
                res = subprocess.run(cmd, startupinfo=startupinfo, capture_output=True, text=True)
                if res.returncode != 0:
                    raise RuntimeError(res.stderr or "Помилка 7z")
            elif fmt == "rar":
                rar_exe = find_rar_exe()
                if not rar_exe:
                    messagebox.showinfo(
                        "Потрібен Rar.exe",
                        "Формат RAR є закритим.\n\nЩоб пакувати у RAR, покладіть файл Rar.exe (із папки встановленого WinRAR) поруч із цією програмою."
                    )
                    self.status_var.set("Скасовано: не знайдено Rar.exe")
                    self.set_busy(False)
                    return
                cmd = [rar_exe, "a", "-ep1", out_file] + self.target_paths
                res = subprocess.run(cmd, startupinfo=startupinfo, capture_output=True, text=True)
                if res.returncode != 0:
                    raise RuntimeError(res.stderr or "Помилка Rar.exe")

            self.status_var.set(f"Готово: {os.path.basename(out_file)}")
            messagebox.showinfo(APP_NAME, f"Успішно запаковано:\n{out_file}")
        except Exception as e:
            self.status_var.set("Помилка під час пакування")
            messagebox.showerror("Помилка", str(e))
        finally:
            self.set_busy(False)

    def start_unpack(self):
        if not self.target_paths:
            messagebox.showwarning(APP_NAME, "Виберіть архів для розпакування!")
            return
        threading.Thread(target=self._run_unpack, daemon=True).start()

    def _run_unpack(self):
        self.set_busy(True)
        self.status_var.set("Автовизначення та розпакування...")
        seven_z = get_resource_path("7z.exe")
        
        try:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            for archive in self.target_paths:
                archive_abs = os.path.abspath(archive)
                out_dir = os.path.join(os.path.dirname(archive_abs), os.path.splitext(os.path.basename(archive_abs))[0])
Будьте обачні, використовуючи код.
os.makedirs(out_dir, exist_ok=True)
# 7z сам визначає тип архіву (RAR, ZIP, 7Z) за сигнатурою файлу
cmd = [seven_z, "x", archive_abs, f"-o{out_dir}", "-y"]
res = subprocess.run(cmd, startupinfo=startupinfo, capture_output=True, text=True)
if res.returncode != 0:
raise RuntimeError(f"Не вдалося розпакувати {os.path.basename(archive_abs)}.\nМожливо, файл пошкоджений або запаролений.")
self.status_var.set("Успішно розпаковано!")
messagebox.showinfo(APP_NAME, "Архів успішно розпаковано у папку поруч!")
except Exception as e:
self.status_var.set("Помилка розпакування")
messagebox.showerror("Помилка", str(e))
finally:
self.set_busy(False)
if name == "main":
mode = sys.argv[1] if len(sys.argv) > 1 else None
target = sys.argv[2] if len(sys.argv) > 2 else None
root = tk.Tk()
app = UAPackApp(root, initial_mode=mode, initial_target=target)
root.mainloop()