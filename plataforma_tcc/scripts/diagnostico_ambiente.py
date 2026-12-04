"""Mostra dados do ambiente da automacao."""
import platform
import sys

print("sistema:", platform.platform())
print("python:", sys.version.replace("\n", " "))
print("executavel:", sys.executable)
try:
    import tkinter
    print("tkinter/Tk:", tkinter.TkVersion)
    root = tkinter.Tk()
    print("tela (Tk):", root.winfo_screenwidth(), "x", root.winfo_screenheight())
    print("escala Tk (pixels por ponto):", round(root.tk.call("tk", "scaling"), 3))
    root.destroy()
except Exception as exc:
    print("tkinter: ERRO", type(exc).__name__, exc)
try:
    import pyautogui
    print("pyautogui:", pyautogui.__version__, "| tela vista pelo PyAutoGUI:", tuple(pyautogui.size()))
except Exception as exc:
    print("pyautogui: ERRO", type(exc).__name__, exc)
if sys.platform == "win32":
    try:
        import ctypes
        print("escala do Windows (%):", ctypes.windll.shcore.GetScaleFactorForDevice(0))
    except Exception as exc:
        print("escala do Windows: indisponivel", exc)
