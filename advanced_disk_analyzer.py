import os
import shutil
import threading
import queue
import json
import math
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

CONFIG_FILE = "disk_analyzer_config.json"

MATPLOTLIB_ERROR = ""
# Safely attempt to load Matplotlib
try:
    import matplotlib
    matplotlib.use("TkAgg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    import matplotlib.patches as patches
    MATPLOTLIB_AVAILABLE = True
except Exception as e:
    MATPLOTLIB_AVAILABLE = False
    MATPLOTLIB_ERROR = str(e)

# Safely attempt to load safe deletion library
try:
    from send2trash import send2trash
    SEND2TRASH_AVAILABLE = True
except ImportError:
    SEND2TRASH_AVAILABLE = False

def format_size(size_in_bytes):
    """Converts bytes to a human-readable format (Base-10, matching macOS and DaisyDisk)."""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_in_bytes < 1000.0:
            return f"{size_in_bytes:.2f} {unit}"
        size_in_bytes /= 1000.0
    return f"{size_in_bytes:.2f} PB"

class AutoScrollbar(ttk.Scrollbar):
    """A modern scrollbar that hides itself when not needed."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pack_info = None

    def set(self, lo, hi):
        if float(lo) <= 0.0 and float(hi) >= 1.0:
            self.pack_forget()
        else:
            if self._pack_info is not None:
                super().pack(**self._pack_info)
        super().set(lo, hi)

    def pack(self, **kwargs):
        self._pack_info = kwargs
        super().pack(**kwargs)

class TreeNode:
    """Data structure holding file info. Thread-safe for async size bubbling."""
    def __init__(self, path, is_dir, parent=None):
        self.path = path
        self.name = os.path.basename(path) or path  
        self.is_dir = is_dir
        self.parent = parent
        self._size = 0
        self.children = []
        self.access_denied = False
        self.lock = threading.Lock()

    @property
    def size(self):
        return self._size

    def add_size(self, amount):
        """Recursively bubbles up the file size to parent directories in real-time."""
        with self.lock:
            self._size += amount
        if self.parent:
            self.parent.add_size(amount)


class DiskAnalyzerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Advanced Disk Analyzer")
        self.root.geometry("1200x750")
        
        self.scan_thread = None
        self.cancel_scan = False
        self.is_scanning = False
        self.queue = queue.Queue()
        self.files_scanned = 0
        
        self.tree_nodes_map = {} 
        self.details_nodes_map = {} 
        self.root_node = None
        self.current_selected_node = None
        
        # Setup preferences state
        self.show_tree_var = tk.BooleanVar(value=False)
        self.dark_mode = False
        self.load_config()
        
        # Delete Queue state
        self.queued_nodes = set()
        self.queue_nodes_map = {}
        
        # Drag and Drop internal state
        self._drag_widget = None
        
        self._setup_ui()
        self.apply_theme()
        self.toggle_tree_view()
        
        self._check_queue()
        self._periodic_ui_update()

    def load_config(self):
        """Loads user preferences from a JSON file."""
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r') as f:
                    config = json.load(f)
                    self.dark_mode = config.get("dark_mode", False)
                    self.show_tree_var.set(config.get("show_tree", False))
            except Exception:
                pass

    def save_config(self):
        """Saves user preferences to a JSON file."""
        try:
            with open(CONFIG_FILE, 'w') as f:
                json.dump({
                    "dark_mode": self.dark_mode, 
                    "show_tree": self.show_tree_var.get()
                }, f)
        except Exception:
            pass

    def _setup_ui(self):
        # 1. Menu Bar
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)
        
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Close", command=self.root.destroy)
        
        config_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Config", menu=config_menu)
        config_menu.add_checkbutton(label="Show Global Tree View", variable=self.show_tree_var, command=self.toggle_tree_view)
        config_menu.add_command(label="Toggle Dark Mode", command=self.toggle_theme)

        # 2. Top Toolbar
        toolbar = ttk.Frame(self.root, padding="5")
        toolbar.pack(side=tk.TOP, fill=tk.X)

        self.btn_scan = ttk.Button(toolbar, text="Select & Scan Directory", command=self.start_scan)
        self.btn_scan.pack(side=tk.LEFT, padx=5)

        self.btn_queue = ttk.Button(toolbar, text="Queue Selected", command=lambda: self.add_selected_to_queue(self.tree), state=tk.DISABLED)
        self.btn_queue.pack(side=tk.LEFT, padx=5)
        
        # 3. Smart Folder Header
        self.header_frame = ttk.Frame(self.root, padding="10")
        self.header_frame.pack(side=tk.TOP, fill=tk.X)
        
        self.current_path_label = ttk.Label(self.header_frame, text="Select a directory to begin...", font=('Segoe UI', 11, 'bold'))
        self.current_path_label.pack(side=tk.LEFT, padx=5)
        
        self.folder_size_label = ttk.Label(self.header_frame, text="", font=('Segoe UI', 11, 'bold'))
        self.folder_size_label.pack(side=tk.RIGHT, padx=5)

        # 4. Status Bar (Bottom)
        self.status_var = tk.StringVar()
        self.status_var.set("Ready.")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, anchor=tk.W, padding="5")
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

        # 5. Main Paned Window
        self.paned_window = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        self.paned_window.pack(fill=tk.BOTH, expand=True)

        # PANE A: Global Treeview
        self.tree_frame = ttk.Frame(self.paned_window)
        columns = ("size", "type", "path")
        self.tree = ttk.Treeview(self.tree_frame, columns=columns)
        self.tree.heading("#0", text="Name", anchor=tk.W)
        self.tree.heading("size", text="Size", anchor=tk.E)
        self.tree.heading("type", text="Type", anchor=tk.W)
        self.tree.heading("path", text="Full Path", anchor=tk.W)

        self.tree.column("#0", width=250, minwidth=150)
        self.tree.column("size", width=80, minwidth=60, anchor=tk.E)
        self.tree.column("type", width=70, minwidth=50)
        self.tree.column("path", width=250, minwidth=150)

        scrollbar = AutoScrollbar(self.tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.tree.bind("<<TreeviewOpen>>", self.on_tree_expand)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select_sync(self.tree))

        # PANE B: Chart
        self.chart_frame = ttk.Frame(self.paned_window)
        self.paned_window.add(self.chart_frame, weight=3)
        
        if MATPLOTLIB_AVAILABLE:
            self.fig = Figure(figsize=(5, 5), dpi=100)
            self.fig.subplots_adjust(left=0.05, right=0.95, top=0.95, bottom=0.05) 
            self.ax = self.fig.add_subplot(111)
            self.ax.axis('off') 
            self.canvas = FigureCanvasTkAgg(self.fig, master=self.chart_frame)
            self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            # Replaced mpl_connect with Tkinter native bind
            self.canvas.mpl_connect('button_press_event', self.on_canvas_click)
        else:
            msg = f"Chart disabled due to import error:\n{MATPLOTLIB_ERROR}\n\nMake sure matplotlib is installed:\npython -m pip install matplotlib"
            ttk.Label(self.chart_frame, text=msg, justify=tk.CENTER).pack(expand=True)

        # PANE C: Right Side (Details & Queue)
        self.right_paned_window = ttk.PanedWindow(self.paned_window, orient=tk.VERTICAL)
        self.paned_window.add(self.right_paned_window, weight=2)
        
        # Details List
        self.details_frame = ttk.Frame(self.right_paned_window)
        self.right_paned_window.add(self.details_frame, weight=3)
        
        self.details_title = ttk.Label(self.details_frame, text="No Selection", font=("Segoe UI", 12, "bold"), anchor=tk.CENTER)
        self.details_title.pack(side=tk.TOP, fill=tk.X, pady=10)
        
        self.details_tree = ttk.Treeview(self.details_frame, columns=("name", "size"), show="headings")
        self.details_tree.heading("name", text="Item Name", anchor=tk.W)
        self.details_tree.heading("size", text="Size", anchor=tk.E)
        
        self.details_tree.column("name", width=180, minwidth=100)
        self.details_tree.column("size", width=80, minwidth=60, anchor=tk.E)
        
        details_scrollbar = AutoScrollbar(self.details_frame, orient=tk.VERTICAL, command=self.details_tree.yview)
        self.details_tree.configure(yscrollcommand=details_scrollbar.set)
        details_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.details_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        self.details_tree.bind("<Double-1>", self.on_details_double_click)
        self.details_tree.bind("<<TreeviewSelect>>", lambda e: self.on_select_sync(self.details_tree))

        # Delete Queue
        self.queue_frame = ttk.Frame(self.right_paned_window)
        self.right_paned_window.add(self.queue_frame, weight=2)
        
        self.queue_title = ttk.Label(self.queue_frame, text="Delete Queue (0 items)", font=("Segoe UI", 11, "bold"), anchor=tk.W)
        self.queue_title.pack(side=tk.TOP, fill=tk.X, pady=(15, 5), padx=10)
        
        self.queue_tree = ttk.Treeview(self.queue_frame, columns=("name", "path", "size"), show="headings")
        self.queue_tree.heading("name", text="Queued Item")
        self.queue_tree.heading("path", text="Path")
        self.queue_tree.heading("size", text="Size")
        
        self.queue_tree.column("name", width=120)
        self.queue_tree.column("path", width=150)
        self.queue_tree.column("size", width=60, anchor=tk.E)
        
        q_scrollbar = AutoScrollbar(self.queue_frame, orient=tk.VERTICAL, command=self.queue_tree.yview)
        self.queue_tree.configure(yscrollcommand=q_scrollbar.set)
        q_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.queue_tree.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        q_btn_frame = ttk.Frame(self.queue_frame)
        q_btn_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=10)
        
        self.btn_remove_queue = ttk.Button(q_btn_frame, text="Remove from Queue", command=self.remove_from_queue)
        self.btn_remove_queue.pack(side=tk.LEFT, padx=5)
        
        self.btn_delete_all = ttk.Button(q_btn_frame, text="Delete Permanently", command=lambda: self.execute_queue(permanent=True), state=tk.DISABLED)
        self.btn_delete_all.pack(side=tk.RIGHT, padx=5)

        self.btn_trash_all = ttk.Button(q_btn_frame, text="Trash All", command=lambda: self.execute_queue(permanent=False), state=tk.DISABLED)
        self.btn_trash_all.pack(side=tk.RIGHT, padx=5)

        # Context Menu & Drag/Drop Setup
        self.context_menu = tk.Menu(self.root, tearoff=0)
        self.context_menu.add_command(label="Add to Delete Queue", command=self.add_context_target_to_queue)
        self.context_target_widget = None

        self._bind_interactions(self.tree)
        self._bind_interactions(self.details_tree)

    def _bind_interactions(self, widget):
        """Binds context menus and internal drag-and-drop to a treeview."""
        # Right Click Menu
        widget.bind("<Button-3>", lambda e: self.on_right_click(e, widget))
        # Drag and Drop
        widget.bind("<ButtonPress-1>", lambda e: self.on_drag_start(e, widget))
        widget.bind("<B1-Motion>", self.on_drag_motion)
        widget.bind("<ButtonRelease-1>", self.on_drag_release)

    # --- THEME & CONFIG ---
    def apply_theme(self):
        """Applies modern, flat UI styling across the entire application."""
        style = ttk.Style()
        try:
            style.theme_use('clam') 
        except tk.TclError:
            pass

        if self.dark_mode:
            bg = "#1e1e1e"           # Deep dark background for content areas
            alt_bg = "#252526"       # Slightly lighter for panels and frames
            fg = "#cccccc"           # Off-white text for less eye strain
            highlight = "#007acc"    # Modern blue selection
            trough = "#1e1e1e"       # Scrollbar track
            scroll_bg = "#424242"    # Scrollbar thumb
            scroll_act = "#4f4f50"   # Scrollbar active state
            accent_fg = "#569cd6"    # Header accent text
        else:
            bg = "#ffffff"           # Clean white content areas
            alt_bg = "#f3f3f3"       # Soft gray panels
            fg = "#333333"           # Dark gray text
            highlight = "#0078d7"    # Standard modern blue
            trough = "#f3f3f3"
            scroll_bg = "#c1c1c1"
            scroll_act = "#a8a8a8"
            accent_fg = "#005a9e"

        # Base Configuration
        style.configure(".", background=alt_bg, foreground=fg, font=("Segoe UI", 10))
        
        # Modern Flat Treeview styling
        style.configure("Treeview", 
                        background=bg, 
                        fieldbackground=bg, 
                        foreground=fg, 
                        borderwidth=0, 
                        rowheight=28, # Larger rows for a modern, breathable look
                        font=("Segoe UI", 10))
                        
        style.configure("Treeview.Heading", 
                        background=alt_bg, 
                        foreground=fg, 
                        borderwidth=0, 
                        relief="flat",
                        font=("Segoe UI", 10, "bold"),
                        padding=(5, 5))
                        
        style.map("Treeview", 
                  background=[('selected', highlight)], 
                  foreground=[('selected', '#ffffff')])
        style.map("Treeview.Heading",
                  background=[('active', bg)])

        # Modern Flat Scrollbars (Strips out 90s up/down arrows completely)
        style.layout('Vertical.TScrollbar', [
            ('Vertical.Scrollbar.trough', {
                'children': [('Vertical.Scrollbar.thumb', {'expand': '1', 'sticky': 'nswe'})],
                'sticky': 'ns'
            })
        ])
        style.configure("Vertical.TScrollbar", 
                        gripcount=0,
                        background=scroll_bg,
                        darkcolor=alt_bg,
                        lightcolor=alt_bg,
                        troughcolor=trough,
                        bordercolor=trough,
                        arrowcolor=fg,
                        relief="flat")
        style.map("Vertical.TScrollbar",
                  background=[('active', scroll_act)])
                  
        # Frame and Label Styling
        style.configure("TLabel", background=alt_bg, foreground=fg)
        style.configure("TFrame", background=alt_bg)
        
        # Stylize the main buttons to look flatter
        style.configure("TButton", 
                        background=scroll_bg, 
                        foreground=fg if self.dark_mode else "#000000",
                        borderwidth=0, 
                        focuscolor=alt_bg,
                        padding=6,
                        font=("Segoe UI", 9, "bold"))
        style.map("TButton",
                  background=[('active', highlight)],
                  foreground=[('active', '#ffffff')])

        self.root.configure(bg=alt_bg)
        self.folder_size_label.config(foreground=accent_fg)
        
        if MATPLOTLIB_AVAILABLE:
            self.update_chart()

    def toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self.apply_theme()
        self.save_config()

    def toggle_tree_view(self):
        if self.show_tree_var.get():
            try:
                self.paned_window.insert(0, self.tree_frame, weight=3)
            except tk.TclError: pass
        else:
            try:
                self.paned_window.forget(self.tree_frame)
            except tk.TclError: pass
        self.save_config()

    # --- INTERACTION HELPERS (Drag/Drop & Context Menu) ---
    def on_right_click(self, event, widget):
        item = widget.identify_row(event.y)
        if item:
            if item not in widget.selection():
                widget.selection_set(item)
            self.context_target_widget = widget
            self.context_menu.post(event.x_root, event.y_root)

    def add_context_target_to_queue(self):
        if self.context_target_widget:
            self.add_selected_to_queue(self.context_target_widget)

    def on_drag_start(self, event, widget):
        item = widget.identify_row(event.y)
        if item:
            self._drag_widget = widget

    def on_drag_motion(self, event):
        if hasattr(self, '_drag_widget') and self._drag_widget:
            self.root.config(cursor="hand2")

    def on_drag_release(self, event):
        self.root.config(cursor="")
        if not hasattr(self, '_drag_widget') or not self._drag_widget:
            return
        
        # Check what widget the mouse is released over
        x, y = self.root.winfo_pointerxy()
        target = self.root.winfo_containing(x, y)
        
        # If released over the queue tree or queue frame, add to queue
        if target == self.queue_tree or (target and str(target).startswith(str(self.queue_frame))):
            self.add_selected_to_queue(self._drag_widget)
            
        self._drag_widget = None

    def on_select_sync(self, active_widget):
        """Ensures the 'Queue Selected' button connects to whichever view was just clicked."""
        selected = active_widget.selection()
        if selected:
            self.btn_queue.config(state=tk.NORMAL, command=lambda: self.add_selected_to_queue(active_widget))
        else:
            self.btn_queue.config(state=tk.DISABLED)

    # --- CHART & DETAILS RENDERING ---

    def update_header_view(self, node):
        """Updates the smart header with the current folder's path and size."""
        if not node:
            self.current_path_label.config(text="Select a directory to begin...")
            self.folder_size_label.config(text="")
        else:
            prefix = "📄 File: " if not node.is_dir else "📁 Folder: "
            self.current_path_label.config(text=f"{prefix}{node.path}")
            self.folder_size_label.config(text=f"Total Size: {format_size(node.size)}")

    def update_chart(self):
        self.details_tree.delete(*self.details_tree.get_children())
        self.details_nodes_map.clear()
        
        node = self.current_selected_node
        self.update_header_view(node)

        if not MATPLOTLIB_AVAILABLE:
            return
            
        self.ax.clear()
        self.ax.axis('off')
        
        # Fetch appropriate colors directly aligned with the new modern theme variables
        bg_color = "#1e1e1e" if self.dark_mode else "#ffffff"
        fg_color = "#cccccc" if self.dark_mode else "#333333"
        alt_bg = "#252526" if self.dark_mode else "#f3f3f3"
        file_color = "#007acc" if self.dark_mode else "#0078d7"
        
        self.fig.patch.set_facecolor(bg_color)
        self.ax.set_facecolor(bg_color)
        
        self.wedge_to_node = {} 
        self.center_circle = None
        self.center_circle_node = None
        
        if not node or node.size == 0:
            self.details_title.config(text="No Selection")
            if not self.is_scanning:
                self.ax.text(0.5, 0.5, "Scan a directory to\nsee visualization", 
                             ha='center', va='center', color=fg_color, 
                             transform=self.ax.transAxes, fontsize=12)
            self.canvas.draw()
            return
            
        self.details_title.config(text=f"Contents of: {node.name}")
            
        # --- 1. FILE VIEW FIX ---
        if not node.is_dir:
            pie_result = self.ax.pie([1], colors=[file_color], radius=0.6)
            
            # DIRECT EXTRACTION: The wedges are always the first item returned
            wedges = pie_result[0] 
            
            if wedges:
                self.wedge_to_node[wedges[0]] = node.parent
            
            self.ax.text(0, 0.15, "📄 File", ha='center', va='center', color="#ffffff", fontsize=10)
            self.ax.text(0, -0.15, format_size(node.size), ha='center', va='center', color="#ffffff", fontsize=10)
            self.ax.text(0, -0.4, "⮤ Click to Go Up", ha='center', va='center', color=fg_color, fontsize=10)
            
            item_id = self.details_tree.insert("", "end", values=(f"📄 {node.name}", format_size(node.size)))
            self.details_nodes_map[item_id] = node
            
            self.canvas.draw()
            return

        with node.lock:
            children = list(node.children)
            
        children.sort(key=lambda x: x.size, reverse=True)
        
        for c in children:
            icon = "📁 " if c.is_dir else "📄 "
            item_id = self.details_tree.insert("", "end", values=(icon + c.name, format_size(c.size)))
            self.details_nodes_map[item_id] = c
        
        threshold = node.size * 0.02
        sizes, plotted_nodes, other_size = [], [], 0
        
        for c in children:
            if c.size > threshold:
                sizes.append(c.size)
                plotted_nodes.append(c)
            else:
                other_size += c.size
                
        if other_size > 0:
            sizes.append(other_size)
            plotted_nodes.append(None) 
            
        # --- 2. FOLDER VIEW FIX ---
        if sizes:
            pie_result = self.ax.pie(sizes, startangle=90, wedgeprops=dict(width=0.6, edgecolor=bg_color))
            
            # DIRECT EXTRACTION: The wedges are always the first item returned
            wedges = pie_result[0] 
                                        
            if wedges:
                for wedge, child_node in zip(wedges, plotted_nodes):
                    if child_node:
                        self.wedge_to_node[wedge] = child_node
            
            if node.parent:
                self.center_circle = patches.Circle((0,0), 0.4, color=alt_bg)
                self.ax.add_patch(self.center_circle)
                self.center_circle_node = node.parent
                self.ax.text(0, 0, "⮤ Go Up", ha='center', va='center', color=fg_color, fontweight='bold', fontsize=10)
            else:
                self.center_circle = patches.Circle((0,0), 0.4, color=bg_color)
                self.ax.add_patch(self.center_circle)
                self.ax.text(0, 0, format_size(node.size), ha='center', va='center', color=fg_color, fontweight='bold', fontsize=10)
            
        self.canvas.draw()

    def on_canvas_click(self, event):
        """Combined approach: Matplotlib click trigger + Native geometry math."""
        print(f"\n--- DEBUG: CLICK DETECTED at x={event.x}, y={event.y} ---")
        
        if not MATPLOTLIB_AVAILABLE or not self.current_selected_node:
            return

        if not event.inaxes or event.xdata is None or event.ydata is None:
            print("DEBUG: Click was outside the pie chart axes.")
            return

        data_x, data_y = event.xdata, event.ydata
        distance = math.hypot(data_x, data_y)
        print(f"DEBUG: Data Coords: x={data_x:.2f}, y={data_y:.2f} | Radius: {distance:.2f}")

        if distance <= 0.4:
            print("DEBUG: Center circle clicked!")
            if hasattr(self, 'center_circle_node') and self.center_circle_node:
                self.navigate_to_node(self.center_circle_node)
            return

        if 0.4 < distance <= 1.0:
            angle = math.degrees(math.atan2(data_y, data_x))
            if angle < 0:
                angle += 360
                
            print(f"DEBUG: Wedge area clicked at angle {angle:.1f}")

            if hasattr(self, 'wedge_to_node'):
                print(f"DEBUG: Known interactive wedges to check: {len(self.wedge_to_node)}")
                
                if len(self.wedge_to_node) == 0:
                    print("DEBUG: ERROR - The wedge list is empty! The extractor is still failing.")
                
                for wedge, node in self.wedge_to_node.items():
                    theta1 = wedge.theta1 % 360
                    theta2 = wedge.theta2 % 360
                    
                    print(f"DEBUG: Checking folder '{node.name}' | theta1={theta1:.1f}, theta2={theta2:.1f}")

                    if theta1 <= theta2:
                        in_wedge = theta1 <= angle <= theta2
                    else:
                        in_wedge = (theta1 <= angle <= 360) or (0 <= angle <= theta2)

                    if in_wedge:
                        print(f"DEBUG: Match found! Navigating to {node.name}")
                        self.navigate_to_node(node)
                        return
                        
                print("DEBUG: No match found! You either clicked the 'Other' slice (which can't be navigated into) or the math missed.")

    def on_details_double_click(self, event):
        item_id = self.details_tree.focus()
        if not item_id: return
        target_node = self.details_nodes_map.get(item_id)
        if target_node: self.navigate_to_node(target_node)

    def navigate_to_node(self, target_node):
        if target_node.parent:
            parent_id = self._get_item_id_for_node(target_node.parent)
            if parent_id:
                self.tree.item(parent_id, open=True)
                self._populate_open_folders("")

        item_id = self._get_item_id_for_node(target_node)
        if item_id:
            self.tree.selection_set(item_id)
            self.tree.focus(item_id)
            self.tree.see(item_id)
            self.current_selected_node = self.tree_nodes_map.get(item_id)
            self.update_chart()

    def _get_item_id_for_node(self, target_node):
        for item_id, node in self.tree_nodes_map.items():
            if node == target_node: return item_id
        return None

    # --- DELETE QUEUE LOGIC ---
    def add_selected_to_queue(self, active_widget):
        """Adds items selected in the given tree widget to the queue."""
        selected = active_widget.selection()
        
        # Decide which map to lookup based on which widget called this
        node_map = self.tree_nodes_map if active_widget == self.tree else self.details_nodes_map
            
        for item_id in selected:
            node = node_map.get(item_id)
            if node and node not in self.queued_nodes:
                self.queued_nodes.add(node)
                
        self.update_queue_ui()

    def remove_from_queue(self):
        selected = self.queue_tree.selection()
        for item_id in selected:
            node = self.queue_nodes_map.get(item_id)
            if node in self.queued_nodes:
                self.queued_nodes.remove(node)
        self.update_queue_ui()

    def update_queue_ui(self):
        self.queue_tree.delete(*self.queue_tree.get_children())
        self.queue_nodes_map.clear()
        
        for node in self.queued_nodes:
            item_id = self.queue_tree.insert("", "end", values=(node.name, node.path, format_size(node.size)))
            self.queue_nodes_map[item_id] = node
            
        self.queue_title.config(text=f"Delete Queue ({len(self.queued_nodes)} items)")

        state = tk.NORMAL if self.queued_nodes else tk.DISABLED
        self.btn_delete_all.config(state=state)
        
        if SEND2TRASH_AVAILABLE:
            self.btn_trash_all.config(state=state)
        else:
            self.btn_trash_all.config(state=tk.DISABLED)

    def execute_queue(self, permanent=False):
        if not self.queued_nodes: return
        
        if permanent:
            msg = f"Permanently delete {len(self.queued_nodes)} items?\n\nWARNING: This bypasses the recycle bin and cannot be undone!"
        else:
            msg = f"Move {len(self.queued_nodes)} items to the Trash/Recycle Bin?"
            
        if not messagebox.askyesno("Confirm", msg, icon='warning'): return

        nodes_to_delete = sorted(list(self.queued_nodes), key=lambda x: len(x.path))
        
        for node in nodes_to_delete:
            if not os.path.exists(node.path):
                if node in self.queued_nodes: self.queued_nodes.remove(node)
                continue
                
            try:
                if permanent:
                    if node.is_dir: shutil.rmtree(node.path)
                    else: os.remove(node.path)
                else:
                    send2trash(node.path)
                    
                if node.parent:
                    node.parent.add_size(-node.size)
                    with node.parent.lock:
                        if node in node.parent.children:
                            node.parent.children.remove(node)

                item_id = self._get_item_id_for_node(node)
                if item_id and self.tree.exists(item_id):
                    self.tree.delete(item_id)
                    
                self.queued_nodes.remove(node)
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete {node.name}:\n{str(e)}")

        self.update_queue_ui()
        
        if self.current_selected_node and not os.path.exists(self.current_selected_node.path):
            self.current_selected_node = self.root_node
            
        if self.current_selected_node:
            self.navigate_to_node(self.current_selected_node)
        else:
            self.update_chart()

    # --- BFS SCANNING ENGINE ---
    def start_scan(self):
        directory = filedialog.askdirectory(title="Select Directory to Scan")
        if not directory: return

        self.cancel_scan = True 
        if self.scan_thread and self.scan_thread.is_alive():
            self.scan_thread.join(timeout=1.0)
            
        self.cancel_scan = False
        self.is_scanning = True
        
        self.tree.delete(*self.tree.get_children())
        self.tree_nodes_map.clear()
        self.details_tree.delete(*self.details_tree.get_children())
        self.details_nodes_map.clear()
        self.queued_nodes.clear()
        self.update_queue_ui()
        
        self.files_scanned = 0
        self.root_node = None
        self.current_selected_node = None
        self.update_header_view(None)
        
        self.btn_scan.config(text="Stop Scan", command=self.stop_scan, state=tk.NORMAL)
        self.btn_queue.config(state=tk.DISABLED)
        
        if MATPLOTLIB_AVAILABLE:
            self.ax.clear()
            self.ax.axis('off')
            self.canvas.draw()
            
        self.status_var.set(f"Scanning: {directory} ...")
        self.scan_thread = threading.Thread(target=self.scan_worker, args=(directory,), daemon=True)
        self.scan_thread.start()

    def stop_scan(self):
        self.cancel_scan = True
        self.btn_scan.config(text="Stopping...", state=tk.DISABLED)
        self.status_var.set("Stopping scan. Please wait...")

    def scan_worker(self, start_path):
        self.root_node = TreeNode(start_path, is_dir=True)
        self.queue.put(('ROOT_READY', self.root_node))
        
        dirs_to_scan = queue.Queue()
        dirs_to_scan.put(self.root_node)
        
        # Track unique inodes to prevent double-counting from APFS Firmlinks & Hardlinks
        seen_inodes = set()
        root_dev = None
        
        try:
            root_st = os.stat(start_path, follow_symlinks=False)
            seen_inodes.add((root_st.st_dev, root_st.st_ino))
            root_dev = root_st.st_dev # Save the starting hard drive volume ID
        except OSError:
            pass
        
        try:
            while not dirs_to_scan.empty() and not self.cancel_scan:
                current_node = dirs_to_scan.get()
                try:
                    with os.scandir(current_node.path) as it:
                        for entry in it:
                            if self.cancel_scan: break
                            
                            try:
                                # Skip Symlinks
                                if entry.is_symlink():
                                    continue
                                
                                # Skip Windows Junction Points (Python 3.12+)
                                if hasattr(entry, 'is_junction') and entry.is_junction():
                                    continue
                                
                                st = entry.stat(follow_symlinks=False)
                                
                                # Prevent crossing volume boundaries
                                if root_dev is not None and st.st_dev != root_dev:
                                    continue
                                    
                                # Unique File/Folder ID tracking
                                file_id = (st.st_dev, st.st_ino)
                                if file_id in seen_inodes:
                                    continue
                                seen_inodes.add(file_id)
                                
                                # Windows-specific fallback for Reparse Points on older Python versions
                                if hasattr(st, 'st_file_attributes') and (st.st_file_attributes & 1024):
                                    continue
                                    
                                is_dir = entry.is_dir(follow_symlinks=False)
                                is_file = entry.is_file(follow_symlinks=False)
                                if not is_dir and not is_file: 
                                    continue
                                    
                                child = TreeNode(entry.path, is_dir, parent=current_node)
                                with current_node.lock:
                                    current_node.children.append(child)
                                
                                if is_dir:
                                    dirs_to_scan.put(child)
                                else:
                                    # Use actual allocated disk blocks if available to fix "Sparse Files" (like Docker.raw)
                                    if hasattr(st, 'st_blocks'):
                                        actual_size = st.st_blocks * 512
                                    else:
                                        actual_size = st.st_size
                                        
                                    child.add_size(actual_size)
                                    
                            except (PermissionError, OSError):
                                child = TreeNode(entry.path, is_dir=False, parent=current_node)
                                child.access_denied = True
                                with current_node.lock:
                                    current_node.children.append(child)
                                    
                            self.files_scanned += 1
                except (PermissionError, OSError):
                    current_node.access_denied = True
        except Exception as e:
            self.queue.put(('ERROR', str(e)))
        finally:
            self.queue.put(('DONE', None))

    def _check_queue(self):
        try:
            while True:
                msg_type, data = self.queue.get_nowait()
                if msg_type == 'ROOT_READY':
                    self._render_root(data)
                elif msg_type == 'DONE':
                    self.is_scanning = False
                    if self.cancel_scan:
                        self.status_var.set(f"Scan stopped. Partial size: {format_size(self.root_node.size)}")
                    else:
                        self.status_var.set(f"Scan complete. Total size: {format_size(self.root_node.size)}")
                        
                    self.btn_scan.config(text="Select & Scan Directory", command=self.start_scan, state=tk.NORMAL)
                    self._populate_open_folders("") 
                    self._sort_treeview_items("") 
                    self.update_chart()
                elif msg_type == 'ERROR':
                    self.status_var.set(f"Error: {data}")
                    self.btn_scan.config(text="Select & Scan Directory", command=self.start_scan, state=tk.NORMAL)
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self._check_queue)

    def _periodic_ui_update(self):
        if self.is_scanning and self.root_node:
            self._update_visible_node_sizes("")
            self._populate_open_folders("")
            self.status_var.set(f"Scanning... Found {self.files_scanned} files.")
            self.update_header_view(self.current_selected_node)
            
            if self.current_selected_node:
                self.update_chart()
                
        self.root.after(1000, self._periodic_ui_update)

    def _render_root(self, root_node):
        type_str = "Folder (Access Denied)" if root_node.access_denied else "Drive/Folder"
        root_id = self.tree.insert("", "end", text=root_node.name, 
                                   values=(format_size(root_node.size), type_str, root_node.path), open=True)
        self.tree_nodes_map[root_id] = root_node
        self.tree.insert(root_id, "end", text="dummy") 
        self.tree.selection_set(root_id)
        self.current_selected_node = root_node
        self.update_header_view(root_node)

    def _update_visible_node_sizes(self, parent_id):
        for child_id in self.tree.get_children(parent_id):
            if self.tree.item(child_id, "text") == "dummy": continue
                
            node = self.tree_nodes_map.get(child_id)
            if node:
                current_size_str = format_size(node.size)
                vals = list(self.tree.item(child_id, "values"))
                if vals and vals[0] != current_size_str:
                    vals[0] = current_size_str
                    self.tree.item(child_id, values=vals)
                    
            if self.tree.item(child_id, "open"):
                self._update_visible_node_sizes(child_id)

    def _populate_open_folders(self, parent_id=""):
        for child_id in self.tree.get_children(parent_id):
            is_open = self.tree.item(child_id, "open")
            children = self.tree.get_children(child_id)
            has_dummy = len(children) == 1 and self.tree.item(children[0], "text") == "dummy"

            if is_open:
                node = self.tree_nodes_map.get(child_id)
                if node:
                    with node.lock:
                        node_children_copy = list(node.children)

                    if has_dummy and len(node_children_copy) == 0 and self.is_scanning:
                        pass 
                    else:
                        existing = {self.tree_nodes_map[c].path for c in children if c in self.tree_nodes_map}
                        for child_node in node_children_copy:
                            if child_node.path not in existing:
                                self._insert_node_to_tree(child_id, child_node)

                        if has_dummy:
                            self.tree.delete(children[0])

                self._populate_open_folders(child_id)

    def _insert_node_to_tree(self, parent_id, node):
        type_str = "Folder" if node.is_dir else "File"
        if node.access_denied: type_str += " (Denied)"
            
        child_id = self.tree.insert(parent_id, "end", text=node.name, 
                                    values=(format_size(node.size), type_str, node.path))
        self.tree_nodes_map[child_id] = node
        if node.is_dir:
            self.tree.insert(child_id, "end", text="dummy")
        return child_id

    def on_tree_expand(self, event):
        self._populate_open_folders("")
        if not self.is_scanning:
            self._sort_treeview_items("")

    def _sort_treeview_items(self, parent_id):
        children = self.tree.get_children(parent_id)
        def get_size(item_id):
            if self.tree.item(item_id, "text") == "dummy": return -1
            node = self.tree_nodes_map.get(item_id)
            return node.size if node else 0

        sorted_children = sorted(children, key=get_size, reverse=True)
        for index, child_id in enumerate(sorted_children):
            self.tree.move(child_id, parent_id, index)
            if self.tree.item(child_id, "open"):
                self._sort_treeview_items(child_id)

if __name__ == "__main__":
    root = tk.Tk()
    app = DiskAnalyzerApp(root)
    root.mainloop()