import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import os
import math
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.patches import Wedge

class DiskAnalyzerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Disk Usage Analyzer")
        self.root.geometry("900x700")

        # UI Elements
        self.frame_top = ttk.Frame(self.root, padding="10")
        self.frame_top.pack(fill=tk.X)
        
        ttk.Button(self.frame_top, text="Select Directory", command=self.select_directory).pack(side=tk.LEFT)
        self.path_label = ttk.Label(self.frame_top, text="No directory selected")
        self.path_label.pack(side=tk.LEFT, padx=10)

        # Plot Area
        self.fig, self.ax = plt.subplots(figsize=(6, 6))
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.root)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        
        # FIX: Directly bind click to the Tkinter canvas widget
        self.canvas.get_tk_widget().bind("<Button-1>", self.on_canvas_click)
        
        self.current_data = [] # Stores (label, size, start_angle, theta)

    def format_size(self, size_bytes):
        # Base-10 logic
        if size_bytes == 0: return "0 B"
        size_name = ("B", "KB", "MB", "GB", "TB")
        i = int(math.floor(math.log(size_bytes, 1000)))
        p = math.pow(1000, i)
        s = round(size_bytes / p, 2)
        return f"{s} {size_name[i]}"

    def scan_directory(self, path):
        items = []
        try:
            with os.scandir(path) as it:
                for entry in it:
                    try:
                        if entry.is_file():
                            items.append((entry.name, entry.stat().st_size))
                        elif entry.is_dir():
                            # Simplification: for demo, treat dir as 1MB
                            items.append((entry.name, 1024*1024))
                    except PermissionError:
                        continue
        except Exception as e:
            messagebox.showerror("Error", f"Could not scan: {e}")
        return items

    def select_directory(self):
        path = filedialog.askdirectory()
        if not path: return
        self.path_label.config(text=path)
        data = self.scan_directory(path)
        self.plot_data(data)

    def plot_data(self, data):
        self.ax.clear()
        total = sum(item[1] for item in data)
        if total == 0: return

        current_angle = 0
        self.current_data = []

        for name, size in data[:10]: # Top 10 only for visual clarity
            theta = (size / total) * 360
            wedge = Wedge((0, 0), 1, current_angle, current_angle + theta, picker=True)
            self.ax.add_patch(wedge)
            self.current_data.append((name, size, current_angle, theta))
            current_angle += theta

        self.ax.set_xlim(-1.2, 1.2)
        self.ax.set_ylim(-1.2, 1.2)
        self.canvas.draw()

    def on_canvas_click(self, event):
        # Manual coordinate check: 
        # Convert pixel click to Data coordinates
        # Map center is (0,0)
        width = self.canvas.get_tk_widget().winfo_width()
        height = self.canvas.get_tk_widget().winfo_height()
        
        # Center of plot in pixels
        cx, cy = width / 2, height / 2
        
        # Calculate angle from click to center
        dx = event.x - cx
        dy = cy - event.y # Invert Y for Cartesian
        angle = math.degrees(math.atan2(dy, dx))
        if angle < 0: angle += 360
        
        # Check against slices
        for name, size, start, theta in self.current_data:
            # Angles in matplotlib are often counter-clockwise from X-axis
            if start <= angle <= (start + theta):
                messagebox.showinfo("File Info", f"{name}: {self.format_size(size)}")
                return

if __name__ == "__main__":
    root = tk.Tk()
    app = DiskAnalyzerApp(root)
    root.mainloop()